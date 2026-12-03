from __future__ import annotations

import uuid
from datetime import datetime

import anyio
from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, model_validator

from app.core import storage
from app.core.database import commit
from app.core.deps import DB, CurrentUser
from app.core.errors import forbidden, not_found
from app.core.ratelimit import rate_limit
from app.modules.chat import service
from app.modules.chat.models import Message

router = APIRouter(tags=["chat"])


class StartConversation(BaseModel):
    client_id: uuid.UUID | None = None
    lawyer_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one(self) -> "StartConversation":
        if not (self.client_id or self.lawyer_id):
            raise ValueError("Choose who you want to message")
        return self


class SendMessage(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class ConversationUpdate(BaseModel):
    assistant_mode: str = Field(pattern="^(auto|on|off)$")


@router.get("/conversations")
async def conversations(principal: CurrentUser, db: DB) -> list[dict]:
    return await service.list_conversations(db, principal)


@router.post("/conversations", status_code=201)
async def start(body: StartConversation, principal: CurrentUser, db: DB) -> dict:
    other = body.client_id if principal.is_lawyer else body.lawyer_id
    if other is None:
        raise forbidden("Choose who you want to message.")
    conv = await service.start_conversation(db, principal, other)
    await commit(db)
    return await service.conversation_detail(db, principal, conv)


@router.get("/conversations/unread")
async def unread(principal: CurrentUser, db: DB) -> dict:
    return {"unread": await service.unread_total(db, principal.id)}


@router.get("/conversations/{conversation_id}")
async def detail(conversation_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    conv = await service.get_conversation_for(db, principal, conversation_id)
    return await service.conversation_detail(db, principal, conv)


@router.patch("/conversations/{conversation_id}")
async def update(conversation_id: uuid.UUID, body: ConversationUpdate, principal: CurrentUser, db: DB) -> dict:
    conv = await service.get_conversation_for(db, principal, conversation_id)
    if principal.id != conv.lawyer_id:
        raise forbidden("Only the lawyer can change assistant replies for this chat.")
    conv.assistant_mode = body.assistant_mode
    await commit(db)
    return await service.conversation_detail(db, principal, conv)


@router.get("/conversations/{conversation_id}/messages")
async def messages(
    conversation_id: uuid.UUID,
    principal: CurrentUser,
    db: DB,
    before: datetime | None = None,
    limit: int = Query(default=40, ge=1, le=100),
) -> dict:
    conv = await service.get_conversation_for(db, principal, conversation_id)
    return await service.list_messages(db, conv, before, limit)


@router.post(
    "/conversations/{conversation_id}/messages", status_code=201, dependencies=[rate_limit("message", 60, 60)]
)
async def send(conversation_id: uuid.UUID, body: SendMessage, principal: CurrentUser, db: DB) -> dict:
    conv = await service.get_conversation_for(db, principal, conversation_id)
    m = await service.send_text(db, principal, conv, body.body)
    await commit(db)
    return service.serialize_message(m, principal.user.full_name)


@router.post(
    "/conversations/{conversation_id}/voice", status_code=201, dependencies=[rate_limit("voice-note", 30, 300)]
)
async def voice_note(
    conversation_id: uuid.UUID,
    principal: CurrentUser,
    db: DB,
    file: UploadFile = File(...),
    seconds: float = Form(default=0, ge=0, le=600),
) -> dict:
    conv = await service.get_conversation_for(db, principal, conversation_id)
    data = await file.read(service.MAX_VOICE_BYTES + 1)
    m = await service.save_voice_note(db, principal, conv, data, file.content_type or "", seconds)
    await commit(db)
    return service.serialize_message(m, principal.user.full_name)


@router.post("/conversations/{conversation_id}/read")
async def read(conversation_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    conv = await service.get_conversation_for(db, principal, conversation_id)
    await service.mark_read(db, principal, conv)
    await commit(db)
    return {"ok": True}


@router.get("/media/voice/{message_id}")
async def voice_file(message_id: uuid.UUID, db: DB, t: str = Query(max_length=2000)) -> Response:
    if not storage.verify("voice", message_id, t):
        raise not_found("Recording")
    m = await db.get(Message, message_id)
    if m is None or not m.audio_path:
        raise not_found("Recording")
    ext = m.audio_path.rsplit(".", 1)[-1]
    media = {"webm": "audio/webm", "ogg": "audio/ogg", "m4a": "audio/mp4", "mp3": "audio/mpeg", "wav": "audio/wav", "aac": "audio/aac"}
    try:
        data = await anyio.to_thread.run_sync(storage.read_bytes, m.audio_path)
    except FileNotFoundError:
        raise not_found("Recording") from None
    return Response(
        data, media_type=media.get(ext, "application/octet-stream"),
        headers={"Cache-Control": "private, max-age=3600"},
    )
