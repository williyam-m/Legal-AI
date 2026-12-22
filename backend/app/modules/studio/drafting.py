"""Drafting: from a template or plain instructions to a complete first draft, filled from the matter.

Flow:  prepare (facts found + follow-up questions)  ->  create (queued)  ->  generate (background job)
       ->  edit / refine clauses (versioned)  ->  share for the client's approval  ->  final / export.

Facts (names, dates, amounts) come from the matter, the lawyer's answers or the template defaults; the model
writes only the narrative passages, and anything still unknown is left as a visible blank ``[● …]``.
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.core.errors import AppError, bad_request
from app.core.realtime import publish_after_commit
from app.core.text import clip, display_name
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.cases.models import Case
from app.modules.notifications.service import notify
from app.modules.studio import service as studio
from app.modules.studio import templates as tpl
from app.modules.studio import textops
from app.modules.studio.models import Draft, DraftVersion

log = logging.getLogger(__name__)

STATUS_LABELS = {
    "generating": "Drafting…",
    "draft": "Draft",
    "client_review": "With client",
    "changes_requested": "Changes requested",
    "approved": "Approved by client",
    "final": "Final",
    "failed": "Couldn't draft",
}

PARTS_PROMPT = (
    "You draft documents for an Indian advocate. Document: {title}.\n"
    "Write ONLY the passages requested below, in formal Indian legal {language}, ready to drop into the document. "
    "Use only the facts in 'Matter facts' and 'Instructions'. Never invent names, dates, amounts, section numbers "
    "or case citations; where a needed fact is missing write a blank like [● date of agreement]. "
    "Do not repeat the document heading, the parties block or the signature block. No markdown headings.\n"
    "Reply with JSON only, with exactly these keys:\n{parts}"
)
FREEFORM_PROMPT = (
    "You are a senior Indian advocate drafting a {kind} in {language}. Write the complete document in the usual "
    "Indian format: heading, parties / addressee, subject, numbered paragraphs, prayer or operative part where "
    "relevant, and a signature block for {lawyer}. Follow the instructions and use only the facts given. Prefer "
    "the new criminal laws (BNS, BNSS, BSA) for events after 1 July 2024. Never invent names, dates, amounts, "
    "sections or case citations; leave a blank like [● amount] for anything missing. Use simple markdown: '# ' "
    "for the title line, **bold** for headings inside the text, numbered paragraphs '1.', '2.'. No commentary "
    "before or after the document."
)
QUESTIONS_PROMPT = (
    "An Indian advocate wants to draft: {kind}. Read the instructions and the matter facts, and list up to 5 short "
    "questions whose answers are needed to draft it well and are NOT already in the facts (for example parties, "
    "key dates, amounts, the relief or outcome wanted). Reply with JSON only: "
    '{{"questions": [{{"key": "snake_case_key", "question": "...", "hint": "short example"}}]}}'
)
REFINE_PROMPT = (
    "You revise clauses of Indian legal documents. Rewrite the passage below as instructed. Keep its numbering, "
    "defined terms, party names and formatting, change only what the instruction requires, and never invent "
    "facts. Reply with the rewritten passage only, no commentary."
)

FALLBACK_QUESTIONS = {
    "legal_notice": [("recipient", "Who is the notice addressed to, and their address?"),
                     ("grievance", "What happened, in brief (with dates)?"),
                     ("demand", "What do you demand, and by when?")],
    "agreement": [("parties", "Who are the parties (names, addresses)?"),
                  ("key_terms", "What are the key commercial terms (price, term, deliverables)?"),
                  ("governing_law", "Which city's courts / seat of arbitration?")],
    "petition": [("court", "Which court or forum?"), ("facts", "What are the key facts, with dates?"),
                 ("relief", "What relief is sought?")],
}


# ---------------------------------------------------------------- serialisation
def serialize(d: Draft, *, people: dict[uuid.UUID, User] | None = None, case_title: str | None = None,
              full: bool = False) -> dict[str, Any]:
    people = people or {}
    client = people.get(d.client_id) if d.client_id else None
    data: dict[str, Any] = {
        "id": d.id, "title": d.title, "kind": d.kind,
        "kind_label": tpl.TEMPLATE_CATEGORIES.get(d.kind) or tpl.FREEFORM_KINDS.get(d.kind) or "Document",
        "template_key": d.template_key, "template_id": d.template_id,
        "case_id": d.case_id, "case_title": case_title, "client_id": d.client_id,
        "client_name": client.full_name if client else None,
        "status": d.status, "status_label": STATUS_LABELS.get(d.status, d.status), "version": d.version,
        "language": d.language, "signature_requested": d.signature_requested, "shared_at": d.shared_at, "responded_at": d.responded_at,
        "client_comment": d.client_comment, "document_id": d.document_id, "error": d.error,
        "created_at": d.created_at, "updated_at": d.updated_at,
        "open_blanks": len(textops.open_blanks(d.body)),
    }
    if full:
        data["body"] = d.body
        data["instructions"] = d.instructions
        data["answers"] = d.answers
        data["blanks"] = textops.open_blanks(d.body)
    return data


async def list_drafts(db: AsyncSession, principal: Any, *, case_id: uuid.UUID | None = None,
                      status: str | None = None, q: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    stmt = studio.visible_drafts_stmt(principal)
    if case_id:
        stmt = stmt.where(Draft.case_id == case_id)
    if status:
        stmt = stmt.where(Draft.status == status)
    if q:
        stmt = stmt.where(studio.text_matches(Draft.title, q))
    drafts = (await db.scalars(stmt.order_by(Draft.updated_at.desc()).limit(limit))).all()
    ids = {d.client_id for d in drafts if d.client_id}
    people = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}
    case_ids = {d.case_id for d in drafts if d.case_id}
    titles = dict((await db.execute(select(Case.id, Case.title).where(Case.id.in_(case_ids)))).all()) if case_ids else {}
    return [serialize(d, people=people, case_title=titles.get(d.case_id)) for d in drafts]


async def detail(db: AsyncSession, principal: Any, draft: Draft) -> dict[str, Any]:
    people = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_(
        [x for x in (draft.client_id, draft.created_by) if x])))).all()}
    case_title = await db.scalar(select(Case.title).where(Case.id == draft.case_id)) if draft.case_id else None
    data = serialize(draft, people=people, case_title=case_title, full=True)
    from app.modules.studio.models import DraftSignature
    data["signature_id"] = await db.scalar(select(DraftSignature.id).where(
        DraftSignature.draft_id == draft.id, DraftSignature.version == draft.version,
        DraftSignature.signer_id == draft.client_id))
    if principal.is_lawyer:
        versions = (await db.execute(
            select(DraftVersion.id, DraftVersion.version, DraftVersion.note, DraftVersion.created_at)
            .where(DraftVersion.draft_id == draft.id).order_by(DraftVersion.version.desc())
        )).all()
        data["versions"] = [{"id": v[0], "version": v[1], "note": v[2], "created_at": v[3]} for v in versions]
    else:
        data.pop("instructions", None)
        data.pop("answers", None)
    author = people.get(draft.created_by) if draft.created_by else None
    data["author"] = display_name(author.full_name, author.role) if author else None
    return data


# ---------------------------------------------------------------- prepare
async def prepare(
    db: AsyncSession, principal: Any, *, template_key: str | None, template_id: uuid.UUID | None,
    kind: str | None, case_id: uuid.UUID | None, client_id: uuid.UUID | None, instructions: str,
) -> dict[str, Any]:
    """What we already know and what we still need to ask before drafting."""
    case = await studio.get_case(db, principal, case_id)
    client = await studio.resolve_client(db, principal, case, client_id)
    facts = await studio.matter_facts(db, principal, case=case, client=client)
    spec = await studio.template_spec(db, principal, template_key=template_key, template_id=template_id)
    questions: list[dict[str, Any]] = []
    if spec is not None:
        for f in spec["fields"]:
            src = f.get("source")
            value = facts["values"].get(src) if src else None
            questions.append({
                "key": f["key"], "label": f["label"], "kind": f.get("kind", "text"), "hint": f.get("hint", ""),
                "value": value or f.get("default", ""), "found_in": facts["labels"].get(src) if value else None,
                "required": f.get("required", True),
            })
        title = spec["title"]
    else:
        kind_label = tpl.FREEFORM_KINDS.get(kind or "other", "document")
        title = kind_label
        data = await llm.complete_json([
            ("system", QUESTIONS_PROMPT.format(kind=kind_label)),
            ("human", f"Instructions:\n{clip(instructions, 2000) or '(none)'}\n\nMatter facts:\n{facts['context'] or '(none)'}"),
        ], max_tokens=400)
        raw = data.get("questions") if isinstance(data, dict) else None
        if isinstance(raw, list):
            for q in raw[:5]:
                if isinstance(q, dict) and str(q.get("question") or "").strip():
                    key = re.sub(r"[^a-z0-9_]+", "_", str(q.get("key") or f"q{len(questions) + 1}").lower()).strip("_")
                    questions.append({"key": key or f"q{len(questions) + 1}", "label": clip(str(q["question"]), 160),
                                      "kind": "longtext", "hint": clip(str(q.get("hint") or ""), 120), "value": "",
                                      "found_in": None, "required": False})
        if not questions:
            for key, label in FALLBACK_QUESTIONS.get(kind or "", FALLBACK_QUESTIONS["petition"]):
                questions.append({"key": key, "label": label, "kind": "longtext", "hint": "", "value": "",
                                  "found_in": None, "required": False})
    found = sum(1 for q in questions if q["found_in"])
    return {
        "title": title, "questions": questions, "found": found, "context": facts["context"],
        "client_name": client.full_name if client else None, "case_title": case.title if case else None,
    }


# ---------------------------------------------------------------- create + generate
async def create(
    db: AsyncSession, principal: Any, *, title: str | None, template_key: str | None, template_id: uuid.UUID | None,
    kind: str | None, case_id: uuid.UUID | None, client_id: uuid.UUID | None, instructions: str,
    answers: dict[str, str], language: str,
) -> Draft:
    case = await studio.get_case(db, principal, case_id)
    client = await studio.resolve_client(db, principal, case, client_id)
    spec = await studio.template_spec(db, principal, template_key=template_key, template_id=template_id)
    if spec is None and not (instructions or "").strip() and not any(v.strip() for v in answers.values()):
        raise bad_request("Describe what you want drafted, or pick a template.")
    draft = Draft(
        tenant_id=principal.tenant_id, case_id=case.id if case else None, client_id=client.id if client else None,
        created_by=principal.id,
        title=clip((title or "").strip() or (spec["title"] if spec else tpl.FREEFORM_KINDS.get(kind or "other", "Draft")), 200),
        kind=(spec["category"] if spec else (kind if kind in tpl.FREEFORM_KINDS else "other")),
        template_key=spec["key"] if spec else None, template_id=spec["id"] if spec else None,
        instructions=clip(instructions, 6000), answers={k: clip(str(v), 2000) for k, v in answers.items()},
        body="", language=language if language in studio.LANGUAGES else "en", status="generating", version=0,
    )
    db.add(draft)
    await db.flush()
    from app.core.jobs import enqueue_after_commit

    enqueue_after_commit(db, "generate_draft", str(draft.id))
    return draft


def _answers_text(answers: dict[str, str], labels: dict[str, str]) -> str:
    lines = [f"- {labels.get(k) or textops.label_for(k)}: {v}" for k, v in answers.items() if (v or "").strip()]
    return "\n".join(lines) or "(none)"


async def _write_parts(title: str, parts: dict[str, str], *, facts_text: str, instructions: str,
                       language: str) -> dict[str, str]:
    if not parts:
        return {}
    spec = "\n".join(f'"{k}": {v}' for k, v in parts.items())
    data = await llm.complete_json([
        ("system", PARTS_PROMPT.format(title=title, language=studio.language_name(language), parts=spec)),
        ("human", f"Matter facts:\n{facts_text}\n\nInstructions:\n{instructions or '(none)'}"),
    ], temperature=0.2, max_tokens=1400)
    out = {}
    for key in parts:
        value = (data or {}).get(key)
        if isinstance(value, list):
            value = "\n".join(str(x) for x in value)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
    return out


def _clean_freeform(text: str) -> str:
    text = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", (text or "").strip())
    return text.strip()


async def generate(db: AsyncSession, draft_id: uuid.UUID) -> None:
    draft = await db.get(Draft, draft_id, with_for_update=True)
    if draft is None or draft.status != "generating":
        return
    from app.core.deps import principal_for_user_id

    principal = await principal_for_user_id(db, draft.created_by) if draft.created_by else None
    if principal is None or principal.tenant_id != draft.tenant_id:
        draft.status, draft.error = "failed", "The author of this draft no longer has access."
        return
    case = await db.get(Case, draft.case_id) if draft.case_id else None
    client = await db.get(User, draft.client_id) if draft.client_id else None
    facts = await studio.matter_facts(db, principal, case=case, client=client)
    spec = await studio.template_spec(db, principal, template_key=draft.template_key, template_id=draft.template_id)
    try:
        if spec is not None:
            labels = {f["key"]: f["label"] for f in spec["fields"]}
            values: dict[str, str] = {}
            for f in spec["fields"]:
                given = (draft.answers or {}).get(f["key"])
                src = f.get("source")
                values[f["key"]] = (given if given is not None else (facts["values"].get(src) if src else None)) \
                    or f.get("default", "")
            facts_text = "\n".join(x for x in [facts["context"], _answers_text(values, labels)] if x)
            ai_parts = await _write_parts(spec["title"], spec.get("ai") or {}, facts_text=facts_text,
                                          instructions=draft.instructions, language="en")
            body = textops.fill_template(spec["body"], values, labels, ai_parts)
            if draft.language != "en":
                from app.modules.studio.review import translate_text

                translated = await translate_text(body, draft.language)
                if translated:
                    body = translated
        else:
            kind_label = tpl.FREEFORM_KINDS.get(draft.kind, "document")
            lawyer_name = display_name(principal.user.full_name, principal.user.role)
            text = await llm.complete([
                ("system", FREEFORM_PROMPT.format(kind=kind_label, language=studio.language_name(draft.language),
                                                  lawyer=lawyer_name)),
                ("human", f"Title: {draft.title}\n\nInstructions:\n{draft.instructions or '(none)'}\n\n"
                          f"Answers:\n{_answers_text(draft.answers or {}, {})}\n\nMatter facts:\n{facts['context'] or '(none)'}"),
            ], temperature=0.25, max_tokens=2200)
            body = _clean_freeform(text or "")
            if len(body) < 80:
                raise AppError(503, "assistant_unavailable", "The drafting assistant isn't available right now.")
    except Exception as exc:
        if not isinstance(exc, AppError):
            log.exception("drafting %s failed", draft.id)
            exc = AppError(500, "draft_failed", "Something went wrong while drafting. Please try again.")
        draft.status, draft.error = "failed", exc.message
        await notify(db, draft.created_by, kind="draft.failed", title=f"Couldn't draft: {clip(draft.title, 140)}",
                     body=exc.message, link=f"/lawyer/drafts/{draft.id}", tenant_id=draft.tenant_id)
        await studio.push([draft.created_by], "draft.updated", {"id": str(draft.id), "status": draft.status})
        return
    draft.body = body
    draft.status, draft.error = "draft", None
    await _new_version(db, draft, "First draft", None)
    blanks = len(textops.open_blanks(body))
    await notify(db, draft.created_by, kind="draft.ready", title=f"Draft ready: {clip(draft.title, 140)}",
                 body=f"{blanks} detail{'s' if blanks != 1 else ''} still to fill." if blanks else "Ready to review.",
                 link=f"/lawyer/drafts/{draft.id}", tenant_id=draft.tenant_id)
    await studio.push([draft.created_by], "draft.updated", {"id": str(draft.id), "status": draft.status})


async def _new_version(db: AsyncSession, draft: Draft, note: str, user_id: uuid.UUID | None) -> None:
    latest = await db.scalar(select(func.max(DraftVersion.version)).where(DraftVersion.draft_id == draft.id)) or 0
    draft.version = latest + 1
    db.add(DraftVersion(draft_id=draft.id, version=draft.version, body=draft.body, note=clip(note, 240),
                        created_by=user_id))
    draft.updated_at = now_utc()
    await db.flush()


async def retry(db: AsyncSession, principal: Any, draft: Draft) -> Draft:
    if draft.status != "failed":
        raise bad_request("This draft is already done.")
    draft.status, draft.error = "generating", None
    from app.core.jobs import enqueue_after_commit

    enqueue_after_commit(db, "generate_draft", str(draft.id))
    return draft


# ---------------------------------------------------------------- editing
async def save_body(db: AsyncSession, principal: Any, draft: Draft, body: str, note: str | None, *,
                    title: str | None = None) -> Draft:
    if draft.status == "generating":
        raise bad_request("Please wait until the first draft is ready.")
    next_title = clip(title.strip(), 200) if title and title.strip() else draft.title
    if body != draft.body or next_title != draft.title:
        draft.title = next_title
        draft.shared_at = draft.responded_at = None
        draft.signature_requested = False
        draft.client_comment = None
        draft.document_id = None
        draft.body = body
        if draft.status in ("approved", "final", "client_review", "changes_requested"):
            draft.status = "draft"  # a changed document needs a fresh approval
        await _new_version(db, draft, note or "Edited", principal.id)
        from app.modules.memory import service as memory
        await memory.delete_source(db, "draft", draft.id)
    else:
        draft.updated_at = now_utc()
        await db.flush()
    return draft


async def refine(principal: Any, draft: Draft, passage: str, instruction: str) -> dict[str, Any]:
    passage = (passage or "").strip()
    if not passage:
        raise bad_request("Select the clause you want to change.")
    if passage not in draft.body:
        raise bad_request("That text isn't in the current draft any more. Select it again.")
    revised = await llm.complete([
        ("system", REFINE_PROMPT),
        ("human", f"Document: {draft.title}\nInstruction: {instruction}\n\nPassage:\n{passage}"),
    ], temperature=0.2, max_tokens=min(1800, 200 + len(passage) // 2))
    revised = _clean_freeform(revised or "")
    if not revised:
        raise AppError(503, "assistant_unavailable", "The drafting assistant isn't available right now. Please try again.")
    return {"original": passage, "revised": revised, "segments": textops.word_diff(passage, revised),
            "nature": textops.classify_change(passage, revised)}


async def restore(db: AsyncSession, principal: Any, draft: Draft, version_id: uuid.UUID) -> Draft:
    v = await db.get(DraftVersion, version_id)
    if v is None or v.draft_id != draft.id:
        raise bad_request("That version doesn't belong to this draft.")
    return await save_body(db, principal, draft, v.body, f"Restored version {v.version}")


async def get_version(db: AsyncSession, draft: Draft, version_id: uuid.UUID) -> DraftVersion:
    v = await db.get(DraftVersion, version_id)
    if v is None or v.draft_id != draft.id:
        raise bad_request("That version doesn't belong to this draft.")
    return v


# ---------------------------------------------------------------- client approval
async def share(db: AsyncSession, principal: Any, draft: Draft, message: str | None) -> Draft:
    if not draft.client_id:
        raise bad_request("Link this draft to a client or case before sharing it.")
    if draft.status == "generating" or not draft.body.strip():
        raise bad_request("The draft isn't ready yet.")
    draft.status, draft.shared_at, draft.responded_at, draft.client_comment = "client_review", now_utc(), None, None
    await db.flush()
    await notify(db, draft.client_id, kind="draft.shared", title=f"Please {'sign' if draft.signature_requested else 'review'}: {draft.title}",
                 body=clip(message or "Your lawyer has shared a draft for your approval.", 200),
                 link=f"/client/drafts/{draft.id}", tenant_id=draft.tenant_id)
    if draft.case_id:
        from app.modules.cases.service import add_event

        case = await db.get(Case, draft.case_id)
        await add_event(db, case, "draft_shared", f"Draft shared for your review: {draft.title}",
                        detail=clip(message or "", 600), actor_type="lawyer", actor_id=principal.id,
                        ref_type="draft", ref_id=draft.id)
    publish_after_commit(db, [draft.client_id], "draft.updated", {"id": str(draft.id), "status": draft.status})
    return draft


async def respond(db: AsyncSession, principal: Any, draft: Draft, decision: str, comment: str | None) -> Draft:
    if draft.status != "client_review":
        raise bad_request("This draft isn't waiting for your review.")
    draft.status = "approved" if decision == "approve" else "changes_requested"
    draft.client_comment = clip(comment or "", 4000) or None
    draft.responded_at = now_utc()
    await db.flush()
    lawyer_id = draft.created_by
    if draft.case_id:
        case = await db.get(Case, draft.case_id)
        lawyer_id = case.lead_lawyer_id
        from app.modules.cases.service import add_event

        await add_event(db, case, "draft_reviewed",
                        f"{'Approved' if decision == 'approve' else 'Changes requested'}: {draft.title}",
                        detail=draft.client_comment or "", actor_type="client", actor_id=principal.id,
                        ref_type="draft", ref_id=draft.id)
    await notify(db, lawyer_id,
                 kind="draft.reviewed",
                 title=f"{principal.user.full_name} {'approved' if decision == 'approve' else 'asked for changes to'} "
                       f"{draft.title}",
                 body=clip(draft.client_comment or "", 200), link=f"/lawyer/drafts/{draft.id}",
                 tenant_id=draft.tenant_id, priority="normal" if decision == "approve" else "high")
    publish_after_commit(db, [lawyer_id], "draft.updated", {"id": str(draft.id), "status": draft.status})
    return draft


async def finalize(db: AsyncSession, principal: Any, draft: Draft, *, save_to_documents: bool) -> Draft:
    if draft.status == "generating" or not draft.body.strip():
        raise bad_request("The draft isn't ready yet.")
    if draft.signature_requested and draft.status not in ("approved", "final"):
        raise bad_request("Wait for the client to sign or share this draft again for standard review.")
    draft.status = "final"
    if save_to_documents:
        await save_document(db, principal, draft)
    draft.updated_at = now_utc()
    await db.flush()
    from app.modules.memory import service as memory

    memory.index_after_commit(db, "draft", draft.id)
    return draft


async def save_document(db: AsyncSession, principal: Any, draft: Draft) -> uuid.UUID:
    """Store the current version as a Word file in the matter's documents."""
    if not (draft.case_id or draft.client_id):
        raise bad_request("Link this draft to a client or case to save it with their documents.")
    from app.modules.documents.service import upload

    data = textops.build_docx(draft.body, title=draft.title)
    safe = re.sub(r"[^\w\- ]+", "", draft.title).strip()[:80] or "Draft"
    doc = await upload(
        db, principal, data=data, filename=f"{safe} v{draft.version}.docx", case_id=draft.case_id,
        client_id=draft.client_id, visibility="internal", title=f"{draft.title} (v{draft.version})",
    )
    draft.document_id = doc.id
    await db.flush()
    return doc.id
