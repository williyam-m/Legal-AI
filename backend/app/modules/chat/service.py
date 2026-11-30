"""Lawyer-client messaging: conversations, messages, voice notes, typing and read receipts."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy import func as sa_func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import bad_request, not_found
from app.core.jobs import enqueue_after_commit
from app.core.realtime import online_map, publish, publish_after_commit
from app.core.redis import get_redis
from app.core.text import clip, display_name, initials
from app.core.timeutil import now_utc
from app.modules.assistant.config import load_config
from app.modules.assistant.models import AssistantSettings
from app.modules.auth.models import User
from app.modules.chat.models import Conversation, ConversationParticipant, Message
from app.modules.engagements.models import Engagement
from app.modules.lawyers.models import LawyerProfile
from app.modules.memory import service as memory

PREVIEWS = {"voice": "Voice message", "document": "Shared a document", "call": "Call"}
PUBLIC_META = {
    "assistant_name", "transcribing", "language", "document_name", "call_status", "call_seconds",
    "handled_by", "kind", "engagement_id", "outreach_id", "intent", "booked_event_id",
}
VOICE_TYPES = {
    "audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
    "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/aac": ".aac",
}
MAX_VOICE_BYTES = 8 * 1024 * 1024


# ---------------------------------------------------------------- helpers
async def assistant_name_for(db: AsyncSession, lawyer_id: uuid.UUID) -> str:
    row = await db.get(AssistantSettings, lawyer_id)
    return load_config(row.config if row else None).persona.name


def voice_url(m: Message) -> str | None:
    if not m.audio_path:
        return None
    return f"/api/media/voice/{m.id}?t={storage.sign('voice', m.id)}"


def serialize_message(m: Message, sender_name: str | None = None) -> dict[str, Any]:
    meta = m.meta or {}
    if m.sender_type == "assistant":
        sender_name = meta.get("assistant_name") or "Assistant"
    return {
        "id": m.id,
        "conversation_id": m.conversation_id,
        "sender_id": m.sender_id,
        "sender_type": m.sender_type,
        "sender_name": sender_name,
        "kind": m.kind,
        "body": m.body,
        "audio_url": voice_url(m),
        "audio_seconds": m.audio_seconds,
        "document_id": m.document_id,
        "call_id": m.call_id,
        "meta": {k: v for k, v in meta.items() if k in PUBLIC_META},
        "created_at": m.created_at,
    }


async def get_or_create_conversation(
    db: AsyncSession, tenant_id: uuid.UUID, lawyer_id: uuid.UUID, client_id: uuid.UUID
) -> Conversation:
    def _query():
        return select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.lawyer_id == lawyer_id,
            Conversation.client_id == client_id,
        )

    conv = await db.scalar(_query())
    if conv is not None:
        return conv
    try:
        async with db.begin_nested():
            conv = Conversation(
                tenant_id=tenant_id, lawyer_id=lawyer_id, client_id=client_id,
                assistant_mode="auto", assistant_state={}, last_message_preview="",
            )
            db.add(conv)
            await db.flush()
            db.add_all([
                ConversationParticipant(conversation_id=conv.id, user_id=lawyer_id),
                ConversationParticipant(conversation_id=conv.id, user_id=client_id),
            ])
            await db.flush()
    except IntegrityError:
        conv = await db.scalar(_query())
    return conv


async def get_conversation_for(db: AsyncSession, principal: Any, conversation_id: uuid.UUID) -> Conversation:
    conv = await db.get(Conversation, conversation_id)
    if conv is None or principal.id not in (conv.lawyer_id, conv.client_id):
        raise not_found("Conversation")
    return conv


def other_party(conv: Conversation, user_id: uuid.UUID) -> uuid.UUID:
    return conv.client_id if user_id == conv.lawyer_id else conv.lawyer_id


# ---------------------------------------------------------------- posting
async def post_message(
    db: AsyncSession,
    conv: Conversation,
    *,
    sender: User | None,
    sender_type: str,
    body: str = "",
    kind: str = "text",
    trigger_assistant: bool = False,
    meta: dict[str, Any] | None = None,
    audio_path: str | None = None,
    audio_seconds: float | None = None,
    document_id: uuid.UUID | None = None,
    call_id: uuid.UUID | None = None,
) -> Message:
    now = now_utc()
    m = Message(
        conversation_id=conv.id, tenant_id=conv.tenant_id, sender_id=sender.id if sender else None,
        sender_type=sender_type, kind=kind, body=body or "", audio_path=audio_path,
        audio_seconds=audio_seconds, document_id=document_id, call_id=call_id, meta=meta or {},
    )
    db.add(m)
    conv.last_message_at = now
    conv.last_message_preview = clip(body or PREVIEWS.get(kind, ""), 200)
    if sender is not None:
        await db.execute(
            update(ConversationParticipant)
            .where(ConversationParticipant.conversation_id == conv.id, ConversationParticipant.user_id == sender.id)
            .values(last_read_at=now)
        )
    await db.flush()
    name = display_name(sender.full_name, sender.role) if sender else None
    publish_after_commit(db, [conv.lawyer_id, conv.client_id], "message.new", serialize_message(m, name))
    if kind == "text" and len((body or "").strip()) >= 12 and sender_type != "system":
        memory.index_after_commit(db, "message", m.id)
    if trigger_assistant and sender_type == "client":
        enqueue_after_commit(
            db, "assistant_reply", str(conv.id), str(m.id), defer_seconds=settings.assistant_reply_delay_seconds
        )
    return m


async def send_text(db: AsyncSession, principal: Any, conv: Conversation, body: str) -> Message:
    body = (body or "").strip()
    if not body:
        raise bad_request("Type a message first.")
    sender_type = "lawyer" if principal.id == conv.lawyer_id else "client"
    return await post_message(
        db, conv, sender=principal.user, sender_type=sender_type, body=body,
        trigger_assistant=sender_type == "client",
    )


async def save_voice_note(
    db: AsyncSession, principal: Any, conv: Conversation, data: bytes, mime: str, seconds: float
) -> Message:
    base_mime = (mime or "").split(";")[0].strip().lower()
    ext = VOICE_TYPES.get(base_mime)
    if ext is None:
        raise bad_request("This audio format isn't supported. Please try recording again.")
    if not data:
        raise bad_request("The recording was empty. Please try again.")
    if len(data) > MAX_VOICE_BYTES or seconds > settings.max_voice_seconds + 2:
        raise bad_request(f"Voice messages can be up to {settings.max_voice_seconds // 60} minutes long.")
    path = storage.save_bytes(data, folder="voice", ext=ext)
    sender_type = "lawyer" if principal.id == conv.lawyer_id else "client"
    m = await post_message(
        db, conv, sender=principal.user, sender_type=sender_type, kind="voice", body="",
        audio_path=path, audio_seconds=round(seconds, 1) if seconds else None, meta={"transcribing": True},
    )
    enqueue_after_commit(db, "transcribe_voice_message", str(m.id))
    return m


# ---------------------------------------------------------------- reading
async def list_conversations(db: AsyncSession, principal: Any) -> list[dict[str, Any]]:
    cp = ConversationParticipant
    unread_sq = (
        select(sa_func.count(Message.id))
        .where(
            Message.conversation_id == Conversation.id,
            or_(Message.sender_id.is_(None), Message.sender_id != principal.id),
            or_(cp.last_read_at.is_(None), Message.created_at > cp.last_read_at),
        )
        .correlate(Conversation, cp)
        .scalar_subquery()
    )
    other_col = Conversation.client_id if principal.is_lawyer else Conversation.lawyer_id
    mine = Conversation.lawyer_id if principal.is_lawyer else Conversation.client_id
    rows = (
        await db.execute(
            select(Conversation, User, unread_sq.label("unread"))
            .join(cp, and_(cp.conversation_id == Conversation.id, cp.user_id == principal.id))
            .join(User, User.id == other_col)
            .where(mine == principal.id)
            .order_by(Conversation.last_message_at.desc().nulls_last(), Conversation.created_at.desc())
            .limit(200)
        )
    ).all()
    presence = await online_map([u.id for _, u, _ in rows])
    slugs: dict[uuid.UUID, str] = {}
    names: dict[uuid.UUID, str] = {}
    if not principal.is_lawyer and rows:
        lawyer_ids = [u.id for _, u, _ in rows]
        slugs = dict((await db.execute(
            select(LawyerProfile.user_id, LawyerProfile.slug).where(LawyerProfile.user_id.in_(lawyer_ids))
        )).all())
        for row in (await db.scalars(select(AssistantSettings).where(AssistantSettings.lawyer_id.in_(lawyer_ids)))).all():
            names[row.lawyer_id] = load_config(row.config).persona.name
    elif rows:
        names[principal.id] = await assistant_name_for(db, principal.id)
    out = []
    for conv, other, unread in rows:
        out.append({
            "id": conv.id,
            "case_id": conv.case_id,
            "assistant_mode": conv.assistant_mode,
            "assistant_name": names.get(conv.lawyer_id, "Assistant"),
            "last_message_at": conv.last_message_at,
            "last_message_preview": conv.last_message_preview,
            "unread": unread or 0,
            "lawyer_id": conv.lawyer_id,
            "client_id": conv.client_id,
            "other": {
                "id": other.id,
                "name": display_name(other.full_name, other.role),
                "initials": initials(other.full_name),
                "role": other.role,
                "online": presence.get(str(other.id), False),
                "slug": slugs.get(other.id),
                "phone": other.phone if principal.is_lawyer else None,
            },
        })
    return out


async def conversation_detail(db: AsyncSession, principal: Any, conv: Conversation) -> dict[str, Any]:
    other_id = other_party(conv, principal.id)
    other = await db.get(User, other_id)
    other_read = await db.scalar(
        select(ConversationParticipant.last_read_at).where(
            ConversationParticipant.conversation_id == conv.id, ConversationParticipant.user_id == other_id
        )
    )
    presence = await online_map([other_id])
    slug = await db.scalar(select(LawyerProfile.slug).where(LawyerProfile.user_id == conv.lawyer_id))
    availability = await db.scalar(select(LawyerProfile.availability).where(LawyerProfile.user_id == conv.lawyer_id))
    engagement = await db.scalar(
        select(Engagement.status).where(
            Engagement.tenant_id == conv.tenant_id, Engagement.client_id == conv.client_id,
            Engagement.lawyer_id == conv.lawyer_id,
        ).order_by(Engagement.created_at.desc()).limit(1)
    )
    return {
        "id": conv.id,
        "case_id": conv.case_id,
        "assistant_mode": conv.assistant_mode,
        "assistant_name": await assistant_name_for(db, conv.lawyer_id),
        "lawyer_id": conv.lawyer_id,
        "client_id": conv.client_id,
        "engagement_status": engagement,
        "lawyer_availability": availability,
        "other_last_read_at": other_read,
        "other": {
            "id": other.id,
            "name": display_name(other.full_name, other.role),
            "initials": initials(other.full_name),
            "role": other.role,
            "online": presence.get(str(other.id), False),
            "slug": slug if principal.is_client else None,
            "phone": other.phone if principal.is_lawyer else None,
        },
    }


async def list_messages(
    db: AsyncSession, conv: Conversation, before: datetime | None, limit: int
) -> dict[str, Any]:
    stmt = (
        select(Message, User.full_name, User.role)
        .outerjoin(User, User.id == Message.sender_id)
        .where(Message.conversation_id == conv.id)
    )
    if before is not None:
        stmt = stmt.where(Message.created_at < before)
    rows = (await db.execute(stmt.order_by(Message.created_at.desc()).limit(limit + 1))).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [serialize_message(m, display_name(n, r) if n else None) for m, n, r in reversed(rows)]
    return {"items": items, "has_more": has_more}


async def mark_read(db: AsyncSession, principal: Any, conv: Conversation) -> None:
    now = now_utc()
    await db.execute(
        update(ConversationParticipant)
        .where(ConversationParticipant.conversation_id == conv.id, ConversationParticipant.user_id == principal.id)
        .values(last_read_at=now)
    )
    publish_after_commit(
        db, [other_party(conv, principal.id)], "conversation.read",
        {"conversation_id": str(conv.id), "user_id": str(principal.id), "read_at": now},
    )


async def unread_total(db: AsyncSession, user_id: uuid.UUID) -> int:
    cp = ConversationParticipant
    total = await db.scalar(
        select(sa_func.count(Message.id))
        .join(cp, and_(cp.conversation_id == Message.conversation_id, cp.user_id == user_id))
        .where(
            or_(Message.sender_id.is_(None), Message.sender_id != user_id),
            or_(cp.last_read_at.is_(None), Message.created_at > cp.last_read_at),
        )
    )
    return int(total or 0)


async def start_conversation(db: AsyncSession, principal: Any, other_id: uuid.UUID) -> Conversation:
    if principal.is_lawyer:
        from app.modules.engagements.service import require_client_of_tenant

        await require_client_of_tenant(db, principal.tenant_id, other_id)
        return await get_or_create_conversation(db, principal.tenant_id, principal.id, other_id)
    engagement = await db.scalar(
        select(Engagement).where(
            Engagement.client_id == principal.id, Engagement.lawyer_id == other_id,
            Engagement.status.in_(("requested", "active", "closed")),
        ).order_by(Engagement.created_at.desc()).limit(1)
    )
    if engagement is None:
        raise bad_request("Send a consultation request to this lawyer first.")
    return await get_or_create_conversation(db, engagement.tenant_id, other_id, principal.id)


# ---------------------------------------------------------------- realtime relays
async def conversation_parties(conversation_id: str) -> tuple[str, str] | None:
    try:
        conv_uuid = uuid.UUID(str(conversation_id))
    except ValueError:
        return None
    redis = get_redis()
    key = f"conv:{conv_uuid}:parties"
    cached = await redis.get(key)
    if cached:
        a, b = cached.split(",")
        return a, b
    async with SessionLocal() as db:
        row = (await db.execute(
            select(Conversation.lawyer_id, Conversation.client_id).where(Conversation.id == conv_uuid)
        )).first()
    if not row:
        return None
    await redis.set(key, f"{row[0]},{row[1]}", ex=86400)
    return str(row[0]), str(row[1])


async def relay_typing(user_id: str, payload: dict[str, Any]) -> None:
    parties = await conversation_parties(str(payload.get("conversation_id", "")))
    if not parties or user_id not in parties:
        return
    other = parties[1] if parties[0] == user_id else parties[0]
    await publish([other], "typing", {"conversation_id": str(payload.get("conversation_id")), "user_id": user_id})
