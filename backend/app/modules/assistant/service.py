"""Assistant settings, live status and the audit log of actions taken on a lawyer's behalf."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.realtime import is_online, publish_after_commit
from app.core.timeutil import now_utc
from app.modules.assistant.config import AssistantConfig, load_config
from app.modules.assistant.models import AssistantAction, AssistantSettings
from app.modules.auth.models import User
from app.modules.lawyers.models import LawyerProfile

ACTION_LABELS = {
    "replied": "Replied to a message",
    "shared_status": "Shared a case update",
    "shared_hearing": "Shared hearing details",
    "booked_appointment": "Booked an appointment",
    "cancelled_appointment": "Cancelled an appointment",
    "offered_slots": "Offered appointment times",
    "took_message": "Took a message",
    "escalated": "Flagged an urgent matter",
    "answered_question": "Answered a legal question",
    "shared_documents": "Shared pending document requests",
    "answered_call": "Answered a call",
    "outbound_call": "Called a client",
    "sent_hearing_reminder": "Sent a hearing reminder",
    "sent_appointment_reminder": "Sent an appointment reminder",
    "sent_deadline_reminder": "Sent a deadline reminder",
    "sent_document_request": "Requested documents",
    "sent_case_update": "Sent a case update",
    "sent_custom": "Sent a message",
}


async def get_config(db: AsyncSession, lawyer_id: uuid.UUID) -> AssistantConfig:
    row = await db.get(AssistantSettings, lawyer_id)
    return load_config(row.config if row else None)


async def lawyer_is_away(db: AsyncSession, lawyer_id: uuid.UUID) -> bool:
    availability = await db.scalar(select(LawyerProfile.availability).where(LawyerProfile.user_id == lawyer_id))
    if availability in ("away", "busy"):
        return True
    return not await is_online(lawyer_id)


async def live_status(db: AsyncSession, lawyer_id: uuid.UUID, cfg: AssistantConfig) -> dict[str, Any]:
    now = now_utc()
    online = await is_online(lawyer_id)
    availability = await db.scalar(select(LawyerProfile.availability).where(LawyerProfile.user_id == lawyer_id))
    away = (not online) or availability in ("away", "busy")
    in_hours = cfg.office_hours.contains(now)
    chat_mode = cfg.inbound_chat.mode
    answers_chats = cfg.enabled and cfg.inbound_chat.enabled and (
        chat_mode == "always" or (chat_mode == "when_away" and away) or (chat_mode == "outside_hours" and (away or not in_hours))
    )
    answers_calls = cfg.enabled and cfg.inbound_calls.enabled and (cfg.inbound_calls.mode == "always" or away)
    return {
        "online": online,
        "availability": availability,
        "in_office_hours": in_hours,
        "answering_chats_now": answers_chats,
        "answering_calls_now": answers_calls,
        "calls_fallback_seconds": cfg.inbound_calls.ring_seconds if cfg.enabled and cfg.inbound_calls.enabled else None,
    }


async def settings_payload(db: AsyncSession, lawyer_id: uuid.UUID) -> dict[str, Any]:
    row = await db.get(AssistantSettings, lawyer_id)
    cfg = load_config(row.config if row else None)
    return {
        "config": cfg.model_dump(),
        "updated_at": row.updated_at if row else None,
        "status": await live_status(db, lawyer_id, cfg),
    }


async def save_config(db: AsyncSession, lawyer_id: uuid.UUID, tenant_id: uuid.UUID, cfg: AssistantConfig) -> None:
    row = await db.get(AssistantSettings, lawyer_id)
    if row is None:
        row = AssistantSettings(lawyer_id=lawyer_id, tenant_id=tenant_id, config={})
        db.add(row)
    row.config = cfg.model_dump()
    await db.flush()


async def log_action(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    lawyer_id: uuid.UUID,
    channel: str,
    action: str,
    summary: str,
    client_id: uuid.UUID | None = None,
    case_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    call_id: uuid.UUID | None = None,
    detail: dict[str, Any] | None = None,
) -> AssistantAction:
    row = AssistantAction(
        tenant_id=tenant_id, lawyer_id=lawyer_id, client_id=client_id, case_id=case_id,
        conversation_id=conversation_id, call_id=call_id, channel=channel, action=action,
        summary=summary[:2000], detail=detail or {},
    )
    db.add(row)
    await db.flush()
    publish_after_commit(db, [lawyer_id], "assistant.action", {"id": str(row.id), "action": action, "summary": row.summary})
    return row


def serialize_action(a: AssistantAction, client_name: str | None) -> dict[str, Any]:
    return {
        "id": a.id,
        "channel": a.channel,
        "action": a.action,
        "label": ACTION_LABELS.get(a.action, a.action.replace("_", " ").capitalize()),
        "summary": a.summary,
        "client_id": a.client_id,
        "client_name": client_name,
        "case_id": a.case_id,
        "conversation_id": a.conversation_id,
        "call_id": a.call_id,
        "detail": {k: v for k, v in (a.detail or {}).items() if k in {"intent", "when", "mode", "reply", "question", "kind"}},
        "created_at": a.created_at,
    }


async def activity(
    db: AsyncSession, lawyer_id: uuid.UUID, *, before: datetime | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    stmt = (
        select(AssistantAction, User.full_name)
        .outerjoin(User, User.id == AssistantAction.client_id)
        .where(AssistantAction.lawyer_id == lawyer_id)
    )
    if before is not None:
        stmt = stmt.where(AssistantAction.created_at < before)
    rows = (await db.execute(stmt.order_by(AssistantAction.created_at.desc()).limit(limit))).all()
    return [serialize_action(a, name) for a, name in rows]
