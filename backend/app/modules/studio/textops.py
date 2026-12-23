"""Text utilities for legal documents: clause splitting, version comparison, template filling and Word export.

Everything here is deterministic (no model calls) so it is fast, testable and always available.
"""
from __future__ import annotations

import difflib
import io
import re
from typing import Any

from app.core.text import clip

# ---------------------------------------------------------------- clauses
_NUM_RE = re.compile(r"^\s*(?:(?:clause|section|article)\s+)?((?:\d{1,3})(?:\.\d{1,3}){0,3})[.)]?\s+(\S.*)$", re.I)
_HEADING_RE = re.compile(r"^\s*#{1,4}\s+(.*)$")
_BOLD_LEAD_RE = re.compile(r"^\*\*(.{2,80}?)\*\*[.:]?\s*(.*)$", re.S)
_PLAIN_LEAD_RE = re.compile(r"^([A-Z][A-Za-z ,&/'-]{2,60}?)[.:]\s+(\S.*)$", re.S)


def _lead_heading(text: str) -> tuple[str, str]:
    """('Limitation of liability', rest) from '**Limitation of liability.** Each party ...'."""
    m = _BOLD_LEAD_RE.match(text)
    if m:
        return m.group(1).strip().rstrip("."), m.group(2).strip()
    m = _PLAIN_LEAD_RE.match(text)
    if m and len(m.group(1).split()) <= 6:
        return m.group(1).strip(), m.group(2).strip()
    return "", text


def split_clauses(text: str, max_clauses: int = 400) -> list[dict[str, Any]]:
    """Split a document into clauses: numbered paragraphs when present, otherwise paragraphs.

    Returns [{"ref", "heading", "text", "index"}]. `ref` is the clause number ("9.2") or "¶n".
    """
    lines = (text or "").replace("\r", "").split("\n")
    numbered = sum(1 for ln in lines if _NUM_RE.match(ln))
    clauses: list[dict[str, Any]] = []
    section = ""

    def push(ref: str, heading: str, body: str) -> None:
        body = body.strip()
        if body:
            clauses.append({"ref": ref, "heading": heading, "text": body, "section": section})

    if numbered >= 3:
        cur_ref, cur_head, buf = None, "", []
        for ln in lines:
            h = _HEADING_RE.match(ln)
            m = _NUM_RE.match(ln)
            if h:
                if cur_ref is not None:
                    push(cur_ref, cur_head, "\n".join(buf))
                    cur_ref, buf = None, []
                section = h.group(1).strip().strip("*")
                continue
            if m:
                if cur_ref is not None:
                    push(cur_ref, cur_head, "\n".join(buf))
                cur_ref = m.group(1)
                cur_head, rest = _lead_heading(m.group(2).strip())
                buf = [m.group(2).strip()]
            elif cur_ref is not None:
                if not ln.strip() and buf and not buf[-1].strip():
                    continue
                buf.append(ln)
        if cur_ref is not None:
            push(cur_ref, cur_head, "\n".join(buf))
    else:
        paras = [p.strip() for p in re.split(r"\n\s*\n", "\n".join(lines)) if p.strip()]
        n = 0
        for p in paras:
            h = _HEADING_RE.match(p)
            if h and "\n" not in p:
                section = h.group(1).strip().strip("*")
                continue
            n += 1
            head, _ = _lead_heading(p)
            push(f"¶{n}", head, p)
    for i, c in enumerate(clauses[:max_clauses]):
        c["index"] = i
    return clauses[:max_clauses]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", (text or "").replace("\r", "")) if p.strip()]


# ---------------------------------------------------------------- comparison
_TOKEN_RE = re.compile(r"\s+|[A-Za-z0-9\u0900-\u0DFF]+(?:[.'’/-][A-Za-z0-9\u0900-\u0DFF]+)*|[^\sA-Za-z0-9]")
_NORM_RE = re.compile(r"[^a-z0-9\u0900-\u0dff]+")
_SUBSTANTIVE_WORDS = {
    "not", "no", "never", "shall", "may", "must", "will", "unlimited", "limited", "only", "any", "all", "each",
    "either", "neither", "exclusive", "non-exclusive", "sole", "jointly", "severally", "days", "months", "years",
    "within", "before", "after", "without", "including", "excluding", "except", "unless",
}
_CATEGORIES = [
    ("Commercial", ("pay", "fee", "price", "invoice", "rent", "deposit", "amount", "cost", "interest", "gst")),
    ("Timelines", ("day", "month", "year", "term", "notice", "renew", "period", "date", "expir")),
    ("Risk & liability", ("liab", "indemn", "warrant", "damage", "loss", "insur")),
    ("Termination", ("terminat", "breach", "cure")),
    ("Disputes", ("arbitra", "jurisdiction", "court", "govern", "dispute")),
    ("Confidentiality & data", ("confiden", "data", "privacy", "disclos")),
    ("Ownership", ("intellectual", "ownership", "licen", "copyright")),
]


def _norm(text: str) -> str:
    return _NORM_RE.sub(" ", (text or "").lower()).strip()


def _tokens(text: str) -> list[str]:
    return _TOKEN_RE.findall(text or "")


def word_diff(a: str, b: str) -> list[dict[str, str]]:
    """Word-level diff as segments [{"op": "eq"|"del"|"ins", "text"}]."""
    ta, tb = _tokens(a), _tokens(b)
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    out: list[dict[str, str]] = []

    def add(op: str, text: str) -> None:
        if not text:
            return
        if out and out[-1]["op"] == op:
            out[-1]["text"] += text
        else:
            out.append({"op": op, "text": text})

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            add("eq", "".join(ta[i1:i2]))
        else:
            if i2 > i1:
                add("del", "".join(ta[i1:i2]))
            if j2 > j1:
                add("ins", "".join(tb[j1:j2]))
    return out


def classify_change(a: str, b: str) -> str:
    """'cosmetic' (punctuation, case, spacing, formatting) or 'substantive'."""
    if _norm(a) == _norm(b):
        return "cosmetic"
    wa, wb = set(_norm(a).split()), set(_norm(b).split())
    changed = wa ^ wb
    if any(re.search(r"\d", w) for w in changed) or changed & _SUBSTANTIVE_WORDS:
        return "substantive"
    trivial = {"the", "a", "an", "and", "or", "of", "to", "in", "said", "such", "this", "that", "hereby", "herein"}
    return "cosmetic" if changed <= trivial else "substantive"


def change_category(text: str) -> str:
    low = (text or "").lower()
    for label, keys in _CATEGORIES:
        if any(k in low for k in keys):
            return label
    return "General"


def describe_change(segments: list[dict[str, str]], kind: str) -> str:
    """Plain summary of a change, e.g. '“thirty (30)” → “forty-five (45)”'."""
    if kind == "added":
        return "New clause added."
    if kind == "removed":
        return "Clause removed."
    dels = " ".join(s["text"].strip() for s in segments if s["op"] == "del" and s["text"].strip())
    ins = " ".join(s["text"].strip() for s in segments if s["op"] == "ins" and s["text"].strip())
    if dels and ins:
        return f"“{clip(dels, 90)}” changed to “{clip(ins, 90)}”."
    if ins:
        return f"Added “{clip(ins, 140)}”."
    if dels:
        return f"Removed “{clip(dels, 140)}”."
    return "Formatting changed."


def _units(text: str) -> list[dict[str, Any]]:
    clauses = split_clauses(text)
    if clauses:
        return clauses
    return [{"ref": f"¶{i + 1}", "heading": "", "text": p, "index": i} for i, p in enumerate(paragraphs(text))]


def compare_texts(original: str, revised: str, max_changes: int = 300) -> dict[str, Any]:
    """Clause-aligned comparison of two versions with word-level redlines."""
    ua, ub = _units(original), _units(revised)
    na, nb = [_norm(u["text"]) for u in ua], [_norm(u["text"]) for u in ub]
    sm = difflib.SequenceMatcher(None, na, nb, autojunk=False)
    changes: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []  # full document view: equal and changed units in order

    def changed(a: dict[str, Any] | None, b: dict[str, Any] | None) -> None:
        if a and b:
            segs = word_diff(a["text"], b["text"])
            kind = "modified"
            nature = classify_change(a["text"], b["text"])
        elif b:
            segs, kind, nature = [{"op": "ins", "text": b["text"]}], "added", "substantive"
        else:
            segs, kind, nature = [{"op": "del", "text": a["text"]}], "removed", "substantive"
        unit = b or a
        heading = (b or {}).get("heading") or (a or {}).get("heading") or ""
        # Topic from the clause heading, else the words that changed, else the whole clause.
        category = change_category(heading)
        if category == "General":
            category = change_category(" ".join(s["text"] for s in segs if s["op"] != "eq"))
        if category == "General":
            category = change_category(f"{(a or {}).get('text', '')} {(b or {}).get('text', '')}")
        item = {
            "id": len(changes),
            "kind": kind,
            "nature": nature,
            "ref": unit["ref"],
            "heading": heading,
            "category": category,
            "before": a["text"] if a else "",
            "after": b["text"] if b else "",
            "segments": segs,
            "summary": describe_change(segs, kind),
        }
        if len(changes) < max_changes:
            changes.append(item)
        blocks.append({"type": "change", "change_id": item["id"], "segments": segs, "ref": unit["ref"]})

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                blocks.append({"type": "equal", "text": ub[j1 + k]["text"], "ref": ub[j1 + k]["ref"]})
                if ua[i1 + k]["text"] != ub[j1 + k]["text"]:  # only spacing/case differs
                    blocks.pop()
                    changed(ua[i1 + k], ub[j1 + k])
            continue
        left, right = list(range(i1, i2)), list(range(j1, j2))
        # Pair the most similar units on each side; leftovers are additions / removals.
        pairs: list[tuple[int, int]] = []
        used: set[int] = set()
        for i in left:
            best, score = None, 0.45
            for j in right:
                if j in used:
                    continue
                r = difflib.SequenceMatcher(None, na[i], nb[j], autojunk=False).ratio()
                if r > score:
                    best, score = j, r
            if best is not None:
                pairs.append((i, best))
                used.add(best)
        paired_left = {i for i, _ in pairs}
        order: list[tuple[int | None, int | None]] = []
        for j in right:
            match = next((i for i, jj in pairs if jj == j), None)
            # removals that come before this unit on the left side
            for i in left:
                if i not in paired_left and (match is None or i < match) and (i, None) not in order:
                    order.append((i, None))
            order.append((match, j))
        for i in left:
            if i not in paired_left and (i, None) not in order:
                order.append((i, None))
        for i, j in order:
            changed(ua[i] if i is not None else None, ub[j] if j is not None else None)

    stats = {
        "substantive": sum(1 for c in changes if c["nature"] == "substantive"),
        "cosmetic": sum(1 for c in changes if c["nature"] == "cosmetic"),
        "added": sum(1 for c in changes if c["kind"] == "added"),
        "removed": sum(1 for c in changes if c["kind"] == "removed"),
        "modified": sum(1 for c in changes if c["kind"] == "modified"),
        "total": len(changes),
    }
    return {"changes": changes, "blocks": blocks, "stats": stats}


# ---------------------------------------------------------------- templates
_SLOT_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.]+)\s*\}\}")


def template_slots(body: str) -> tuple[list[str], list[str]]:
    """(fact keys, ai parts) used in a template body, in order of appearance."""
    facts, parts = [], []
    for key in _SLOT_RE.findall(body or ""):
        if key.startswith("ai."):
            if key[3:] not in parts:
                parts.append(key[3:])
        elif key not in facts:
            facts.append(key)
    return facts, parts


def blank(label: str) -> str:
    return f"[● {label}]"


def fill_template(body: str, values: dict[str, str], labels: dict[str, str], ai_parts: dict[str, str]) -> str:
    def _sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key.startswith("ai."):
            part = key[3:]
            text = (ai_parts.get(part) or "").strip()
            return text or blank(f"to be drafted: {part.replace('_', ' ')}")
        value = (values.get(key) or "").strip()
        return value or blank(labels.get(key) or key.replace("_", " "))

    return _SLOT_RE.sub(_sub, body or "")


def label_for(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()


def open_blanks(body: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"\[● ([^\]]{1,80})\]", body or "")))


# ---------------------------------------------------------------- sentences (speech + chronology)
_SENT_RE = re.compile(r"(?<=[.!?।])\s+(?=[\"'“(A-Z0-9\u0900-\u0DFF])")


def sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in _SENT_RE.split(flat) if s.strip()]


# ---------------------------------------------------------------- Word export
_INLINE_RE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)")


def _add_runs(paragraph: Any, text: str, *, bold: bool = False) -> None:
    for piece in _INLINE_RE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**") and len(piece) > 4:
            run = paragraph.add_run(piece[2:-2])
            run.bold = True
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            run = paragraph.add_run(piece[1:-1])
            run.italic = True
            run.bold = bold
        else:
            run = paragraph.add_run(piece)
            run.bold = bold


def _new_document() -> Any:
    from docx import Document as Docx
    from docx.shared import Inches, Pt

    doc = Docx()
    for section in doc.sections:
        section.left_margin = section.right_margin = Inches(1)
        section.top_margin = section.bottom_margin = Inches(1)
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(12)
    style.paragraph_format.space_after = Pt(6)
    style.paragraph_format.line_spacing = 1.15
    return doc


def build_docx(body: str, *, title: str | None = None) -> bytes:
    """Render light markdown (# headings, **bold**, numbered paragraphs) as a Word document."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    doc = _new_document()
    lines = (body or "").replace("\r", "").split("\n")
    if title and not any(ln.startswith("# ") for ln in lines[:3]):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(title.upper())
        r.bold = True
        r.font.size = Pt(14)
    buf: list[str] = []

    def flush() -> None:
        if not buf:
            return
        p = doc.add_paragraph()
        for i, ln in enumerate(buf):
            if i:
                p.add_run().add_break()
            _add_runs(p, ln)
        buf.clear()

    for ln in lines:
        if not ln.strip():
            flush()
            continue
        if ln.startswith("# "):
            flush()
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(ln[2:].strip().strip("*"))
            r.bold = True
            r.font.size = Pt(14)
            continue
        if ln.startswith(("## ", "### ")):
            flush()
            p = doc.add_paragraph()
            _add_runs(p, ln.lstrip("#").strip(), bold=True)
            continue
        buf.append(ln.rstrip())
    flush()
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def build_redline_docx(title: str, comparison: dict[str, Any], *, labels: tuple[str, str]) -> bytes:
    """Word document showing the revised text with insertions underlined and deletions struck through."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt, RGBColor

    doc = _new_document()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    r.bold = True
    r.font.size = Pt(14)
    stats = comparison.get("stats", {})
    meta = doc.add_paragraph()
    meta.add_run(f"Comparison of “{labels[0]}” (original) with “{labels[1]}” (revised). "
                 f"{stats.get('total', 0)} changes: {stats.get('substantive', 0)} substantive, "
                 f"{stats.get('cosmetic', 0)} cosmetic. Insertions are underlined; deletions are struck through.").italic = True
    for block in comparison.get("blocks", []):
        para = doc.add_paragraph()
        if block["type"] == "equal":
            para.add_run(block["text"])
            continue
        for seg in block["segments"]:
            run = para.add_run(seg["text"])
            if seg["op"] == "ins":
                run.underline = True
                run.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
            elif seg["op"] == "del":
                run.font.strike = True
                run.font.color.rgb = RGBColor(0x9C, 0x00, 0x06)
    changes = comparison.get("changes", [])
    if changes:
        doc.add_page_break()
        h = doc.add_paragraph()
        h.add_run("Summary of changes").bold = True
        for c in changes:
            item = doc.add_paragraph(style="List Bullet")
            item.add_run(f"{c['ref']}{' · ' + c['heading'] if c.get('heading') else ''} ({c['nature']}): ").bold = True
            item.add_run(c.get("explanation") or c["summary"])
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def build_report_docx(title: str, sections: list[tuple[str, list[str]]]) -> bytes:
    """Simple report: a title and sections of paragraphs."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    doc = _new_document()
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(title)
    r.bold = True
    r.font.size = Pt(14)
    for heading, paras in sections:
        if heading:
            h = doc.add_paragraph()
            h.add_run(heading).bold = True
        for text in paras:
            para = doc.add_paragraph()
            _add_runs(para, text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def tracked_docx(original: str, revised: str) -> bytes:
    """Track edits in reading order so accepting or rejecting restores the corresponding text.

    Unlike the visual report, do not reorder similar clauses or append summaries.
    Common newlines become paragraphs. Changed newlines are tracked inline breaks.
    """
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    doc = _new_document()
    para = doc.add_paragraph()
    serial = 0

    def emit(op, value):
        nonlocal serial, para
        if not value:
            return
        if op == "eq":
            for i, line in enumerate(value.split("\n")):
                if i:
                    para = doc.add_paragraph()
                if line:
                    para.add_run(line)
            return
        serial += 1
        wrapper = OxmlElement("w:" + op)
        wrapper.set(qn("w:id"), str(serial))
        wrapper.set(qn("w:author"), "Legal AI comparison")
        run = para.add_run(value)._r
        if op == "del":
            for part in run.findall(qn("w:t")):
                part.tag = qn("w:delText")
        wrapper.append(run)
        para._p.append(wrapper)

    left, right = [_tokens(s.replace("\r\n", "\n").replace("\r", "\n")) for s in (original, revised)]
    for op, i, j, k, n in difflib.SequenceMatcher(None, left, right).get_opcodes():
        if op == "equal":
            emit("eq", "".join(left[i:j]))
        else:
            emit("del", "".join(left[i:j]))
            emit("ins", "".join(right[k:n]))
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()
