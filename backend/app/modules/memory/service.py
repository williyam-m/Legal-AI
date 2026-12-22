"""Case memory.

Two layers keep every matter's context available to people and to the assistant:
  * MemoryItem  - chunked, embedded snippets (messages, documents, notes, hearings, calls, timeline)
                  retrieved with hybrid search (vector similarity + keyword match, fused by rank).
  * CaseMemory  - a rolling brief of the case, regenerated in the background as the case evolves.
"""
from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import embeddings, llm
from app.ai.chunking import chunk_text
from app.core import crypto
from app.core.jobs import enqueue_after_commit
from app.core.realtime import publish_after_commit
from app.core.text import clip, display_name
from app.core.timeutil import fmt_date, fmt_datetime, now_utc
from app.modules.auth.models import User
from app.modules.calls.models import Call
from app.modules.cases.models import Case, CaseEvent, CaseNote, CaseTask, Hearing
from app.modules.chat.models import Conversation, Message
from app.modules.documents.models import Document
from app.modules.india.catalog import (
    CASE_TYPE_BY_KEY,
    court_type_label,
    practice_area_label,
    stage_label,
    track_stages,
)
from app.modules.memory.models import CaseMemory, MemoryItem

log = logging.getLogger(__name__)

_MAX_CHUNKS = 200
_RRF_K = 60


# ---------------------------------------------------------------- scheduling
def index_after_commit(db: AsyncSession, source_type: str, source_id: uuid.UUID) -> None:
    enqueue_after_commit(db, "index_memory", source_type, str(source_id))


def schedule_brief(db: AsyncSession, case_id: uuid.UUID) -> None:
    """Debounced: at most one brief refresh per case per 30-second window."""
    bucket = int(time.time() // 30)
    enqueue_after_commit(
        db, "refresh_case_brief", str(case_id), defer_seconds=20, job_id=f"brief:{case_id}:{bucket}"
    )


async def delete_source(db: AsyncSession, source_type: str, source_id: uuid.UUID) -> None:
    await db.execute(
        delete(MemoryItem).where(MemoryItem.source_type == source_type, MemoryItem.source_id == source_id)
    )


# ---------------------------------------------------------------- indexing
def _case_type_label(key: str | None) -> str:
    return CASE_TYPE_BY_KEY.get(key or "", {}).get("label") or (key or "").replace("_", " ").capitalize()


def case_overview_text(case: Case) -> str:
    stages = [s["key"] for s in track_stages(case.track)]
    idx = stages.index(case.stage) + 1 if case.stage in stages else 1
    lines = [
        f"Case: {case.title}",
        f"Type: {_case_type_label(case.case_type)} ({practice_area_label(case.practice_area)})",
        f"Stage: {stage_label(case.track, case.stage)} (stage {idx} of {len(stages)}); status: {case.status}",
    ]
    court = case.court_name or (court_type_label(case.court_type) if case.court_type else "")
    if court:
        lines.append(f"Court: {court}" + (f", {case.court_district}" if case.court_district else ""))
    if case.case_number:
        lines.append(f"Case number: {case.case_number}")
    if case.cnr_number:
        lines.append(f"CNR: {case.cnr_number}")
    if case.client_role:
        lines.append(f"Client is the {case.client_role}")
    if case.opposing_party:
        lines.append(f"Other side: {case.opposing_party}")
    if case.acts_sections:
        lines.append("Laws / sections: " + ", ".join(case.acts_sections))
    if case.filing_date:
        lines.append(f"Filed on {fmt_date(case.filing_date)}")
    if case.description:
        lines.append(f"Background: {case.description}")
    if case.outcome:
        lines.append(f"Outcome: {case.outcome}")
    return "\n".join(lines)


async def _load_source(db: AsyncSession, source_type: str, source_id: uuid.UUID) -> dict[str, Any] | None:
    if source_type == "case":
        case = await db.get(Case, source_id)
        if case is None:
            return None
        return {
            "tenant_id": case.tenant_id, "case_id": case.id, "client_id": case.client_id,
            "title": f"Case overview: {case.title}", "text": case_overview_text(case), "visibility": "client",
        }

    if source_type == "document":
        doc = await db.get(Document, source_id)
        if doc is None or doc.status != "ready":
            return None
        title = doc.title or doc.original_name
        parts = [f"Document: {title}"]
        if doc.doc_type:
            parts.append(f"Type: {doc.doc_type.replace('_', ' ')}")
        if doc.summary:
            parts.append(f"Summary: {doc.summary}")
        if doc.text_content:
            parts.append(doc.text_content)
        return {
            "tenant_id": doc.tenant_id, "case_id": doc.case_id, "client_id": doc.client_id,
            "title": title, "text": "\n".join(parts), "visibility": doc.visibility,
        }

    if source_type == "message":
        row = (
            await db.execute(
                select(Message, Conversation, User.full_name, User.role)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .outerjoin(User, User.id == Message.sender_id)
                .where(Message.id == source_id)
            )
        ).first()
        if row is None:
            return None
        m, conv, name, role = row
        if not (m.body or "").strip():
            return None
        if m.sender_type == "assistant":
            who = (m.meta or {}).get("assistant_name") or "Assistant"
        else:
            who = display_name(name, role) if name else m.sender_type.capitalize()
        return {
            "tenant_id": conv.tenant_id, "case_id": conv.case_id, "client_id": conv.client_id,
            "title": f"Chat on {fmt_date(m.created_at)}",
            "text": f"{who} ({fmt_datetime(m.created_at)}): {m.body}", "visibility": "client",
        }

    if source_type == "note":
        row = (
            await db.execute(
                select(CaseNote, Case.client_id).join(Case, Case.id == CaseNote.case_id).where(CaseNote.id == source_id)
            )
        ).first()
        if row is None:
            return None
        note, client_id = row
        label = "Update shared with client" if note.visibility == "client" else "Lawyer's private note"
        return {
            "tenant_id": note.tenant_id, "case_id": note.case_id, "client_id": client_id,
            "title": f"{label}, {fmt_date(note.created_at)}", "text": note.body, "visibility": note.visibility,
        }

    if source_type == "event":
        row = (
            await db.execute(
                select(CaseEvent, Case.client_id).join(Case, Case.id == CaseEvent.case_id).where(CaseEvent.id == source_id)
            )
        ).first()
        if row is None:
            return None
        event, client_id = row
        text = f"{fmt_date(event.created_at)}: {event.title}" + (f". {event.detail}" if event.detail else "")
        return {
            "tenant_id": event.tenant_id, "case_id": event.case_id, "client_id": client_id,
            "title": event.title, "text": text, "visibility": event.visibility,
        }

    if source_type == "hearing":
        row = (
            await db.execute(select(Hearing, Case).join(Case, Case.id == Hearing.case_id).where(Hearing.id == source_id))
        ).first()
        if row is None:
            return None
        hearing, case = row
        bits = [f"Hearing on {fmt_datetime(hearing.starts_at)} ({hearing.status})", f"Purpose: {hearing.purpose}"]
        if hearing.court_name:
            bits.append(f"Court: {hearing.court_name}" + (f", Hall {hearing.court_hall}" if hearing.court_hall else ""))
        if hearing.judge:
            bits.append(f"Before: {hearing.judge}")
        if hearing.outcome_notes:
            bits.append(f"What happened: {hearing.outcome_notes}")
        return {
            "tenant_id": case.tenant_id, "case_id": case.id, "client_id": case.client_id,
            "title": f"Hearing on {fmt_date(hearing.starts_at)}", "text": "\n".join(bits), "visibility": "client",
        }

    if source_type == "draft":
        from app.modules.studio.models import Draft

        draft = await db.get(Draft, source_id)
        if draft is None or not draft.body.strip():
            return None
        return {
            "tenant_id": draft.tenant_id, "case_id": draft.case_id, "client_id": draft.client_id,
            "title": f"Draft: {draft.title} (v{draft.version})", "text": draft.body,
            "visibility": "client" if draft.shared_at else "internal",
        }

    if source_type == "call":
        row = (
            await db.execute(
                select(Call, Conversation.case_id)
                .outerjoin(Conversation, Conversation.id == Call.conversation_id)
                .where(Call.id == source_id)
            )
        ).first()
        if row is None:
            return None
        call, case_id = row
        lines = []
        if call.summary:
            lines.append(f"Summary: {call.summary}")
        for turn in call.transcript or []:
            role = turn.get("name") or ("Client" if turn.get("role") == "client" else (
                "Assistant" if turn.get("role") == "assistant" else "Lawyer"
            ))
            lines.append(f"{role}: {turn.get('text', '')}")
        if not lines:
            return None
        who = "the assistant" if call.handled_by == "assistant" else "the office"
        kind = "Video call" if call.media == "video" else "Call"
        return {
            "tenant_id": call.tenant_id, "case_id": case_id, "client_id": call.client_id,
            "title": f"{kind} with {who} on {fmt_date(call.created_at)}", "text": "\n".join(lines),
            "visibility": "client",
        }

    if source_type == "handover":
        from app.modules.handovers.models import Handover

        handover = await db.get(Handover, source_id)
        if handover is None or handover.status != "completed":
            return None
        people = {u.id: u for u in (await db.scalars(
            select(User).where(User.id.in_([x for x in (handover.from_user_id, handover.to_user_id) if x]))
        )).all()}
        src, dst = people.get(handover.from_user_id), people.get(handover.to_user_id)
        head = (f"Handover on {fmt_date(handover.completed_at or handover.created_at)} from "
                f"{display_name(src.full_name, src.role) if src else 'the office'} to "
                f"{display_name(dst.full_name, dst.role) if dst else 'the office'}")
        body = [head]
        if handover.summary:
            body.append(handover.summary)
        if handover.note:
            body.append(f"Note: {handover.note}")
        body.append(handover.brief)
        return {
            "tenant_id": handover.tenant_id, "case_id": None, "client_id": handover.client_id,
            "title": head, "text": "\n\n".join(b for b in body if b), "visibility": "internal",
        }
    return None


async def index_source(db: AsyncSession, source_type: str, source_id: uuid.UUID) -> int:
    """(Re)build the memory items of one source. Returns the number of chunks stored."""
    source = await _load_source(db, source_type, source_id)
    await delete_source(db, source_type, source_id)
    if source is None or not source["text"].strip():
        return 0
    chunks = chunk_text(source["text"])[:_MAX_CHUNKS]
    title = clip(source["title"], 240)
    vectors = await embeddings.embed([f"{title}\n{c}" for c in chunks])
    for i, chunk in enumerate(chunks):
        db.add(
            MemoryItem(
                tenant_id=source["tenant_id"], case_id=source["case_id"], client_id=source["client_id"],
                source_type=source_type, source_id=source_id, chunk_index=i, title=title, content=chunk,
                visibility=source["visibility"], embedding=vectors[i] if vectors else None,
                tsv=func.to_tsvector("simple", crypto.blind_terms(f"{title} {chunk}")),
            )
        )
    await db.flush()
    return len(chunks)


async def backfill_embeddings(db: AsyncSession, batch: int = 64) -> int:
    """Embed items that were stored while the embedding service was unavailable."""
    if not embeddings.available():
        return 0
    items = (
        await db.scalars(select(MemoryItem).where(MemoryItem.embedding.is_(None)).limit(batch))
    ).all()
    if not items:
        return 0
    vectors = await embeddings.embed([f"{it.title}\n{it.content}" for it in items])
    if not vectors:
        return 0
    for it, vec in zip(items, vectors):
        it.embedding = vec
    return len(items)


# ---------------------------------------------------------------- retrieval
async def search(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    query: str,
    case_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    client_visible: bool = False,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Hybrid retrieval scoped to one practice and (optionally) one case or client."""
    filters: list[Any] = [MemoryItem.tenant_id == tenant_id]
    if case_id is not None and client_id is not None:
        # The case itself, plus client-level material (e.g. chats) not tied to any case.
        filters.append(or_(MemoryItem.case_id == case_id, and_(MemoryItem.case_id.is_(None), MemoryItem.client_id == client_id)))
    elif case_id is not None:
        filters.append(MemoryItem.case_id == case_id)
    elif client_id is not None:
        filters.append(MemoryItem.client_id == client_id)
    if client_visible:
        filters.append(MemoryItem.visibility == "client")

    scores: dict[uuid.UUID, float] = {}
    found: dict[uuid.UUID, MemoryItem] = {}

    def _fuse(rows: list[MemoryItem]) -> None:
        for rank, item in enumerate(rows):
            scores[item.id] = scores.get(item.id, 0.0) + 1.0 / (_RRF_K + rank)
            found[item.id] = item

    vector = await embeddings.embed_one(query) if (query or "").strip() else None
    if vector is not None:
        _fuse(list((await db.scalars(
            select(MemoryItem)
            .where(*filters, MemoryItem.embedding.is_not(None))
            .order_by(MemoryItem.embedding.cosine_distance(vector))
            .limit(limit * 3)
        )).all()))
    keywords = crypto.blind_query(query)
    if keywords:
        tsq = func.to_tsquery("simple", keywords)
        _fuse(list((await db.scalars(
            select(MemoryItem)
            .where(*filters, MemoryItem.tsv.bool_op("@@")(tsq))
            .order_by(func.ts_rank(MemoryItem.tsv, tsq).desc())
            .limit(limit * 3)
        )).all()))
    if not found:
        _fuse(list((await db.scalars(
            select(MemoryItem).where(*filters).order_by(MemoryItem.created_at.desc()).limit(limit)
        )).all()))
    ranked = sorted(found.values(), key=lambda it: scores[it.id], reverse=True)[:limit]
    return [
        {
            "id": it.id, "source_type": it.source_type, "source_id": it.source_id, "case_id": it.case_id,
            "title": it.title, "content": it.content, "visibility": it.visibility,
            "created_at": it.created_at, "score": round(scores[it.id], 5),
        }
        for it in ranked
    ]


def render_snippets(items: list[dict[str, Any]], limit_chars: int = 2400) -> str:
    out, used = [], 0
    for it in items:
        piece = f"- [{it['title']}] {clip(it['content'], 600)}"
        if used + len(piece) > limit_chars:
            break
        out.append(piece)
        used += len(piece)
    return "\n".join(out)


# ---------------------------------------------------------------- case brief
LAWYER_BRIEF_PROMPT = (
    "You keep the case file for an Indian advocate. Read the case material and reply with JSON only, "
    'using exactly these keys: "summary" (3-5 sentences on where the matter stands), '
    '"key_facts" (up to 6 short facts), "next_steps" (up to 5 short, concrete next actions for the advocate), '
    '"risks" (up to 4 short risks or gaps such as deadlines, missing documents or limitation). '
    "Use only the material. Never invent dates, names, amounts or sections."
)
CLIENT_BRIEF_PROMPT = (
    "You explain a court case to the client of an Indian advocate in simple, reassuring language. "
    'Reply with JSON only: {"client_summary": "2-4 short sentences: what the case is about, where it stands '
    'now and what happens next"}. Use only the material. Avoid legal jargon, do not give legal advice and '
    "never predict the outcome."
)


async def _brief_material(db: AsyncSession, case: Case) -> tuple[str, str, dict[str, Any]]:
    """Returns (material for the lawyer's brief, client-visible material, structured facts)."""
    now = now_utc()
    header = case_overview_text(case)
    upcoming = (await db.scalars(select(Hearing).where(
        Hearing.case_id == case.id, Hearing.status == "scheduled", Hearing.starts_at >= now,
    ).order_by(Hearing.starts_at, Hearing.id).limit(2))).all()
    past = (await db.scalars(select(Hearing).where(
        Hearing.case_id == case.id, Hearing.starts_at < now,
    ).order_by(Hearing.starts_at.desc(), Hearing.id).limit(3))).all()
    tasks = (await db.scalars(
        select(CaseTask).where(CaseTask.case_id == case.id, CaseTask.status == "open", ~CaseTask.awaiting_review)
        .order_by(CaseTask.due_at.asc().nulls_last()).limit(10)
    )).all()
    events = (await db.scalars(
        select(CaseEvent).where(CaseEvent.case_id == case.id).order_by(CaseEvent.created_at.desc()).limit(15)
    )).all()
    notes = (await db.scalars(
        select(CaseNote).where(CaseNote.case_id == case.id).order_by(CaseNote.created_at.desc()).limit(6)
    )).all()
    docs = (await db.scalars(
        select(Document).where(Document.case_id == case.id, Document.status == "ready")
        .order_by(Document.created_at.desc()).limit(8)
    )).all()

    def hearing_line(h: Hearing) -> str:
        line = f"{fmt_datetime(h.starts_at)} - {h.purpose} ({h.status})"
        return line + (f": {clip(h.outcome_notes, 200)}" if h.outcome_notes else "")

    full: list[str] = [header]
    client: list[str] = [header]
    if upcoming:
        block = "Upcoming hearings:\n" + "\n".join(f"- {hearing_line(h)}" for h in upcoming[:2])
        full.append(block)
        client.append(block)
    if past:
        block = "Recent hearings:\n" + "\n".join(f"- {hearing_line(h)}" for h in past)
        full.append(block)
        client.append(block)
    if tasks:
        full.append("Open tasks:\n" + "\n".join(
            f"- [{t.assignee}] {t.title}" + (f" (due {fmt_date(t.due_at)})" if t.due_at else "") for t in tasks
        ))
        client_tasks = [t for t in tasks if t.assignee == "client"]
        if client_tasks:
            client.append("Waiting on the client:\n" + "\n".join(
                f"- {t.title}" + (f" (due {fmt_date(t.due_at)})" if t.due_at else "") for t in client_tasks
            ))
    if events:
        full.append("Recent timeline:\n" + "\n".join(
            f"- {fmt_date(e.created_at)}: {e.title}" + (f" - {clip(e.detail, 160)}" if e.detail else "") for e in events
        ))
        shared = [e for e in events if e.visibility == "client"]
        if shared:
            client.append("Recent timeline:\n" + "\n".join(
                f"- {fmt_date(e.created_at)}: {e.title}" for e in shared[:10]
            ))
    if notes:
        full.append("Notes:\n" + "\n".join(f"- {fmt_date(n.created_at)}: {clip(n.body, 300)}" for n in notes))
        shared_notes = [n for n in notes if n.visibility == "client"]
        if shared_notes:
            client.append("Updates from the lawyer:\n" + "\n".join(f"- {clip(n.body, 300)}" for n in shared_notes))
    if docs:
        full.append("Documents:\n" + "\n".join(
            f"- {d.title or d.original_name}: {clip(d.summary or '', 200)}" for d in docs
        ))
        shared_docs = [d for d in docs if d.visibility == "client"]
        if shared_docs:
            client.append("Documents on file:\n" + "\n".join(f"- {d.title or d.original_name}" for d in shared_docs))

    facts = {
        "next_hearing": upcoming[0] if upcoming else None,
        "tasks": list(tasks),
        "client_tasks": [t for t in tasks if t.assignee == "client"],
    }
    return clip("\n\n".join(full), 7000), clip("\n\n".join(client), 4000), facts


def _str_list(value: Any, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("text") or item.get("fact") or item.get("step") or " ".join(str(v) for v in item.values())
        text = clip(str(item).strip(), 240)
        if text:
            out.append(text)
    return out[:limit]


def client_key_facts(case: Case) -> list[str]:
    facts = [f"{_case_type_label(case.case_type)}"]
    court = case.court_name or (court_type_label(case.court_type) if case.court_type else "")
    if court:
        facts.append(f"Court: {court}")
    if case.case_number:
        facts.append(f"Case number: {case.case_number}")
    if case.cnr_number:
        facts.append(f"CNR: {case.cnr_number}")
    if case.opposing_party:
        facts.append(f"Other side: {case.opposing_party}")
    if case.filing_date:
        facts.append(f"Filed on {fmt_date(case.filing_date)}")
    return facts


def client_next_steps(next_hearing: Hearing | None, client_tasks: list[CaseTask]) -> list[str]:
    steps = []
    if next_hearing is not None:
        where = f" at {next_hearing.court_name}" if next_hearing.court_name else ""
        attend = " - please attend" if next_hearing.client_must_attend else ""
        steps.append(f"Hearing on {fmt_datetime(next_hearing.starts_at)}{where}{attend}")
    for t in client_tasks[:4]:
        steps.append(t.title + (f" (by {fmt_date(t.due_at)})" if t.due_at else ""))
    return steps


def _fallback_brief(case: Case, facts: dict[str, Any]) -> dict[str, Any]:
    stages = [s["key"] for s in track_stages(case.track)]
    idx = stages.index(case.stage) + 1 if case.stage in stages else 1
    label = stage_label(case.track, case.stage)
    court = case.court_name or (court_type_label(case.court_type) if case.court_type else "the court")
    nh: Hearing | None = facts["next_hearing"]
    when = f" The next hearing is on {fmt_datetime(nh.starts_at)} ({nh.purpose})." if nh else ""
    tasks: list[CaseTask] = facts["tasks"]
    summary = (
        f"{case.title} is a {_case_type_label(case.case_type).lower()} matter before {court}. "
        f"It is at the '{label}' stage ({idx} of {len(stages)}).{when}"
        + (f" {len(tasks)} task(s) are open." if tasks else "")
    )
    client_summary = (
        f"Your case '{case.title}' is now at the '{label}' stage (step {idx} of {len(stages)})."
        + (f" Your next hearing is on {fmt_datetime(nh.starts_at)}." if nh else "")
        + " Your lawyer will keep you updated here."
    )
    next_steps = [t.title + (f" (due {fmt_date(t.due_at)})" if t.due_at else "") for t in tasks[:5]]
    if nh and not next_steps:
        next_steps.append(f"Prepare for the hearing on {fmt_date(nh.starts_at)}")
    risks = []
    overdue = [t for t in tasks if t.due_at and t.due_at < now_utc()]
    if overdue:
        risks.append(f"{len(overdue)} overdue task(s): " + ", ".join(t.title for t in overdue[:3]))
    if nh and any(t.kind == "document" for t in facts["client_tasks"]) and nh.starts_at - now_utc() < timedelta(days=3):
        risks.append("Client documents are still pending and the next hearing is within 3 days")
    return {
        "summary": summary, "client_summary": client_summary, "key_facts": client_key_facts(case),
        "next_steps": next_steps, "risks": risks,
    }


async def refresh_brief(db: AsyncSession, case_id: uuid.UUID, *, force: bool = False) -> CaseMemory | None:
    case = await db.get(Case, case_id)
    if case is None:
        return None
    full, client_material, facts = await _brief_material(db, case)
    source_hash = hashlib.sha256(f"{full}\n--\n{client_material}".encode()).hexdigest()
    brief = await db.get(CaseMemory, case.id)
    if brief is not None and brief.source_hash == source_hash and not force:
        return brief

    fallback = _fallback_brief(case, facts)
    lawyer_json = await llm.complete_json([("system", LAWYER_BRIEF_PROMPT), ("human", full)], max_tokens=700)
    client_json = await llm.complete_json([("system", CLIENT_BRIEF_PROMPT), ("human", client_material)], max_tokens=300)

    summary = clip(str((lawyer_json or {}).get("summary") or "").strip(), 2000) or fallback["summary"]
    client_summary = clip(str((client_json or {}).get("client_summary") or "").strip(), 1200) or fallback["client_summary"]
    key_facts = _str_list((lawyer_json or {}).get("key_facts"), 6) or fallback["key_facts"]
    next_steps = _str_list((lawyer_json or {}).get("next_steps"), 5) or fallback["next_steps"]
    risks = _str_list((lawyer_json or {}).get("risks"), 4) if lawyer_json else fallback["risks"]

    values = {
        "summary": summary, "client_summary": client_summary, "key_facts": key_facts,
        "next_steps": next_steps, "risks": risks, "source_hash": source_hash,
        "generated_by": "assistant" if (lawyer_json or client_json) else "fallback",
    }
    # The LLM calls take seconds; a concurrent refresh may have created the row meanwhile.
    if brief is None:
        brief = await db.get(CaseMemory, case.id, populate_existing=True)
    if brief is None:
        try:
            async with db.begin_nested():
                brief = CaseMemory(case_id=case.id, tenant_id=case.tenant_id, **values)
                db.add(brief)
        except IntegrityError:
            brief = await db.get(CaseMemory, case.id, populate_existing=True)
            if brief is None:
                raise
    for key, value in values.items():
        setattr(brief, key, value)
    await db.flush()
    publish_after_commit(db, [case.lead_lawyer_id, case.client_id], "case.updated", {"case_id": str(case.id), "kind": "brief"})
    return brief


async def brief_payload(db: AsyncSession, case: Case, *, for_lawyer: bool) -> dict[str, Any] | None:
    brief = await db.get(CaseMemory, case.id)
    if brief is None:
        return None
    if for_lawyer:
        return {
            "summary": brief.summary, "client_summary": brief.client_summary, "key_facts": brief.key_facts,
            "next_steps": brief.next_steps, "risks": brief.risks, "updated_at": brief.updated_at,
        }
    # Apply visibility before limiting. Internal tasks must never crowd out a client's next steps.
    next_hearing = await db.scalar(
        select(Hearing).where(Hearing.case_id == case.id, Hearing.status == "scheduled",
                              Hearing.starts_at >= now_utc())
        .order_by(Hearing.starts_at, Hearing.id).limit(1)
    )
    client_tasks = (await db.scalars(
        select(CaseTask).where(CaseTask.case_id == case.id, CaseTask.client_id == case.client_id,
                               CaseTask.status == "open", CaseTask.assignee == "client", ~CaseTask.awaiting_review)
        .order_by(CaseTask.due_at.asc().nulls_last(), CaseTask.id).limit(4)
    )).all()
    return {
        "summary": brief.client_summary, "client_summary": brief.client_summary,
        "key_facts": client_key_facts(case),
        "next_steps": client_next_steps(next_hearing, list(client_tasks)),
        "risks": [], "updated_at": brief.updated_at,
    }
