"""Information extraction from Indian legal documents.

Pattern matching pulls out identifiers that must be exact (CNR, case and FIR numbers, sections,
amounts, dates). The language model adds a document type, a plain-language summary and a
next-date hint; its output is validated and never overrides exact matches.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.ai import llm
from app.core.text import clip

DOC_TYPES: dict[str, str] = {
    "fir": "FIR",
    "chargesheet": "Chargesheet / final report",
    "court_order": "Court order",
    "judgment": "Judgment",
    "summons": "Summons / court notice",
    "legal_notice": "Legal notice",
    "petition": "Petition / plaint / complaint",
    "affidavit": "Affidavit",
    "agreement": "Agreement / contract",
    "property_deed": "Property document",
    "rental_agreement": "Rental agreement",
    "cheque": "Cheque / bank return memo",
    "bank_statement": "Bank statement / loan document",
    "identity": "Identity proof",
    "medical": "Medical record",
    "invoice": "Bill / invoice / receipt",
    "letter": "Letter / email",
    "photo": "Photo / evidence",
    "other": "Other document",
}

_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("fir", ("first information report", "f.i.r", "fir no", "section 173 bnss", "section 154 cr.p.c", "154 crpc")),
    ("chargesheet", ("final report", "charge sheet", "chargesheet", "section 193 bnss", "173 cr.p.c")),
    ("judgment", ("judgment", "judgement", "in the result", "is hereby acquitted", "is convicted")),
    ("summons", ("summons", "you are hereby summoned", "hereby required to appear")),
    ("court_order", ("order", "court", "posted to", "adjourned to", "hon'ble")),
    ("legal_notice", ("legal notice", "notice under section", "take notice", "under instructions from my client")),
    ("petition", ("petitioner", "plaintiff", "complainant", "prayer", "humbly prays", "plaint")),
    ("affidavit", ("affidavit", "solemnly affirm", "deponent")),
    ("rental_agreement", ("rental agreement", "lease deed", "tenant", "landlord", "monthly rent")),
    ("property_deed", ("sale deed", "patta", "encumbrance", "survey no", "conveyance", "gift deed", "settlement deed")),
    ("agreement", ("agreement", "this deed", "party of the first part", "witnesseth", "memorandum of understanding")),
    ("cheque", ("cheque", "return memo", "dishonour", "insufficient funds", "funds insufficient", "payee")),
    ("bank_statement", ("statement of account", "loan account", "sanction letter", "emi", "outstanding balance")),
    ("identity", ("aadhaar", "income tax department", "permanent account number", "election commission", "passport")),
    ("medical", ("hospital", "discharge summary", "diagnosis", "patient", "wound certificate", "post mortem")),
    ("invoice", ("invoice", "receipt", "bill no", "gstin", "amount paid")),
    ("letter", ("dear sir", "dear madam", "yours faithfully", "yours sincerely", "subject:")),
]

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

CNR_RE = re.compile(r"\b([A-Z]{4}\d{12})\b")
CASE_NO_RE = re.compile(
    r"\b((?:O\.?S|C\.?C|S\.?T\.?C|S\.?C|Crl\.?\s?O\.?P|Crl\.?\s?M\.?P|Crl\.?\s?A|Crl\.?\s?R\.?C|W\.?P|W\.?A|C\.?M\.?A|"
    r"C\.?R\.?P|H\.?M\.?O\.?P|M\.?C|C\.?S|A\.?S|S\.?A|R\.?C\.?O\.?P|E\.?P|I\.?A|O\.?P|M\.?A\.?C\.?T\.?O\.?P|C\.?O\.?P|"
    r"C\.?C\.?No|CC|OS|WP|CS|EP|OP)\.?\s*(?:No\.?|Nos\.?|Number)?\s*\d{1,6}\s*(?:/|of)\s*(?:19|20)\d{2})",
    re.I,
)
FIR_RE = re.compile(
    r"\b(?:F\.?I\.?R\.?|Crime|Cr\.)\s*(?:No\.?|Number)?\s*[:\-]?\s*(\d{1,5})\s*(?:/|of)\s*((?:19|20)\d{2})", re.I
)
SECTION_RE = re.compile(
    r"\b(?:Sections?|Secs?\.?|u/s\.?|U/S\.?|under section)\s*"
    r"(\d{1,4}[A-Z]?(?:\(\d+\))?(?:\s*(?:,|and|&|/|r/w)\s*\d{1,4}[A-Z]?(?:\(\d+\))?)*)"
    r"(?:\s*(?:of\s+(?:the\s+)?)?(IPC|BNS|BNSS|BSA|Cr\.?\s?P\.?C\.?|CPC|C\.P\.C\.?|N\.?\s?I\.?\s?Act|Negotiable Instruments Act|"
    r"Indian Penal Code|Bharatiya Nyaya Sanhita|Bharatiya Nagarik Suraksha Sanhita|Hindu Marriage Act|H\.M\.Act|"
    r"I\.?T\.?\s?Act|Information Technology Act|Motor Vehicles Act|M\.V\.\s?Act|Consumer Protection Act|Evidence Act|"
    r"Domestic Violence Act|PWDV Act|Dowry Prohibition Act|NDPS Act|POCSO Act|Arbitration and Conciliation Act))?",
    re.I,
)
AMOUNT_RE = re.compile(r"(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d{1,2})?)\s*(?:/-)?\s*(lakhs?|crores?)?", re.I)
DATE_NUM_RE = re.compile(r"\b(\d{1,2})[./-](\d{1,2})[./-]((?:19|20)\d{2})\b")
DATE_TXT_RE = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?,?\s+((?:19|20)\d{2})\b",
    re.I,
)
NEXT_DATE_RE = re.compile(
    r"(?:posted\s+to|adjourned\s+to|next\s+date(?:\s+of\s+hearing)?(?:\s+is)?|call\s+on|list\s+on|stands\s+adjourned\s+to|"
    r"to\s+appear\s+on|hearing\s+on)\s*[:\-]?\s*(?:the\s+)?"
    r"(\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?[A-Za-z]{3,9}\.?,?\s+(?:19|20)\d{2})",
    re.I,
)
POLICE_RE = re.compile(r"\b([A-Z][A-Za-z.]{2,25}(?:\s+[A-Z][A-Za-z.]{2,25}){0,3})\s+(?:Police\s+Station|P\.S\.)", re.M)
COURT_RE = re.compile(
    r"((?:In\s+the\s+)?(?:Court\s+of\s+the\s+)?(?:Hon'?ble\s+)?(?:[A-Z][A-Za-z.]*\s+){0,6}"
    r"(?:Magistrate|Sessions\s+Judge|District\s+Judge|Munsif|Sub[- ]?Judge|Family\s+Court|High\s+Court|City\s+Civil\s+Court|"
    r"Consumer\s+(?:Disputes\s+Redressal\s+)?Commission|Tribunal|Small\s+Causes\s+Court|Commercial\s+Court)"
    r"(?:[ ,]+(?:at|of)\s+[A-Z][A-Za-z]+)?)",
)


def _to_date(text: str) -> date | None:
    text = text.strip()
    m = DATE_NUM_RE.fullmatch(text) or DATE_NUM_RE.search(text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d)  # Indian documents are day-first
        except ValueError:
            return None
    m = DATE_TXT_RE.search(text)
    if m:
        month = _MONTHS.get(m.group(2)[:3].lower())
        try:
            return date(int(m.group(3)), month, int(m.group(1))) if month else None
        except ValueError:
            return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _amount(value: str, unit: str | None) -> int | None:
    try:
        number = float(value.replace(",", ""))
    except ValueError:
        return None
    if unit:
        number *= 100_000 if unit.lower().startswith("lakh") else 10_000_000
    return int(number) if number >= 1 else None


def format_inr(amount: int) -> str:
    s = str(amount)
    if len(s) <= 3:
        return f"₹{s}"
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


def extract_fields(text: str) -> dict[str, Any]:
    text = text or ""
    cnrs = list(dict.fromkeys(CNR_RE.findall(text)))[:5]
    case_numbers = list(dict.fromkeys(re.sub(r"\s+", " ", m).strip() for m in CASE_NO_RE.findall(text)))[:8]
    firs = list(dict.fromkeys(f"{n}/{y}" for n, y in FIR_RE.findall(text)))[:5]
    sections = []
    for nums, act in SECTION_RE.findall(text):
        nums = re.sub(r"\s+", " ", nums).strip()
        act = re.sub(r"\s+", " ", act or "").strip()
        label = f"Section {nums}" + (f" {act}" if act else "")
        if label not in sections:
            sections.append(label)
    amounts = []
    for value, unit in AMOUNT_RE.findall(text):
        amt = _amount(value, unit or None)
        if amt and amt not in amounts:
            amounts.append(amt)
    dates: list[date] = []
    for m in DATE_NUM_RE.finditer(text):
        d = _to_date(m.group(0))
        if d and d not in dates:
            dates.append(d)
    for m in DATE_TXT_RE.finditer(text):
        d = _to_date(m.group(0))
        if d and d not in dates:
            dates.append(d)
    next_dates = []
    for m in NEXT_DATE_RE.finditer(text):
        d = _to_date(m.group(1))
        if d and d not in next_dates:
            next_dates.append(d)
    stations = list(dict.fromkeys(s.strip() for s in POLICE_RE.findall(text)))[:3]
    courts = list(dict.fromkeys(re.sub(r"\s+", " ", c).strip(" ,") for c in COURT_RE.findall(text[:6000])))[:3]
    return {
        "cnr_numbers": cnrs,
        "case_numbers": case_numbers,
        "fir_numbers": firs,
        "sections": sections[:12],
        "amounts": sorted(amounts, reverse=True)[:6],
        "dates": [d.isoformat() for d in sorted(dates)[:12]],
        "next_dates": [d.isoformat() for d in next_dates[:3]],
        "police_stations": stations,
        "courts": courts,
    }


def classify(text: str, filename: str, kind: str) -> str:
    sample = f"{filename}\n{(text or '')[:5000]}".lower()
    if kind in ("jpg", "png", "webp", "tif") and len((text or "").strip()) < 40:
        return "photo"
    best, score = "other", 0
    for doc_type, words in _KEYWORDS:
        hits = sum(1 for w in words if w in sample)
        if doc_type == "court_order" and hits < 3:
            continue
        if hits > score:
            best, score = doc_type, hits
    return best


def _fallback_summary(text: str, doc_type: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return "No readable text was found. It has been saved as a photo or scan."
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    return clip(" ".join(sentences[:2]), 320)


ANALYSIS_PROMPT = (
    "You read Indian legal documents for a law office. Reply with JSON only, with keys: "
    '"doc_type" (one of: ' + ", ".join(DOC_TYPES) + '), "title" (max 8 words, e.g. "FIR 123/2026 - Adyar PS"), '
    '"summary" (2-3 plain-English sentences a client can understand: what this document is and what it means), '
    '"parties" (list of names, max 4), "action_items" (list of up to 3 short follow-ups), '
    '"next_hearing_date" (YYYY-MM-DD only if the document clearly states the next court date, else null). '
    "Use only the text. Never invent numbers, names or dates."
)


async def analyze(text: str, filename: str, kind: str) -> dict[str, Any]:
    fields = extract_fields(text)
    doc_type = classify(text, filename, kind)
    result: dict[str, Any] = {
        "doc_type": doc_type,
        "title": None,
        "summary": _fallback_summary(text, doc_type),
        "fields": fields,
        "by": "rules",
    }
    if len((text or "").strip()) < 40:
        return result
    data = await llm.complete_json(
        [("system", ANALYSIS_PROMPT), ("human", f"File name: {filename}\n\n{clip(text, 6000)}")], max_tokens=450
    )
    if not data:
        return result
    proposed = str(data.get("doc_type") or "").strip()
    if proposed in DOC_TYPES and (doc_type == "other" or proposed != "other"):
        result["doc_type"] = proposed
    title = clip(str(data.get("title") or "").strip(), 120)
    if 3 <= len(title):
        result["title"] = title
    summary = clip(str(data.get("summary") or "").strip(), 900)
    if len(summary) > 20:
        result["summary"] = summary
    parties = [clip(str(p).strip(), 80) for p in (data.get("parties") or []) if str(p).strip()] if isinstance(data.get("parties"), list) else []
    actions = [clip(str(a).strip(), 160) for a in (data.get("action_items") or []) if str(a).strip()] if isinstance(data.get("action_items"), list) else []
    fields["parties"] = parties[:4]
    fields["action_items"] = actions[:3]
    nh = _to_date(str(data.get("next_hearing_date") or ""))
    # Only trust a model-suggested date that also appears in the text.
    if nh and nh.isoformat() in fields["dates"] and nh.isoformat() not in fields["next_dates"]:
        fields["next_dates"].append(nh.isoformat())
    result["by"] = "assistant"
    return result
