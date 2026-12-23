"""Background analyses of legal documents.

* review      - check an agreement clause by clause against a playbook (standard positions)
* table       - pull the same data points out of many documents into one table, each answer with its quote
* compare     - redline two versions and explain what each substantive change means
* translate   - paragraph-by-paragraph legal translation that keeps numbering, names and figures
* chronology  - every dated event in a matter's documents, in order, each linked to its source

Each analysis is created by the API and run by the worker. Every model output is validated against the
source text: quotes are checked word for word and marked as verified only when they really appear there.
"""
from __future__ import annotations

import logging
import re
import uuid
from collections import Counter
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.core.errors import AppError, bad_request
from app.core.realtime import publish_after_commit
from app.core.text import clip, detect_script_language
from app.core.timeutil import now_utc, to_ist
from app.modules.cases.models import Case, Hearing
from app.modules.documents.analysis import DATE_NUM_RE, DATE_TXT_RE, _to_date, format_inr
from app.modules.documents.models import Document
from app.modules.studio import service as studio
from app.modules.studio import templates as tpl
from app.modules.studio import authorities, textops
from app.modules.studio.models import Analysis

log = logging.getLogger(__name__)

KINDS = {
    "review": "Playbook review",
    "table": "Table review",
    "compare": "Version comparison",
    "translate": "Translation",
    "chronology": "Chronology",
    "citations": "Citation check",
}
MAX_TABLE_DOCS = 15
MAX_TABLE_COLUMNS = 10
MAX_TRANSLATE_CHARS = 40_000
MAX_RULES = 25
_WORD_RE = re.compile(r"[a-z0-9\u0900-\u0dff]{3,}")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9\u0900-\u0dff]+", " ", (text or "").lower()).strip()


def quote_found(quote: str, text: str) -> bool:
    q = _norm(quote)
    return len(q) >= 8 and q in _norm(text)


def _unavailable(what: str) -> AppError:
    return AppError(503, "assistant_unavailable", f"The {what} assistant isn't available right now. Please try again shortly.")


# ---------------------------------------------------------------- serialisation
def serialize(a: Analysis, *, full: bool = False, case_title: str | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": a.id, "kind": a.kind, "kind_label": KINDS.get(a.kind, a.kind), "title": a.title, "status": a.status,
        "case_id": a.case_id, "case_title": case_title, "error": a.error, "created_at": a.created_at,
        "completed_at": a.completed_at,
        "inputs": [{k: v for k, v in i.items() if k != "text"} for i in (a.inputs or [])],
        "params": {k: v for k, v in (a.params or {}).items() if k != "playbook"},
        "summary": (a.result or {}).get("summary"),
    }
    playbook = (a.params or {}).get("playbook")
    if playbook:
        data["params"]["playbook_name"] = playbook.get("name")
    if full:
        data["result"] = a.result or {}
    return data


async def list_analyses(db: AsyncSession, principal: Any, *, kind: str | None, case_id: uuid.UUID | None,
                        limit: int = 100) -> list[dict[str, Any]]:
    stmt = select(Analysis, Case.title).outerjoin(Case, Case.id == Analysis.case_id).where(
        Analysis.tenant_id == principal.tenant_id)
    if kind:
        stmt = stmt.where(Analysis.kind == kind)
    if case_id:
        stmt = stmt.where(Analysis.case_id == case_id)
    rows = (await db.execute(stmt.order_by(Analysis.created_at.desc()).limit(limit))).all()
    return [serialize(a, case_title=t) for a, t in rows]


# ---------------------------------------------------------------- create
async def _playbook_snapshot(db: AsyncSession, principal: Any, params: dict[str, Any]) -> dict[str, Any]:
    if params.get("playbook_id"):
        p = await studio.get_playbook_for(db, principal, uuid.UUID(str(params["playbook_id"])))
        return {"name": p.name, "rules": (p.rules or [])[:MAX_RULES]}
    key = params.get("playbook_key") or "commercial_india"
    p = tpl.PLAYBOOK_BY_KEY.get(key)
    if p is None:
        raise bad_request("Choose a playbook.")
    return {"name": p["name"], "rules": p["rules"][:MAX_RULES]}


async def create(db: AsyncSession, principal: Any, *, kind: str, title: str | None, case_id: uuid.UUID | None,
                 sources: list[dict[str, Any]], params: dict[str, Any]) -> Analysis:
    if kind not in KINDS:
        raise bad_request("Unknown analysis.")
    case = await studio.get_case(db, principal, case_id)
    params = dict(params or {})
    inputs: list[dict[str, Any]] = []
    if kind == "chronology":
        if case is None:
            raise bad_request("Choose the case to build a chronology for.")
        docs = (await db.scalars(
            select(Document).where(Document.case_id == case.id, Document.status == "ready")
            .order_by(Document.created_at).limit(40)
        )).all()
        for d in docs:
            if (d.text_content or "").strip():
                inputs.append({"type": "document", "id": str(d.id), "name": d.title or d.original_name,
                               "text": d.text_content[:60_000]})
        title = title or f"Chronology - {case.title}"
    else:
        needed = {"citations": 1, "review": 1, "translate": 1, "compare": 2, "table": 1}[kind]
        if len(sources) < needed:
            raise bad_request("Choose two versions to compare." if kind == "compare" else "Choose a document to work on.")
        limit = MAX_TABLE_DOCS if kind == "table" else needed
        for spec in sources[:limit]:
            if spec.get("type") != "text" and not spec.get("id"):
                raise bad_request("Select a source for each document.")
            src = await studio.load_source(db, principal, spec)
            if case and src.get("case_id") and src["case_id"] != str(case.id):
                raise bad_request("Choose a source from this case.")
            if kind == "table":
                src["text"] = src["text"][:60_000]
            inputs.append(src)
        if kind == "citations":
            title = title or f"Citation check - {inputs[0]['name']}"
        elif kind == "review":
            params["playbook"] = await _playbook_snapshot(db, principal, params)
            title = title or f"{inputs[0]['name']} - {params['playbook']['name']}"
        elif kind == "compare":
            title = title or f"{inputs[0]['name']} → {inputs[1]['name']}"
        elif kind == "translate":
            target = params.get("target_language")
            if target not in studio.LANGUAGES:
                raise bad_request("Choose the language to translate into.")
            if len(inputs[0]["text"]) > MAX_TRANSLATE_CHARS:
                raise bad_request(f"Documents up to {MAX_TRANSLATE_CHARS // 1000}k characters can be translated at once. "
                                  "Split longer documents into parts.")
            title = title or f"{inputs[0]['name']} - {studio.language_name(target)}"
        elif kind == "table":
            columns = [clip(str(c).strip(), 80) for c in (params.get("columns") or []) if str(c).strip()]
            if not columns:
                preset = next((p for p in tpl.TABLE_PRESETS if p["key"] == params.get("preset")), tpl.TABLE_PRESETS[0])
                columns = preset["columns"]
            params["columns"] = list(dict.fromkeys(columns))[:MAX_TABLE_COLUMNS]
            title = title or f"Table review - {len(inputs)} document{'s' if len(inputs) > 1 else ''}"
        if case is None:
            linked = next((i.get("case_id") for i in inputs if i.get("case_id")), None)
            if linked:
                case = await db.get(Case, uuid.UUID(linked))
    a = Analysis(tenant_id=principal.tenant_id, case_id=case.id if case else None, created_by=principal.id, kind=kind,
                 title=clip(title or KINDS[kind], 240), status="processing", inputs=inputs, params=params, result={})
    db.add(a)
    await db.flush()
    from app.core.jobs import enqueue_after_commit

    enqueue_after_commit(db, "run_analysis", str(a.id))
    return a


async def rerun(db: AsyncSession, a: Analysis) -> Analysis:
    if a.status == "processing":
        raise bad_request("This is still running.")
    a.status, a.error, a.result, a.completed_at = "processing", None, {}, None
    from app.core.jobs import enqueue_after_commit

    enqueue_after_commit(db, "run_analysis", str(a.id))
    return a


# ---------------------------------------------------------------- run
async def run(db: AsyncSession, analysis_id: uuid.UUID) -> None:
    a = await db.get(Analysis, analysis_id, with_for_update=True)
    if a is None or a.status != "processing":
        return
    try:
        if a.kind == "citations":
            src = a.inputs[0]
            refs = await authorities.check_edition(db, a.tenant_id, src["text"])
            result = authorities.citation_report(src, refs)
        elif a.kind == "review":
            result = await _review(a)
        elif a.kind == "table":
            result = await _table(a)
        elif a.kind == "compare":
            result = await _compare(a)
        elif a.kind == "translate":
            result = await _translate(a)
        else:
            result = await _chronology(db, a)
        a.result, a.status, a.error = result, "ready", None
    except AppError as exc:
        a.status, a.error = "failed", exc.message
    except Exception:
        log.exception("analysis %s failed", a.id)
        a.status, a.error = "failed", "Something went wrong while working on this. Please try again."
    a.completed_at = now_utc()
    await db.flush()
    from app.modules.notifications.service import notify

    await notify(db, a.created_by, kind="analysis.ready" if a.status == "ready" else "analysis.failed",
                 title=f"{KINDS.get(a.kind, 'Review')} {'ready' if a.status == 'ready' else 'failed'}: {clip(a.title, 120)}",
                 body=a.error or "", link=f"/lawyer/review/{a.id}", tenant_id=a.tenant_id)
    publish_after_commit(db, [a.created_by], "analysis.updated", {"id": str(a.id), "status": a.status, "kind": a.kind})


# ---------------------------------------------------------------- playbook review
REVIEW_PROMPT = (
    "You review agreements for an Indian law firm against the firm's standard position on one topic. "
    "Read the candidate clauses and reply with JSON only:\n"
    '{"status": "matches" | "deviates" | "missing", '
    '"clause": "<the [ref] of the clause that deals with the topic, or empty if missing>", '
    '"quote": "<exact words copied from that clause showing the point, max 30 words>", '
    '"finding": "<1-2 sentences: what the document says and how it compares with the position>", '
    '"suggestion": "<if it deviates or is missing: full replacement wording for the clause (without its number) '
    'that meets the position; otherwise empty>"}\n'
    "Use only the clause text. Never invent facts."
)


def _rank_clauses(clauses: list[dict[str, Any]], rule: dict[str, Any]) -> list[tuple[float, dict[str, Any]]]:
    keys = [k.lower() for k in rule.get("keywords") or []] or _WORD_RE.findall(rule.get("topic", "").lower())
    topic_words = set(_WORD_RE.findall(rule.get("topic", "").lower()))
    scored = []
    for c in clauses:
        body = c["text"].lower()
        head = f"{c.get('heading', '')} {c.get('section', '')}".lower()
        score = sum(min(body.count(k), 3) for k in keys) + sum(3 for k in keys if k in head)
        score += sum(2 for w in topic_words if w in head)
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: (-x[0], x[1]["index"]))
    return scored


async def _review(a: Analysis) -> dict[str, Any]:
    src = a.inputs[0]
    clauses = textops.split_clauses(src["text"])
    if not clauses:
        raise bad_request("No clauses could be read from this document.")
    playbook = (a.params or {}).get("playbook") or {}
    findings: list[dict[str, Any]] = []
    used_model = False
    for rule in playbook.get("rules", []):
        risk = rule.get("risk", "medium")
        ranked = _rank_clauses(clauses, rule)[:3]
        base = {"rule_id": rule.get("id"), "topic": rule.get("topic"), "position": rule.get("position"),
                "preferred": rule.get("preferred", ""), "state": "open"}
        if not ranked:
            findings.append({**base, "status": "missing" if rule.get("required", True) else "not_addressed",
                             "risk": risk if rule.get("required", True) else "low", "clause_ref": None, "quote": "",
                             "verified": False, "finding": f"No clause dealing with {rule.get('topic', '').lower()} was found.",
                             "suggestion": rule.get("preferred", "")})
            continue
        candidates = "\n\n".join(f"[{c['ref']}] {clip(c['text'], 1400)}" for _, c in ranked)
        data = await llm.complete_json([
            ("system", REVIEW_PROMPT),
            ("human", f"Topic: {rule.get('topic')}\nFirm's standard position: {rule.get('position')}\n\n"
                      f"Candidate clauses:\n{candidates}"),
        ], max_tokens=600)
        top = ranked[0][1]
        if not data:
            findings.append({**base, "status": "review", "risk": risk, "clause_ref": top["ref"], "quote": "",
                             "verified": False,
                             "finding": f"Clause {top['ref']} appears to deal with {rule.get('topic', '').lower()}. "
                                        "Check it against your position.",
                             "suggestion": rule.get("preferred", "")})
            continue
        used_model = True
        status = str(data.get("status") or "").strip().lower()
        status = status if status in ("matches", "deviates", "missing") else "review"
        ref = str(data.get("clause") or "").strip().strip("[]")
        clause = next((c for _, c in ranked if c["ref"] == ref), None)
        if status == "missing":
            clause = None
        elif clause is None:
            clause = top
        quote = clip(str(data.get("quote") or "").strip().strip('"“”'), 300)
        verified = bool(clause and quote and quote_found(quote, clause["text"]))
        suggestion = "" if status == "matches" else clip(str(data.get("suggestion") or "").strip(), 2500)
        findings.append({
            **base, "status": status, "risk": "ok" if status == "matches" else risk,
            "clause_ref": clause["ref"] if clause else None, "quote": quote if verified else "", "verified": verified,
            "finding": clip(str(data.get("finding") or "").strip(), 700) or "See the clause.",
            "suggestion": suggestion or ("" if status == "matches" else rule.get("preferred", "")),
            "state": "accepted" if status == "matches" else "open",
        })
    order = {"high": 0, "medium": 1, "low": 2, "ok": 3}
    findings.sort(key=lambda f: (order.get(f["risk"], 2), f["clause_ref"] is None))
    summary = {
        "high": sum(1 for f in findings if f["risk"] == "high"),
        "medium": sum(1 for f in findings if f["risk"] == "medium"),
        "low": sum(1 for f in findings if f["risk"] == "low"),
        "matches": sum(1 for f in findings if f["status"] == "matches"),
        "missing": sum(1 for f in findings if f["status"] in ("missing", "not_addressed")),
        "total": len(findings),
    }
    return {"playbook": playbook.get("name"), "document": src["name"], "source": {k: src.get(k) for k in ("type", "id")},
            "clauses": [{"ref": c["ref"], "heading": c["heading"], "text": c["text"]} for c in clauses],
            "findings": findings, "summary": summary, "by": "assistant" if used_model else "rules"}


# ---------------------------------------------------------------- table review
TABLE_PROMPT = (
    "You extract information from an Indian legal document for a review table. For each requested column, "
    "answer briefly from the document text only. Reply with JSON only, one key per column exactly as named:\n"
    '{"<column>": {"value": "<short answer, or \\"Not stated\\">", "quote": "<exact words copied from the '
    'document supporting the answer, max 25 words, or empty>"}}\nNever guess or invent."'
)
_FIELD_FALLBACK = {
    "parties": "parties", "date": "dates", "effective date": "dates", "amounts": "amounts", "next date": "next_dates",
    "document type": None,
}


def _relevant_text(text: str, columns: list[str], budget: int = 7000) -> tuple[str, list[str]]:
    paras = textops.paragraphs(text) or [text]
    head = clip(text, 1500)
    chosen: list[int] = []
    for col in columns:
        words = set(_WORD_RE.findall(col.lower())) - {"and", "the", "for"}
        scored = sorted(((sum(p.lower().count(w) for w in words), i) for i, p in enumerate(paras)), reverse=True)
        for score, i in scored[:2]:
            if score and i not in chosen:
                chosen.append(i)
    parts, used = [head], len(head)
    for i in sorted(chosen):
        p = clip(paras[i], 1200)
        if p[:200] in head or used + len(p) > budget:
            continue
        parts.append(p)
        used += len(p)
    return "\n\n".join(parts), paras


def _locate(quote: str, paras: list[str]) -> str | None:
    q = _norm(quote)
    for i, p in enumerate(paras):
        if q and q in _norm(p):
            return f"¶{i + 1}"
    return None


async def _table(a: Analysis) -> dict[str, Any]:
    columns: list[str] = (a.params or {}).get("columns") or tpl.TABLE_PRESETS[0]["columns"]
    rows = []
    used_model = False
    for src in a.inputs:
        excerpt, paras = _relevant_text(src["text"], columns)
        data = await llm.complete_json([
            ("system", TABLE_PROMPT),
            ("human", "Columns:\n" + "\n".join(f"- {c}" for c in columns) + f"\n\nDocument: {src['name']}\n\n{excerpt}"),
        ], max_tokens=900)
        cells: dict[str, Any] = {}
        lowered = {str(k).strip().lower(): v for k, v in data.items()} if isinstance(data, dict) else {}
        for col in columns:
            raw = lowered.get(col.lower())
            if not isinstance(raw, (dict, str)):
                cells[col] = {"value": "", "quote": "", "ref": None, "status": "unavailable"}
                continue
            used_model = True
            if isinstance(raw, str):
                raw = {"value": raw, "quote": ""}
            value = clip(str((raw or {}).get("value") or "").strip(), 400) if isinstance(raw, dict) else ""
            quote = clip(str((raw or {}).get("quote") or "").strip().strip('"“”'), 300) if isinstance(raw, dict) else ""
            verified = bool(quote and quote_found(quote, src["text"]))
            if value.lower() in ("", "not stated", "n/a", "none", "not mentioned", "not specified"):
                value, status = "", "not_found"
            else:
                status = "verified" if verified else "unverified"
            cells[col] = {"value": value, "quote": quote if verified else "", "ref": _locate(quote, paras) if verified else None,
                          "status": status}
        rows.append({"document": src["name"], "source": {k: src.get(k) for k in ("type", "id")}, "cells": cells})
    if not used_model and a.inputs:
        raise _unavailable("review")
    filled = sum(1 for r in rows for c in r["cells"].values() if c["value"])
    verified = sum(1 for r in rows for c in r["cells"].values() if c["status"] == "verified")
    return {"columns": columns, "rows": rows,
            "summary": {"documents": len(rows), "cells": len(rows) * len(columns), "filled": filled, "verified": verified}}


# ---------------------------------------------------------------- compare
EXPLAIN_PROMPT = (
    "You explain contract changes to an Indian lawyer. For each numbered change, write one short sentence on what "
    "it means in practice and which party it favours. Reply with JSON only: "
    '{"explanations": [{"id": <number>, "impact": "<sentence>"}]}. Use only the text shown.'
)


async def _compare(a: Analysis) -> dict[str, Any]:
    original, revised = a.inputs[0], a.inputs[1]
    result = textops.compare_texts(original["text"], revised["text"])
    substantive = [c for c in result["changes"] if c["nature"] == "substantive"][:18]
    for i in range(0, len(substantive), 6):
        batch = substantive[i:i + 6]
        listing = "\n\n".join(
            f"#{c['id']} ({c['ref']}{' ' + c['heading'] if c['heading'] else ''}, {c['kind']})\n"
            f"Before: {clip(c['before'], 450) or '(none)'}\nAfter: {clip(c['after'], 450) or '(none)'}"
            for c in batch)
        data = await llm.complete_json([("system", EXPLAIN_PROMPT), ("human", listing)], max_tokens=700)
        for item in (data or {}).get("explanations") or []:
            if not isinstance(item, dict):
                continue
            try:
                cid = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            for c in batch:
                if c["id"] == cid and str(item.get("impact") or "").strip():
                    c["explanation"] = clip(str(item["impact"]).strip(), 400)
    result["labels"] = [original["name"], revised["name"]]
    result["summary"] = result.pop("stats")
    return result


# ---------------------------------------------------------------- translation
TRANSLATE_PROMPT = (
    "You are a legal translator for Indian courts. Translate each numbered paragraph from {src} into {tgt}. "
    "Keep the meaning exact, and use the legal terms Indian courts use in {tgt}. Keep numbering, headings, names, "
    "dates, amounts, case numbers and section numbers exactly as written; keep defined terms consistent and put the "
    "original English term in brackets the first time it appears if there is no settled equivalent. "
    'Reply with JSON only: {{"paragraphs": ["<translation of 1>", "<translation of 2>", ...]}} with exactly {n} items.'
)


def _batches(paras: list[str], limit: int = 1400) -> list[list[int]]:
    out: list[list[int]] = []
    cur: list[int] = []
    size = 0
    for i, p in enumerate(paras):
        if cur and (size + len(p) > limit or len(cur) >= 8):
            out.append(cur)
            cur, size = [], 0
        cur.append(i)
        size += len(p)
    if cur:
        out.append(cur)
    return out


def _script_ok(text: str, lang: str) -> bool:
    if lang == "en":
        return detect_script_language(text, default="en") == "en"
    if lang in ("as", "bn"):
        return detect_script_language(text) == "bn"
    if lang in ("mr", "hi"):
        return detect_script_language(text) == "hi"
    return detect_script_language(text) == lang


async def translate_paragraphs(paras: list[str], target: str, source: str = "en") -> list[str]:
    """Translate paragraphs in small batches; raises if the model isn't available."""
    out: list[str | None] = [None] * len(paras)
    src_name, tgt_name = studio.language_name(source), studio.language_name(target)

    async def one(text: str) -> str | None:
        reply = await llm.complete([
            ("system", f"Translate this Indian legal text from {src_name} into {tgt_name}. Keep numbering, names, "
                       "dates, amounts and section numbers exactly. Reply with the translation only."),
            ("human", text),
        ], temperature=0.1, max_tokens=min(1800, 300 + len(text)))
        return reply.strip() if reply and reply.strip() else None

    for batch in _batches(paras):
        listing = "\n".join(f"{n + 1}. {paras[i]}" for n, i in enumerate(batch))
        data = await llm.complete_json([
            ("system", TRANSLATE_PROMPT.format(src=src_name, tgt=tgt_name, n=len(batch))),
            ("human", listing),
        ], temperature=0.1, max_tokens=min(3000, 400 + sum(len(paras[i]) for i in batch) * 2))
        items = (data or {}).get("paragraphs") if isinstance(data, dict) else None
        if isinstance(items, list) and len(items) == len(batch) and all(isinstance(x, str) and x.strip() for x in items):
            for i, text in zip(batch, items):
                out[i] = re.sub(r"^\d{1,3}\.\s+(?=\S)", "", text.strip()) if not re.match(r"^\d", paras[i]) else text.strip()
        else:
            for i in batch:
                out[i] = await one(paras[i])
    if all(x is None for x in out):
        raise _unavailable("translation")
    return [x if x is not None else paras[i] for i, x in enumerate(out)]


async def translate_text(text: str, target: str) -> str | None:
    """Translate a whole document body (used for drafts written in another language)."""
    paras = textops.paragraphs(text)
    try:
        translated = await translate_paragraphs(paras, target)
    except AppError:
        return None
    return "\n\n".join(translated)


_FIGURE = re.compile(r"[+\-−]?\d+(?:[.,:/\-]\d+)*(?:[%‰])?")


def translation_checks(source: str, translation: str, target: str) -> dict:
    # Preserve punctuation, signs and repeated amounts. Report changes even in fluent output.
    left = Counter(_FIGURE.findall(source))
    right = Counter(_FIGURE.findall(translation))
    flags = []
    if left != right:
        for label, differences in (("Missing or changed", left-right), ("Added or changed", right-left)):
            if differences:
                flags.append(label + " · " + ", ".join(differences.elements()))
    elif _FIGURE.findall(source) != _FIGURE.findall(translation):
        flags.append("Figures appear in a different order")
    if any(c.isalpha() for c in source) and (source == translation or not _script_ok(translation, target)):
        flags.append("Check for untranslated text")
    return {"source": source, "translation": translation, "checked": not flags, "flags": flags}


async def _translate(a: Analysis) -> dict[str, Any]:
    src = a.inputs[0]
    target = (a.params or {}).get("target_language", "en")
    paras = textops.paragraphs(src["text"])
    source_lang = detect_script_language(src["text"][:4000], default="en")
    if source_lang == target:
        raise bad_request("This document already appears to be in that language.")
    translated = await translate_paragraphs(paras, target, source_lang)
    pairs = [translation_checks(s, t, target) for s, t in zip(paras, translated, strict=True)]
    return {"source_language": source_lang, "target_language": target, "document": src["name"], "pairs": pairs,
            "summary": {"paragraphs": len(pairs), "flagged": sum(1 for p in pairs if not p["checked"])}}


# ---------------------------------------------------------------- chronology
CHRONO_PROMPT = (
    "You build a litigation chronology for an Indian advocate. Each numbered line is a sentence from the document, "
    "with the date found in it. For each line that records a real event in the matter (not a statute year or a "
    "printing date), write a short event description (max 18 words, past tense). Reply with JSON only: "
    '{"events": [{"n": <line number>, "event": "<description>"}]}. Skip lines that are not events. Never add facts.'
)


def _dated_sentences(text: str) -> list[tuple[date, str, int]]:
    out: list[tuple[date, str, int]] = []
    paras = textops.paragraphs(text)
    for pi, para in enumerate(paras):
        for sent in textops.sentences(para):
            if len(sent) < 12:
                continue
            for m in list(DATE_NUM_RE.finditer(sent)) + list(DATE_TXT_RE.finditer(sent)):
                d = _to_date(m.group(0))
                if d and 1950 <= d.year <= 2100:
                    out.append((d, clip(sent, 400), pi + 1))
                    break
    return out


async def _chronology(db: AsyncSession, a: Analysis) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    used_model = False
    for src in a.inputs:
        found = _dated_sentences(src["text"])[:40]
        if not found:
            continue
        described: dict[int, str] = {}
        data = await llm.complete_json([
            ("system", CHRONO_PROMPT),
            ("human", "\n".join(f"{n + 1}. ({d.isoformat()}) {s}" for n, (d, s, _) in enumerate(found))),
        ], max_tokens=900)
        if data and isinstance(data.get("events"), list):
            used_model = True
            for item in data["events"]:
                try:
                    n = int(item.get("n")) - 1
                except (TypeError, ValueError, AttributeError):
                    continue
                if 0 <= n < len(found) and str(item.get("event") or "").strip():
                    described[n] = clip(str(item["event"]).strip(), 200)
        for n, (d, sentence, para_no) in enumerate(found):
            if data and n not in described and used_model:
                continue  # the model judged it not to be an event
            label = described.get(n) or clip(sentence, 160)
            key = (d.isoformat(), _norm(label)[:50])
            if key in seen:
                continue
            seen.add(key)
            events.append({"date": d.isoformat(), "event": label, "quote": sentence, "source_type": "document",
                           "source_name": src["name"], "document_id": src.get("id"), "ref": f"¶{para_no}"})
    if a.case_id:
        case = await db.get(Case, a.case_id)
        if case is not None and case.filing_date:
            events.append({"date": case.filing_date.isoformat(), "event": "Case filed", "quote": "",
                           "source_type": "record", "source_name": "Case details", "document_id": None, "ref": None})
        hearings = (await db.scalars(select(Hearing).where(Hearing.case_id == a.case_id)
                                     .order_by(Hearing.starts_at))).all()
        for h in hearings:
            status = {"completed": "Hearing held", "adjourned": "Hearing adjourned", "cancelled": "Hearing cancelled"}.get(
                h.status, "Hearing listed")
            detail = f"{status}: {h.purpose}" if h.purpose else status
            if h.outcome_notes:
                detail += f" - {clip(h.outcome_notes, 140)}"
            events.append({"date": to_ist(h.starts_at).date().isoformat(), "event": detail, "quote": "",
                           "source_type": "hearing", "source_name": "Hearing record", "document_id": None, "ref": None,
                           "upcoming": h.status == "scheduled"})
    events.sort(key=lambda e: (e["date"], e["source_type"] != "record"))
    return {"events": events, "summary": {"events": len(events), "documents": len(a.inputs)},
            "by": "assistant" if used_model else "rules"}


# ---------------------------------------------------------------- finding actions
async def set_finding_state(a: Analysis, index: int, state: str) -> dict[str, Any]:
    findings = list((a.result or {}).get("findings") or [])
    if not 0 <= index < len(findings):
        raise bad_request("That finding doesn't exist.")
    findings[index] = {**findings[index], "state": state}
    a.result = {**a.result, "findings": findings}
    return findings[index]


async def apply_suggestion(db: AsyncSession, principal: Any, a: Analysis, index: int, text: str | None) -> dict[str, Any]:
    """Write a finding's suggested wording into the reviewed draft (as a new version)."""
    from app.modules.studio import drafting

    findings = list((a.result or {}).get("findings") or [])
    if not 0 <= index < len(findings):
        raise bad_request("That finding doesn't exist.")
    f = findings[index]
    source = (a.result or {}).get("source") or {}
    if source.get("type") != "draft":
        raise bad_request("Suggestions can be applied when you review one of your drafts.")
    replacement = (text or f.get("suggestion") or "").strip()
    if not replacement:
        raise bad_request("There's no suggested wording for this point.")
    draft = await studio.get_draft_for(db, principal, uuid.UUID(source["id"]), lock=True)
    clause = next((c for c in (a.result or {}).get("clauses") or [] if c["ref"] == f.get("clause_ref")), None)
    if clause and clause["text"] in draft.body:
        body = draft.body.replace(clause["text"], replacement, 1)
        note = f"Applied review suggestion to clause {clause['ref']}"
    elif clause is None:
        body = draft.body.rstrip() + "\n\n" + replacement + "\n"
        note = f"Added a clause on {f.get('topic', 'a review point').lower()}"
    else:
        raise bad_request("That clause has changed in the draft since the review. Edit it in the draft instead.")
    await drafting.save_body(db, principal, draft, body, note)
    findings[index] = {**f, "state": "resolved"}
    a.result = {**a.result, "findings": findings}
    return {"draft_id": draft.id, "version": draft.version}


# ---------------------------------------------------------------- export
def csv_cell(value: str | None) -> str:
    # Treat pasted filenames, column names, quotations and model output as data.
    value = value or ""
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def export(a: Analysis, *, evidence: bool = False) -> tuple[bytes, str, str]:
    """(bytes, filename, mime) for an analysis."""
    r = a.result or {}
    safe = re.sub(r"[^\w\- ]+", "", a.title).strip()[:80] or "analysis"
    docx_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if a.kind == "citations":
        return authorities.export_report(r), f"{safe}.docx", docx_mime
    if a.kind == "table":
        import csv
        import io

        buf = io.StringIO()
        writer = csv.writer(buf)
        cols = r.get("columns") or []
        if evidence:
            writer.writerow(["Document", "Column", "Answer", "Quote status", "Reference", "Source text"])
        else:
            writer.writerow(["Document", *map(csv_cell, cols)])
        for row in r.get("rows") or []:
            if evidence:
                for col in cols:
                    cell = row["cells"].get(col) or {}
                    writer.writerow(map(csv_cell, [row["document"], col, cell.get("value", ""),
                        cell.get("status", ""), cell.get("ref") or "", cell.get("quote") or ""]))
            else:
                writer.writerow(map(csv_cell, [row["document"], *[(row["cells"].get(c) or {}).get("value") for c in cols]]))
        suffix = " - sources" if evidence else ""
        return ("\ufeff" + buf.getvalue()).encode("utf-8"), f"{safe}{suffix}.csv", "text/csv; charset=utf-8"
    if a.kind == "compare":
        labels = tuple(r.get("labels") or ["Original", "Revised"])
        return textops.build_redline_docx(a.title, {**r, "stats": r.get("summary") or {}}, labels=labels), f"{safe} - redline.docx", docx_mime
    if a.kind == "translate":
        body = "\n\n".join(p["translation"] for p in r.get("pairs") or [])
        return textops.build_docx(body, title=None), f"{safe}.docx", docx_mime
    if a.kind == "chronology":
        lines = []
        for e in r.get("events") or []:
            d = date.fromisoformat(e["date"])
            src = e["source_name"] + (f", {e['ref']}" if e.get("ref") else "")
            lines.append(f"**{studio.long_date(d)}** - {e['event']} *({src})*")
        return textops.build_report_docx(a.title, [("", lines or ["No dated events were found."])]), f"{safe}.docx", docx_mime
    sections: list[tuple[str, list[str]]] = []
    s = r.get("summary") or {}
    sections.append(("Summary", [f"Reviewed “{r.get('document', '')}” against the {r.get('playbook', '')} playbook: "
                                 f"{s.get('high', 0)} high, {s.get('medium', 0)} medium and {s.get('low', 0)} low risk "
                                 f"points; {s.get('matches', 0)} in line with the playbook."]))
    for f in r.get("findings") or []:
        paras = [f"**Status:** {f['status'].replace('_', ' ')} · **Risk:** {f['risk']}"
                 + (f" · **Clause:** {f['clause_ref']}" if f.get("clause_ref") else ""),
                 f"**Position:** {f['position']}", f"**Finding:** {f['finding']}"]
        if f.get("quote"):
            paras.append(f"**Document says:** “{f['quote']}”")
        if f.get("suggestion"):
            paras.append(f"**Suggested wording:** {f['suggestion']}")
        sections.append((f["topic"], paras))
    return textops.build_report_docx(a.title, sections), f"{safe} - review.docx", docx_mime


def amount_text(n: int) -> str:
    return format_inr(n)
