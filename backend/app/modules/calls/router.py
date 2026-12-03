from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, File, Form, Query, UploadFile, WebSocket
from pydantic import BaseModel, Field

from app.core.database import commit
from app.core.deps import DB, CurrentUser
from app.core.errors import bad_request
from app.core.ratelimit import hit
from app.modules.calls import service

router = APIRouter(prefix="/calls", tags=["calls"])
MAX_AUDIO = 6 * 1024 * 1024


class StartCall(BaseModel):
    conversation_id: uuid.UUID
    media: Literal["audio", "video"] = "audio"


class EndCall(BaseModel):
    reason: str = Field(default="hangup", max_length=32)


@router.get("/ice")
async def ice(principal: CurrentUser) -> dict:
    """STUN/TURN servers for the browser (relay credentials are short-lived)."""
    return await service.ice_servers(principal.id)


@router.get("")
async def history(principal: CurrentUser, db: DB, limit: int = Query(default=50, ge=1, le=100)) -> list[dict]:
    return await service.history(db, principal, limit)


@router.post("", status_code=201)
async def start(body: StartCall, principal: CurrentUser, db: DB) -> dict:
    await hit(f"call:{principal.id}", 20, 600)
    call = await service.start_call(db, principal, body.conversation_id, body.media)
    await commit(db)
    return await service.payload(db, call, principal.id)


@router.get("/{call_id}")
async def get(call_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    call = await service.get_call_for(db, principal, call_id)
    return await service.payload(db, call, principal.id)


@router.post("/{call_id}/accept")
async def accept(call_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    call = await service.accept(db, principal, call_id)
    await commit(db)
    return await service.payload(db, call, principal.id)


@router.post("/{call_id}/decline")
async def decline(call_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    call = await service.decline(db, principal, call_id)
    await commit(db)
    return await service.payload(db, call, principal.id)


@router.post("/{call_id}/assistant")
async def handoff(call_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    call = await service.handoff(db, principal, call_id)
    await commit(db)
    return await service.payload(db, call, principal.id)


@router.post("/{call_id}/end")
async def end(call_id: uuid.UUID, body: EndCall, principal: CurrentUser, db: DB) -> dict:
    call = await service.end(db, principal, call_id, body.reason)
    await commit(db)
    return await service.payload(db, call, principal.id)


@router.post("/{call_id}/assistant/start")
async def assistant_start(call_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    result = await service.assistant_start(db, principal, call_id)
    await commit(db)
    return result


@router.websocket("/{call_id}/live")
async def live_call(ws: WebSocket, call_id: uuid.UUID) -> None:
    """Live voice with the assistant: streamed speech in, live captions and spoken replies out."""
    from app.modules.calls.live import handle

    await handle(ws, call_id)


@router.websocket("/{call_id}/transcribe")
async def transcribe_call(ws: WebSocket, call_id: uuid.UUID) -> None:
    """Live transcript of a call between people: each side streams its own microphone."""
    from app.modules.calls.transcribe import handle

    await handle(ws, call_id)


@router.post("/{call_id}/assistant/turn")
async def assistant_turn(
    call_id: uuid.UUID,
    principal: CurrentUser,
    db: DB,
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None, max_length=1000),
) -> dict:
    await hit(f"call-turn:{principal.id}", 60, 300)
    audio = None
    if file is not None:
        audio = await file.read(MAX_AUDIO + 1)
        if len(audio) > MAX_AUDIO:
            raise bad_request("That was too long. Please speak in shorter sentences.")
    if not audio and not (text or "").strip():
        raise bad_request("Say something, or type a reply.")
    result = await service.assistant_turn(db, principal, call_id, audio=audio, text=text)
    await commit(db)
    return result
