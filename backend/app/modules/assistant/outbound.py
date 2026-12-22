"""Outbound dispatch: delivers planned outreach as an assistant message or an assistant phone call.

Calls fall back to a message when the client can't be reached after the configured attempts.
Quiet hours are respected for automatic reminders.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import bad_request, not_found
from app.core.jobs import enqueue_after_commit
from app.core.realtime import is_online, publish_after_commit
from app.core.text import clip, display_name
from app.core.timeutil import IST, now_utc, to_ist
from app.modules.assistant.config import AssistantConfig, parse_hhmm
from app.modules.assistant.models import Outreach
from app.modules.assistant.planner import KIND_LABELS, compose_message, config_for, schedule
from app.modules.assistant.service import log_action
from app.modules.auth.models import User
from app.modules.calls.models import Call
from app.modules.cases.models import Case
from app.modules.chat.service import get_or_create_conversation, post_message
from app.modules.notifications.service import notify

log = logging.getLogger(__name__)

ACTIONS = {
    "hearing_reminder": "sent_hearing_reminder",
    "appointment_reminder": "sent_appointment_reminder",
    "deadline_reminder": "sent_deadline_reminder",
    "document_request": "sent_document_request",
    "case_update": "sent_case_update",
    "custom": "sent_custom",
}
CLIENT_LINKS = {"document_request": "/client/cases", "deadline_reminder": "/client/cases"}


def _quiet_until(cfg: AssistantConfig, at: datetime) -> datetime | None:
    """If `at` is inside quiet hours, the moment quiet hours end."""
    if not cfg.outbound.in_quiet_hours(at):
        return None
    local = to_ist(at)
    end = datetime.combine(local.date(), parse_hhmm(cfg.outbound.quiet_end), IST)
    if end <= local:
        end += timedelta(days=1)
    return end


async def _send_message(db: AsyncSession, o: Outreach, text: str, cfg: AssistantConfig, *, fallback: bool = False) -> None:
    conv = await get_or_create_conversation(db, o.tenant_id, o.lawyer_id, o.client_id)
    body = text
    if fallback:
        body = f"I tried calling you but couldn't get through.\n\n{text}"
    await post_message(
        db, conv, sender=None, sender_type="assistant", body=body,
        meta={"assistant_name": cfg.persona.name, "outreach_id": str(o.id), "kind": o.kind},
    )
    await notify(
        db, o.client_id, kind=f"outreach.{o.kind}", title=KIND_LABELS.get(o.kind, "Message"),
        body=clip(text, 200), link=CLIENT_LINKS.get(o.kind, "/client/messages"), tenant_id=o.tenant_id,
        priority="high" if o.kind == "hearing_reminder" else "normal",
    )
    o.status, o.completed_at = "completed", now_utc()
    o.result = {**(o.result or {}), "delivered_by": "message", "fallback": fallback}
    client = await db.get(User, o.client_id)
    await log_action(
        db, tenant_id=o.tenant_id, lawyer_id=o.lawyer_id, channel="outbound", action=ACTIONS.get(o.kind, "sent_custom"),
        summary=f"{KIND_LABELS.get(o.kind, 'Message')} sent to {client.full_name}: {clip(text, 200)}",
        client_id=o.client_id, case_id=o.case_id, conversation_id=conv.id, detail={"kind": o.kind},
    )


async def _retry_or_fallback(db: AsyncSession, o: Outreach, cfg: AssistantConfig, text: str, why: str) -> None:
    if o.attempts < cfg.outbound.max_attempts:
        o.status = "scheduled"
        o.scheduled_for = now_utc() + timedelta(minutes=cfg.outbound.retry_minutes)
        o.result = {**(o.result or {}), "last_failure": why}
        await db.flush()
        return
    await _send_message(db, o, text, cfg, fallback=True)
    o.result = {**(o.result or {}), "last_failure": why}


async def run(db: AsyncSession, outreach_id: uuid.UUID, *, force: bool = False) -> Outreach | None:
    o = await db.get(Outreach, outreach_id, with_for_update=True)
    if o is None or o.status != "scheduled":
        return o
    now = now_utc()
    if not force and o.scheduled_for > now + timedelta(seconds=5):
        return o
    cfg = await config_for(db, o.lawyer_id)
    if o.created_by == "system" and not (cfg.enabled and cfg.outbound.enabled):
        o.status, o.completed_at, o.result = "skipped", now, {"reason": "outbound turned off"}
        return o
    text = await compose_message(db, o)
    if not text:
        o.status, o.completed_at, o.result = "skipped", now, {"reason": "no longer needed"}
        return o
    o.message = text
    if not force and o.created_by == "system":
        resume = _quiet_until(cfg, now)
        if resume is not None:
            o.scheduled_for = resume
            return o
    o.attempts += 1
    o.last_attempt_at = now
    if o.channel == "message":
        await _send_message(db, o, text, cfg)
        return o

    from app.modules.calls import service as calls

    if not await is_online(o.client_id):
        await _retry_or_fallback(db, o, cfg, text, "client offline")
        return o
    busy = await db.scalar(
        select(Call.id).where(
            Call.status.in_(calls.LIVE), Call.client_id == o.client_id, Call.created_at > now - timedelta(hours=3)
        ).limit(1)
    )
    if busy is not None:
        await _retry_or_fallback(db, o, cfg, text, "client on another call")
        return o
    call = await calls.start_outbound(db, o, cfg)
    o.status, o.call_id = "in_progress", call.id
    publish_after_commit(db, [o.lawyer_id], "outreach.updated", {"id": str(o.id), "status": o.status})
    return o


async def call_finished(db: AsyncSession, call: Call) -> None:
    # A reschedule may have retired this attempt or reused its deduplication key.
    o = await db.get(Outreach, call.outreach_id, with_for_update=True, populate_existing=True)
    if o is None or o.status != "in_progress" or o.call_id != call.id:
        return
    cfg = await config_for(db, o.lawyer_id)
    if call.status == "ended" and call.answered_at:
        o.status, o.completed_at = "completed", now_utc()
        o.result = {**(o.result or {}), "delivered_by": "call", "seconds": call.duration_seconds,
                    "confirmed": (call.meta or {}).get("confirmed")}
        if (call.meta or {}).get("confirmed") is False:
            o.result["needs_attention"] = True
    else:
        why = "declined" if call.status == "declined" else "no answer"
        text = await compose_message(db, o)
        if text and (o.created_by != "system" or (cfg.enabled and cfg.outbound.enabled)):
            await _retry_or_fallback(db, o, cfg, text, why)
        else:
            o.status, o.completed_at = "skipped", now_utc()
    publish_after_commit(db, [o.lawyer_id], "outreach.updated", {"id": str(o.id), "status": o.status})


async def sweep(db: AsyncSession, limit: int = 100) -> int:
    """Queue every outreach that is due (cron)."""
    due = (await db.scalars(
        select(Outreach.id).where(Outreach.status == "scheduled", Outreach.scheduled_for <= now_utc())
        .order_by(Outreach.scheduled_for).limit(limit)
    )).all()
    for oid in due:
        enqueue_after_commit(db, "run_outreach", str(oid))
    # Calls stuck "in progress" (e.g. worker restart) are released after 15 minutes.
    stuck = (await db.scalars(
        select(Outreach).where(Outreach.status == "in_progress", Outreach.last_attempt_at < now_utc() - timedelta(minutes=15))
        .with_for_update(skip_locked=True).limit(limit)
    )).all()
    for o in stuck:
        o.status, o.scheduled_for = "scheduled", now_utc()
    return len(due)


# ---------------------------------------------------------------- lawyer-facing API helpers
def serialize(o: Outreach, client_name: str | None, case_title: str | None) -> dict[str, Any]:
    return {
        "id": o.id, "kind": o.kind, "kind_label": KIND_LABELS.get(o.kind, o.kind), "channel": o.channel,
        "status": o.status, "scheduled_for": o.scheduled_for, "attempts": o.attempts, "message": o.message,
        "note": o.note, "result": o.result or {}, "client_id": o.client_id, "client_name": client_name,
        "case_id": o.case_id, "case_title": case_title, "call_id": o.call_id, "created_by": o.created_by,
        "completed_at": o.completed_at, "created_at": o.created_at,
    }


async def list_for_lawyer(db: AsyncSession, lawyer_id: uuid.UUID, *, scope: str = "upcoming", limit: int = 100) -> list[dict[str, Any]]:
    stmt = (
        select(Outreach, User.full_name, Case.title)
        .join(User, User.id == Outreach.client_id)
        .outerjoin(Case, Case.id == Outreach.case_id)
        .where(Outreach.lawyer_id == lawyer_id)
    )
    if scope == "upcoming":
        stmt = stmt.where(Outreach.status.in_(("scheduled", "in_progress"))).order_by(Outreach.scheduled_for)
    else:
        stmt = stmt.where(Outreach.status.not_in(("scheduled", "in_progress"))).order_by(
            Outreach.completed_at.desc().nulls_last(), Outreach.created_at.desc())
    rows = (await db.execute(stmt.limit(limit))).all()
    return [serialize(o, name, title) for o, name, title in rows]


async def create_custom(
    db: AsyncSession, principal: Any, *, client_id: uuid.UUID, case_id: uuid.UUID | None, channel: str,
    message: str, when: datetime | None,
) -> Outreach:
    from app.modules.engagements.service import require_client_of_tenant

    await require_client_of_tenant(db, principal.tenant_id, client_id)
    if case_id is not None:
        case = await db.get(Case, case_id)
        if case is None or case.tenant_id != principal.tenant_id or case.client_id != client_id:
            raise not_found("Case")
    when = when or now_utc()
    if when < now_utc() - timedelta(minutes=5):
        raise bad_request("Choose a time in the future.")
    return await schedule(
        db, tenant_id=principal.tenant_id, lawyer_id=principal.id, client_id=client_id, case_id=case_id,
        kind="custom", channel=channel, when=when, message=message.strip(), created_by="lawyer",
    )


async def get_for_lawyer(db: AsyncSession, principal: Any, outreach_id: uuid.UUID) -> Outreach:
    o = await db.get(Outreach, outreach_id, with_for_update=True)
    if o is None or o.lawyer_id != principal.id:
        raise not_found("Reminder")
    return o


def lawyer_label(user: User) -> str:
    return display_name(user.full_name, user.role)
