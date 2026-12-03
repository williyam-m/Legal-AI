"""Handovers: move a client's matter from one practice member (lawyer or support staff) to another.

Everything moves together so the person taking over starts with the full picture:
  * the conversation (all messages, voice notes, shared documents and call history, merged if they had already
    spoken with the client), open engagements, the cases they lead, upcoming appointments and hearing entries
    in the calendar, and scheduled reminders;
  * a handover brief (case briefs, open tasks, upcoming dates, recent conversation and calls, documents and the
    note from the person handing over) saved to each case file and to the client's memory, so the assistant
    and the new handler can search it.

Clients can also ask to be moved (to another lawyer or to the support team); the practice completes or
declines the request.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.core.config import settings
from app.core.database import after_commit
from app.core.errors import AppError, bad_request, forbidden, not_found
from app.core.jobs import enqueue_after_commit
from app.core.realtime import online_map, publish_after_commit
from app.core.redis import get_redis
from app.core.text import clip, display_name, first_name, initials
from app.core.timeutil import fmt_date, fmt_datetime, now_utc
from app.modules.assistant.models import AssistantAction, Outreach
from app.modules.auth.models import User
from app.modules.calendar.models import CalendarEvent
from app.modules.calls.models import Call
from app.modules.cases.models import Case, CaseTask, Hearing
from app.modules.chat.models import Conversation, ConversationParticipant, Message
from app.modules.documents.models import Document
from app.modules.engagements.models import Engagement
from app.modules.handovers.models import Handover
from app.modules.memory import service as memory
from app.modules.memory.models import CaseMemory
from app.modules.notifications.service import notify
from app.modules.tenants.models import TenantMember

PRACTICE_ROLES = ("lawyer", "staff")
BRIEF_PROMPT = (
    "You are writing a handover note inside an Indian law office. A colleague is taking over a client's matter. "
    "From the material, write a short note in plain English with these headings: Where things stand, "
    "What needs doing next, Watch out for, Client preferences. Use bullet points, at most 180 words. Use only "
    "the material; never invent dates, names, amounts or sections."
)


def role_label(user: User | None, member_role: str | None = None) -> str:
    if user is None:
        return ""
    if user.role == "staff":
        return "Support team"
    return "Lawyer (owner)" if member_role == "owner" else "Lawyer"


def _person(user: User | None, member_role: str | None = None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {"id": user.id, "name": display_name(user.full_name, user.role), "initials": initials(user.full_name),
            "role": user.role, "role_label": role_label(user, member_role)}


async def _users(db: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, User]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    return {u.id: u for u in (await db.scalars(select(User).where(User.id.in_(ids)))).all()}


async def serialize_many(db: AsyncSession, rows: list[Handover], *, for_practice: bool) -> list[dict[str, Any]]:
    people = await _users(db, {x for h in rows for x in (h.client_id, h.from_user_id, h.to_user_id, h.requested_by)})
    out = []
    for h in rows:
        item = {
            "id": h.id,
            "status": h.status,
            "client": _person(people.get(h.client_id)),
            "from": _person(people.get(h.from_user_id)),
            "to": _person(people.get(h.to_user_id)),
            "requested_by_client": h.requested_by == h.client_id,
            "reason": h.reason,
            "prefer": (h.moved or {}).get("prefer"),
            "created_at": h.created_at,
            "completed_at": h.completed_at,
        }
        if for_practice:
            item.update({"note": h.note, "summary": h.summary, "brief": h.brief,
                         "moved": {k: v for k, v in (h.moved or {}).items() if k != "prefer"}})
        out.append(item)
    return out


# ---------------------------------------------------------------- team
async def member_role(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str | None:
    return await db.scalar(
        select(TenantMember.role).where(TenantMember.tenant_id == tenant_id, TenantMember.user_id == user_id)
    )


async def team(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (await db.execute(
        select(TenantMember, User).join(User, User.id == TenantMember.user_id)
        .where(TenantMember.tenant_id == tenant_id).order_by(TenantMember.created_at)
    )).all()
    ids = [u.id for _, u in rows]
    clients = dict((await db.execute(
        select(Conversation.lawyer_id, func.count()).where(
            Conversation.tenant_id == tenant_id, Conversation.lawyer_id.in_(ids)
        ).group_by(Conversation.lawyer_id)
    )).all()) if ids else {}
    presence = await online_map(ids)
    return [
        {
            **_person(u, m.role),
            "email": u.email,
            "member_role": m.role,
            "online": presence.get(str(u.id), False),
            "clients": clients.get(u.id, 0),
            "invited": u.must_change_password,
            "joined_at": m.created_at,
        }
        for m, u in rows if u.is_active
    ]


# ---------------------------------------------------------------- what is handed over
async def current_handler(db: AsyncSession, tenant_id: uuid.UUID, client_id: uuid.UUID) -> uuid.UUID | None:
    """The member who looks after the client: the active engagement's lawyer, else their latest conversation."""
    lawyer_id = await db.scalar(
        select(Engagement.lawyer_id).where(
            Engagement.tenant_id == tenant_id, Engagement.client_id == client_id,
            Engagement.status.in_(("active", "requested")),
        ).order_by(Engagement.created_at.desc()).limit(1)
    )
    if lawyer_id is not None:
        return lawyer_id
    return await db.scalar(
        select(Conversation.lawyer_id).where(Conversation.tenant_id == tenant_id, Conversation.client_id == client_id)
        .order_by(Conversation.last_message_at.desc().nulls_last()).limit(1)
    )


async def _material(db: AsyncSession, tenant_id: uuid.UUID, client: User, from_user: User | None, note: str) -> str:
    now = now_utc()
    parts: list[str] = [
        f"Client: {client.full_name} · {client.phone or client.email} · "
        f"{', '.join(x for x in (client.district, client.state) if x)} · prefers language: {client.preferred_language}"
    ]
    engagements = (await db.scalars(
        select(Engagement).where(Engagement.tenant_id == tenant_id, Engagement.client_id == client.id,
                                 Engagement.status.in_(("active", "requested")))
    )).all()
    if engagements:
        parts.append("Matters:\n" + "\n".join(
            f"- {e.subject} ({e.status})" + (f": {clip(e.description, 200)}" if e.description else "") for e in engagements
        ))
    cases = (await db.scalars(
        select(Case).where(Case.tenant_id == tenant_id, Case.client_id == client.id, Case.status != "closed")
        .order_by(Case.updated_at.desc()).limit(8)
    )).all()
    for case in cases:
        lines = [f"Case: {case.title}" + (f" ({case.case_number})" if case.case_number else "")
                 + f" · stage: {case.stage.replace('_', ' ')} · {case.status}"]
        brief = await db.get(CaseMemory, case.id)
        if brief is not None and brief.summary:
            lines.append(f"  Brief: {clip(brief.summary, 600)}")
            for step in (brief.next_steps or [])[:4]:
                lines.append(f"  Next: {step}")
            for risk in (brief.risks or [])[:3]:
                lines.append(f"  Risk: {risk}")
        hearing = await db.scalar(
            select(Hearing).where(Hearing.case_id == case.id, Hearing.status == "scheduled", Hearing.starts_at >= now)
            .order_by(Hearing.starts_at).limit(1)
        )
        if hearing is not None:
            lines.append(f"  Next hearing: {fmt_datetime(hearing.starts_at)} - {hearing.purpose}")
        parts.append("\n".join(lines))
    tasks = (await db.scalars(
        select(CaseTask).where(CaseTask.tenant_id == tenant_id, CaseTask.client_id == client.id,
                               CaseTask.status == "open").order_by(CaseTask.due_at.asc().nulls_last()).limit(12)
    )).all()
    if tasks:
        parts.append("Open tasks:\n" + "\n".join(
            f"- [{'waiting on client' if t.assignee == 'client' else 'office'}] {t.title}"
            + (f" (due {fmt_date(t.due_at)})" if t.due_at else "") for t in tasks
        ))
    if from_user is not None:
        events = (await db.scalars(
            select(CalendarEvent).where(CalendarEvent.owner_id == from_user.id, CalendarEvent.client_id == client.id,
                                        CalendarEvent.status != "cancelled", CalendarEvent.starts_at >= now)
            .order_by(CalendarEvent.starts_at).limit(8)
        )).all()
        if events:
            parts.append("Upcoming in the calendar:\n" + "\n".join(f"- {fmt_datetime(e.starts_at)}: {e.title}" for e in events))
        conv = await db.scalar(select(Conversation).where(
            Conversation.tenant_id == tenant_id, Conversation.lawyer_id == from_user.id,
            Conversation.client_id == client.id))
        if conv is not None:
            rows = (await db.execute(
                select(Message, User.full_name, User.role).outerjoin(User, User.id == Message.sender_id)
                .where(Message.conversation_id == conv.id, Message.body != "")
                .order_by(Message.created_at.desc()).limit(14)
            )).all()
            if rows:
                lines = []
                for m, name, role in reversed(rows):
                    who = ((m.meta or {}).get("assistant_name") or "Assistant") if m.sender_type == "assistant" else (
                        display_name(name, role) if name else "System")
                    lines.append(f"- {fmt_datetime(m.created_at)} {who}: {clip(m.body, 220)}")
                parts.append("Recent conversation:\n" + "\n".join(lines))
            calls = (await db.scalars(
                select(Call).where(Call.conversation_id == conv.id, Call.summary.is_not(None))
                .order_by(Call.created_at.desc()).limit(4)
            )).all()
            if calls:
                parts.append("Recent calls:\n" + "\n".join(f"- {fmt_date(c.created_at)}: {clip(c.summary, 300)}" for c in calls))
    docs = (await db.scalars(
        select(Document).where(Document.tenant_id == tenant_id, Document.client_id == client.id)
        .order_by(Document.created_at.desc()).limit(10)
    )).all()
    if docs:
        parts.append("Documents:\n" + "\n".join(
            f"- {d.title or d.original_name}" + (f": {clip(d.summary, 140)}" if d.summary else "") for d in docs
        ))
    if note:
        parts.append(f"Note from {display_name(from_user.full_name, from_user.role) if from_user else 'the office'}: {note}")
    return clip("\n\n".join(parts), 9000)


async def preview(db: AsyncSession, principal: Any, client_id: uuid.UUID) -> dict[str, Any]:
    """What a handover of this client would move, and who could take it."""
    from app.modules.engagements.service import require_client_of_tenant

    client = await require_client_of_tenant(db, principal.tenant_id, client_id)
    handler_id = await current_handler(db, principal.tenant_id, client.id)
    counts = await _counts(db, principal.tenant_id, client.id, handler_id)
    members = [m for m in await team(db, principal.tenant_id) if m["id"] != handler_id]
    handler = await db.get(User, handler_id) if handler_id else None
    rows = (await db.scalars(
        select(Handover).where(Handover.tenant_id == principal.tenant_id, Handover.client_id == client.id)
        .order_by(Handover.created_at.desc()).limit(20)
    )).all()
    return {
        "client": _person(client),
        "handler": _person(handler, await member_role(db, principal.tenant_id, handler.id) if handler else None),
        "counts": counts,
        "members": members,
        "can_hand_over": handler_id is None or handler_id == principal.id or principal.is_owner,
        "history": await serialize_many(db, list(rows), for_practice=True),
    }


async def _counts(db: AsyncSession, tenant_id: uuid.UUID, client_id: uuid.UUID, from_id: uuid.UUID | None) -> dict[str, int]:
    now = now_utc()
    conv_id = await db.scalar(select(Conversation.id).where(
        Conversation.tenant_id == tenant_id, Conversation.lawyer_id == from_id, Conversation.client_id == client_id)
    ) if from_id else None

    async def count(stmt) -> int:
        return int(await db.scalar(stmt) or 0)

    return {
        "messages": await count(select(func.count()).select_from(Message).where(Message.conversation_id == conv_id)) if conv_id else 0,
        "calls": await count(select(func.count()).select_from(Call).where(
            Call.tenant_id == tenant_id, Call.client_id == client_id, Call.lawyer_id == from_id)) if from_id else 0,
        "cases": await count(select(func.count()).select_from(Case).where(
            Case.tenant_id == tenant_id, Case.client_id == client_id, Case.status != "closed")),
        "documents": await count(select(func.count()).select_from(Document).where(
            Document.tenant_id == tenant_id, Document.client_id == client_id)),
        "tasks": await count(select(func.count()).select_from(CaseTask).where(
            CaseTask.tenant_id == tenant_id, CaseTask.client_id == client_id, CaseTask.status == "open")),
        "events": await count(select(func.count()).select_from(CalendarEvent).where(
            CalendarEvent.owner_id == from_id, CalendarEvent.client_id == client_id,
            CalendarEvent.status != "cancelled", CalendarEvent.starts_at >= now)) if from_id else 0,
    }


# ---------------------------------------------------------------- performing a handover
def _forget_parties(db: AsyncSession, conversation_ids: list[uuid.UUID]) -> None:
    async def _drop() -> None:
        redis = get_redis()
        for cid in conversation_ids:
            await redis.delete(f"conv:{cid}:parties")

    after_commit(db, _drop)


async def _move_conversation(
    db: AsyncSession, tenant_id: uuid.UUID, client_id: uuid.UUID, from_id: uuid.UUID, to_id: uuid.UUID
) -> Conversation:
    from app.modules.chat.service import get_or_create_conversation

    old = await db.scalar(select(Conversation).where(
        Conversation.tenant_id == tenant_id, Conversation.lawyer_id == from_id, Conversation.client_id == client_id))
    target = await db.scalar(select(Conversation).where(
        Conversation.tenant_id == tenant_id, Conversation.lawyer_id == to_id, Conversation.client_id == client_id))
    if old is None:
        return target or await get_or_create_conversation(db, tenant_id, to_id, client_id)
    _forget_parties(db, [old.id] + ([target.id] if target else []))
    if target is None:
        old.lawyer_id = to_id
        await db.execute(
            update(ConversationParticipant)
            .where(ConversationParticipant.conversation_id == old.id, ConversationParticipant.user_id == from_id)
            .values(user_id=to_id, last_read_at=None)
        )
        await db.flush()
        return old
    # The new handler already spoke with the client: merge the threads into theirs.
    await db.execute(update(Message).where(Message.conversation_id == old.id).values(conversation_id=target.id))
    await db.execute(update(Call).where(Call.conversation_id == old.id).values(conversation_id=target.id))
    await db.execute(update(AssistantAction).where(AssistantAction.conversation_id == old.id)
                     .values(conversation_id=target.id))
    target.case_id = target.case_id or old.case_id
    if old.last_message_at and (target.last_message_at is None or old.last_message_at > target.last_message_at):
        target.last_message_at, target.last_message_preview = old.last_message_at, old.last_message_preview
    client_read = await db.scalar(select(ConversationParticipant.last_read_at).where(
        ConversationParticipant.conversation_id == old.id, ConversationParticipant.user_id == client_id))
    if client_read is not None:
        await db.execute(
            update(ConversationParticipant)
            .where(ConversationParticipant.conversation_id == target.id, ConversationParticipant.user_id == client_id)
            .values(last_read_at=func.greatest(func.coalesce(ConversationParticipant.last_read_at, client_read), client_read))
        )
    await db.flush()
    await db.execute(delete(Conversation).where(Conversation.id == old.id))
    await db.flush()
    return target


async def _move_calendar(db: AsyncSession, client_id: uuid.UUID, from_id: uuid.UUID, to_id: uuid.UUID) -> int:
    events = (await db.scalars(
        select(CalendarEvent).where(
            CalendarEvent.owner_id == from_id, CalendarEvent.client_id == client_id,
            CalendarEvent.status != "cancelled", CalendarEvent.starts_at >= now_utc() - timedelta(hours=2),
        )
    )).all()
    for ev in events:
        if ev.google_event_id and settings.google_enabled:
            enqueue_after_commit(db, "google_delete_event", str(from_id), ev.google_event_id)
        ev.google_event_id = None
        ev.owner_id = to_id
        if settings.google_enabled:
            enqueue_after_commit(db, "google_push_event", str(ev.id))
    await db.flush()
    return len(events)


async def hand_over(
    db: AsyncSession,
    principal: Any,
    *,
    client_id: uuid.UUID,
    to_user_id: uuid.UUID,
    note: str = "",
    from_user_id: uuid.UUID | None = None,
    request_id: uuid.UUID | None = None,
) -> Handover:
    from app.modules.cases import service as cases
    from app.modules.cases.schemas import NoteCreate
    from app.modules.chat.service import post_message
    from app.modules.engagements.service import require_client_of_tenant

    tenant_id = principal.tenant_id
    client = await require_client_of_tenant(db, tenant_id, client_id)
    to_role = await member_role(db, tenant_id, to_user_id)
    to_user = await db.get(User, to_user_id)
    if to_role is None or to_user is None or not to_user.is_active or to_user.role not in PRACTICE_ROLES:
        raise not_found("Team member")
    from_id = from_user_id or await current_handler(db, tenant_id, client.id)
    if from_id is None:
        raise bad_request("Nobody is handling this client yet.")
    if from_id == to_user_id:
        raise bad_request(f"{first_name(to_user.full_name)} is already handling this client.")
    if await member_role(db, tenant_id, from_id) is None:
        raise not_found("Team member")
    if principal.id != from_id and not principal.is_owner:
        raise forbidden("Only the person handling this client, or the practice owner, can hand it over.")
    live = await db.scalar(select(Call.id).where(
        Call.client_id == client.id, Call.lawyer_id == from_id, Call.status.in_(("ringing", "active"))).limit(1))
    if live is not None:
        raise AppError(409, "call_in_progress", "Finish the call with this client before handing them over.")
    request = None
    if request_id is not None:
        request = await db.get(Handover, request_id, with_for_update=True)
        if request is None or request.tenant_id != tenant_id or request.client_id != client.id:
            raise not_found("Request")
        if request.status != "requested":
            raise bad_request("This request has already been answered.")

    from_user = await db.get(User, from_id)
    note = (note or "").strip()
    counts = await _counts(db, tenant_id, client.id, from_id)
    material = await _material(db, tenant_id, client, from_user, note)

    # --- move everything
    await db.execute(
        update(Engagement)
        .where(Engagement.tenant_id == tenant_id, Engagement.client_id == client.id, Engagement.lawyer_id == from_id,
               Engagement.status.in_(("requested", "active")))
        .values(lawyer_id=to_user_id)
    )
    moved_cases = (await db.scalars(
        select(Case).where(Case.tenant_id == tenant_id, Case.client_id == client.id, Case.lead_lawyer_id == from_id,
                           Case.status != "closed")
    )).all()
    for case in moved_cases:
        case.lead_lawyer_id = to_user_id
    conv = await _move_conversation(db, tenant_id, client.id, from_id, to_user_id)
    await db.execute(
        update(Call)
        .where(Call.tenant_id == tenant_id, Call.client_id == client.id, Call.lawyer_id == from_id,
               Call.status.not_in(("ringing", "active")))
        .values(lawyer_id=to_user_id)
    )
    events = await _move_calendar(db, client.id, from_id, to_user_id)
    await db.execute(
        update(Outreach)
        .where(Outreach.tenant_id == tenant_id, Outreach.client_id == client.id, Outreach.lawyer_id == from_id,
               Outreach.status == "scheduled")
        .values(lawyer_id=to_user_id)
    )
    await db.flush()

    # --- the handover brief
    from_name = display_name(from_user.full_name, from_user.role)
    to_name = display_name(to_user.full_name, to_user.role)
    summary = await llm.complete([("system", BRIEF_PROMPT), ("human", material)], temperature=0.2, max_tokens=420)
    record = request or Handover(tenant_id=tenant_id, client_id=client.id, requested_by=principal.id)
    record.from_user_id, record.to_user_id, record.performed_by = from_id, to_user_id, principal.id
    record.status, record.completed_at = "completed", now_utc()
    record.note, record.brief, record.summary = note, material, clip(summary, 4000) if summary else None
    record.moved = {**({"prefer": (request.moved or {}).get("prefer")} if request else {}), **counts,
                    "cases": len(moved_cases), "events": events}
    if request is None:
        db.add(record)
    await db.flush()
    memory.index_after_commit(db, "handover", record.id)

    case_note = (f"Handover from {from_name} to {to_name}.\n\n"
                 + (f"{record.summary}\n\n" if record.summary else "")
                 + (f"Note: {note}" if note else "")).strip()
    for case in moved_cases:
        await cases.add_event(
            db, case, "handover", f"{to_name} is now handling this case",
            detail=f"Handed over by {from_name}. The case file, documents and messages are with them.",
            actor_type="lawyer", actor_id=principal.id, ref_type="handover", ref_id=record.id,
        )
        await cases.add_note(db, principal, case, NoteCreate(body=clip(case_note, 8000), visibility="internal"))

    team_word = " from the support team" if to_user.role == "staff" else ""
    await post_message(
        db, conv, sender=None, sender_type="system", kind="system",
        body=f"{from_name} handed this conversation over to {to_name}{team_word}. Your messages, documents and "
             "case details are all with them.",
        meta={"kind": "handover"},
    )
    await notify(
        db, to_user_id, kind="handover.received", title=f"{from_name} handed {client.full_name} over to you",
        body=clip(record.summary or note or "Messages, cases, documents and the calendar are now with you.", 200),
        link=f"/lawyer/clients/{client.id}", tenant_id=tenant_id, priority="high",
    )
    await notify(
        db, client.id, kind="handover.client", title=f"{to_name} is now looking after your matter",
        body="Everything you shared is with them. Message or call as usual.",
        link=f"/client/messages?c={conv.id}", tenant_id=tenant_id,
    )
    if principal.id != from_id:
        await notify(db, from_id, kind="handover.moved", title=f"{client.full_name} was handed over to {to_name}",
                     link=f"/lawyer/clients/{client.id}", tenant_id=tenant_id)
    publish_after_commit(db, [from_id, to_user_id, client.id], "handover.updated",
                         {"id": str(record.id), "client_id": str(client.id), "status": "completed",
                          "conversation_id": str(conv.id)})
    return record


# ---------------------------------------------------------------- client requests
async def request_switch(db: AsyncSession, client: User, lawyer_id: uuid.UUID, reason: str, prefer: str) -> Handover:
    engagement = await db.scalar(
        select(Engagement).where(Engagement.client_id == client.id, Engagement.lawyer_id == lawyer_id,
                                 Engagement.status == "active").order_by(Engagement.created_at.desc()).limit(1)
    )
    if engagement is None:
        raise bad_request("You can ask to switch once your request has been accepted.")
    open_request = await db.scalar(select(Handover.id).where(
        Handover.tenant_id == engagement.tenant_id, Handover.client_id == client.id, Handover.status == "requested"))
    if open_request is not None:
        raise AppError(409, "already_requested", "You already asked to switch. The office will get back to you soon.")
    record = Handover(
        tenant_id=engagement.tenant_id, client_id=client.id, from_user_id=lawyer_id, requested_by=client.id,
        status="requested", reason=clip(reason.strip(), 2000), moved={"prefer": prefer},
    )
    db.add(record)
    await db.flush()
    wanted = {"support": "the support team", "lawyer": "another lawyer"}.get(prefer, "someone else in the office")
    from app.modules.chat.service import get_or_create_conversation, post_message

    conv = await get_or_create_conversation(db, engagement.tenant_id, lawyer_id, client.id)
    await post_message(db, conv, sender=None, sender_type="system", kind="system",
                       body=f"{client.full_name} asked to be moved to {wanted}.", meta={"kind": "handover"})
    owners = (await db.scalars(select(TenantMember.user_id).where(
        TenantMember.tenant_id == engagement.tenant_id, TenantMember.role == "owner"))).all()
    for uid in {lawyer_id, *owners}:
        await notify(db, uid, kind="handover.requested", title=f"{client.full_name} asked to switch to {wanted}",
                     body=clip(reason, 200) or None, link=f"/lawyer/clients/{client.id}",
                     tenant_id=engagement.tenant_id, priority="high")
    publish_after_commit(db, list({lawyer_id, *owners, client.id}), "handover.updated",
                         {"id": str(record.id), "client_id": str(client.id), "status": "requested"})
    return record


async def cancel(db: AsyncSession, principal: Any, handover_id: uuid.UUID, reason: str | None) -> Handover:
    record = await db.get(Handover, handover_id, with_for_update=True)
    if record is None or record.status != "requested":
        raise not_found("Request")
    if principal.is_client:
        if record.client_id != principal.id:
            raise not_found("Request")
    elif record.tenant_id != principal.tenant_id:
        raise not_found("Request")
    record.status, record.completed_at = "cancelled", now_utc()
    record.note = clip((reason or "").strip(), 2000)
    if not principal.is_client:
        await notify(db, record.client_id, kind="handover.declined", title="Your switch request was answered",
                     body=record.note or "Your lawyer will continue to look after your matter.",
                     link="/client/lawyers", tenant_id=record.tenant_id)
    publish_after_commit(db, [record.client_id, *(x for x in (record.from_user_id,) if x)], "handover.updated",
                         {"id": str(record.id), "client_id": str(record.client_id), "status": "cancelled"})
    return record


async def list_for(db: AsyncSession, principal: Any, status: str | None, client_id: uuid.UUID | None) -> list[dict[str, Any]]:
    stmt = select(Handover).order_by(Handover.created_at.desc()).limit(100)
    if principal.is_client:
        stmt = stmt.where(Handover.client_id == principal.id)
    else:
        stmt = stmt.where(Handover.tenant_id == principal.tenant_id)
        if not principal.is_owner:
            stmt = stmt.where(or_(Handover.from_user_id == principal.id, Handover.to_user_id == principal.id,
                                  Handover.status == "requested"))
    if status:
        stmt = stmt.where(Handover.status == status)
    if client_id:
        stmt = stmt.where(Handover.client_id == client_id)
    rows = list((await db.scalars(stmt)).all())
    return await serialize_many(db, rows, for_practice=not principal.is_client)


# ---------------------------------------------------------------- adding colleagues
async def add_member(db: AsyncSession, principal: Any, data: Any) -> dict[str, Any]:
    """The practice owner adds a lawyer or a support-staff colleague. New accounts get an invitation link."""
    import secrets

    from app.core.database import unique_slug
    from app.core.security import hash_password
    from app.core.text import slugify
    from app.modules.assistant.config import default_config
    from app.modules.assistant.models import AssistantSettings
    from app.modules.auth.service import invite_token
    from app.modules.lawyers.models import LawyerProfile
    from app.modules.tenants.models import Tenant

    if not principal.is_owner:
        raise forbidden("Only the practice owner can add colleagues.")
    email = data.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is not None:
        if user.role not in PRACTICE_ROLES:
            raise bad_request("This email belongs to a client account.")
        other = await db.scalar(select(TenantMember.tenant_id).where(TenantMember.user_id == user.id).limit(1))
        if other is not None:
            raise bad_request("This person already belongs to a practice.")
    tenant = await db.get(Tenant, principal.tenant_id)
    owner = principal.user
    invite_link = None
    if user is None:
        user = User(
            email=email, phone=data.phone, full_name=data.full_name, role=data.role,
            password_hash=hash_password(secrets.token_urlsafe(24)),
            preferred_language=owner.preferred_language or "en", state=owner.state, district=owner.district,
            must_change_password=True,
        )
        db.add(user)
        await db.flush()
        invite_link = f"{settings.public_base_url.rstrip('/')}/invite/{invite_token(user)}"
    db.add(TenantMember(tenant_id=tenant.id, user_id=user.id, role="associate" if data.role == "lawyer" else "staff"))
    if await db.get(LawyerProfile, user.id) is None:
        owner_profile = await db.get(LawyerProfile, owner.id)
        db.add(LawyerProfile(
            user_id=user.id, tenant_id=tenant.id,
            slug=await unique_slug(db, LawyerProfile.slug, slugify(f"{'adv-' if data.role == 'lawyer' else 'team-'}{user.full_name}", 90)),
            headline="Advocate" if data.role == "lawyer" else f"Support team · {tenant.name}"[:160],
            bio="", practice_areas=list(owner_profile.practice_areas if owner_profile else []), courts=[],
            languages=list(owner_profile.languages if owner_profile else ["en"]),
            state=(owner_profile.state if owner_profile else None) or user.state or "Tamil Nadu",
            district=(owner_profile.district if owner_profile else None) or user.district or "Chennai",
            office_address=owner_profile.office_address if owner_profile else None,
            accepting_clients=data.role == "lawyer", availability="available",
        ))
    if await db.get(AssistantSettings, user.id) is None:
        db.add(AssistantSettings(lawyer_id=user.id, tenant_id=tenant.id, config=default_config(user.full_name)))
    await db.flush()
    if invite_link is None:
        await notify(db, user.id, kind="team.added", title=f"You were added to {tenant.name}",
                     link="/lawyer", tenant_id=tenant.id)
    return {"user_id": user.id, "invite_link": invite_link}
