"""Inbound chat: decides when the lawyer's assistant replies to a client, and posts the reply."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import settings
from app.core.jobs import enqueue_after_commit
from app.core.realtime import is_online, publish, publish_after_commit
from app.core.timeutil import now_utc
from app.modules.assistant import agent
from app.modules.assistant.config import AssistantConfig
from app.modules.assistant.service import get_config
from app.modules.auth.models import User
from app.modules.chat.models import Conversation, Message
from app.modules.chat.service import post_message, serialize_message
from app.modules.lawyers.models import LawyerProfile
from app.modules.memory import service as memory
from app.modules.voice import service as voice

log = logging.getLogger(__name__)
HISTORY = 8


async def should_answer(db: AsyncSession, conv: Conversation, cfg: AssistantConfig) -> tuple[bool, bool]:
    """Returns (answer?, lawyer_away)."""
    online = await is_online(conv.lawyer_id)
    availability = await db.scalar(select(LawyerProfile.availability).where(LawyerProfile.user_id == conv.lawyer_id))
    away = (not online) or availability in ("away", "busy")
    if conv.assistant_mode == "off" or not cfg.enabled:
        return False, away
    if conv.assistant_mode == "on":
        return True, away
    if not cfg.inbound_chat.enabled:
        return False, away
    # The lawyer is online and actively chatting in this thread: stay out of the way.
    recent_human = None if not online else await db.scalar(
        select(Message.id).where(
            Message.conversation_id == conv.id, Message.sender_type == "lawyer",
            Message.created_at > now_utc() - timedelta(minutes=settings.human_active_minutes),
        ).limit(1)
    )
    if recent_human is not None:
        return False, away
    mode = cfg.inbound_chat.mode
    if mode == "always":
        return True, away
    if mode == "outside_hours":
        return away or not cfg.office_hours.contains(now_utc()), away
    return away, away


async def reply_to_message(db: AsyncSession, conversation_id: uuid.UUID, message_id: uuid.UUID) -> Message | None:
    conv = await db.get(Conversation, conversation_id, with_for_update=True)
    msg = await db.get(Message, message_id)
    if conv is None or msg is None or msg.conversation_id != conv.id or msg.sender_type != "client":
        return None
    text = (msg.body or "").strip()
    if not text:
        return None
    # Answer only the latest client message, and only if nobody has replied since.
    later = await db.scalar(
        select(Message.id).where(
            Message.conversation_id == conv.id, Message.created_at > msg.created_at,
            Message.sender_type.in_(("client", "lawyer", "assistant")),
        ).limit(1)
    )
    if later is not None:
        return None
    cfg = await get_config(db, conv.lawyer_id)
    answer, away = await should_answer(db, conv, cfg)
    if not answer:
        return None

    lawyer = await db.get(User, conv.lawyer_id)
    client = await db.get(User, conv.client_id)
    await publish([conv.client_id], "typing", {"conversation_id": str(conv.id), "user_id": "assistant"})
    rows = (await db.scalars(
        select(Message).where(
            Message.conversation_id == conv.id, Message.created_at < msg.created_at,
            Message.sender_type.in_(("client", "lawyer", "assistant")),
        ).order_by(Message.created_at.desc()).limit(HISTORY)
    )).all()
    history = [("client" if m.sender_type == "client" else "assistant", m.body) for m in reversed(rows) if m.body]
    state = dict(conv.assistant_state or {})
    turn = await agent.respond(
        db, lawyer=lawyer, client=client, tenant_id=conv.tenant_id, cfg=cfg, text=text, channel="chat",
        memo=state.get("memo"), history=history, language=(msg.meta or {}).get("language"),
        conversation_id=conv.id, away=away,
    )
    if not turn.reply:
        return None
    state["memo"] = turn.memo
    state["last_reply_at"] = now_utc().isoformat()
    conv.assistant_state = state
    meta: dict[str, Any] = {"assistant_name": cfg.persona.name, "intent": turn.intent, "language": turn.language}
    if turn.meta.get("booked_event_id"):
        meta["booked_event_id"] = turn.meta["booked_event_id"]
    return await post_message(db, conv, sender=None, sender_type="assistant", body=turn.reply, meta=meta)


async def transcribe_voice_message(db: AsyncSession, message_id: uuid.UUID) -> None:
    """Fill in the text of a voice note; a client's voice note is then answered like a typed one."""
    msg = await db.get(Message, message_id)
    if msg is None or not msg.audio_path:
        return
    conv = await db.get(Conversation, msg.conversation_id)
    sender = await db.get(User, msg.sender_id) if msg.sender_id else None
    try:
        result = await voice.transcribe(storage.read_bytes(msg.audio_path), None)
        text, language = (result.get("text") or "").strip(), result.get("language")
    except (voice.VoiceUnavailable, OSError, ValueError):
        text, language = "", None
    meta = {k: v for k, v in (msg.meta or {}).items() if k != "transcribing"}
    if language:
        meta["language"] = language
    msg.body, msg.meta = text, meta
    await db.flush()
    name = sender.full_name if sender else None
    publish_after_commit(db, [conv.lawyer_id, conv.client_id], "message.updated", serialize_message(msg, name))
    if len(text) >= 12:
        memory.index_after_commit(db, "message", msg.id)
    if text and msg.sender_type == "client":
        enqueue_after_commit(db, "assistant_reply", str(conv.id), str(msg.id))
