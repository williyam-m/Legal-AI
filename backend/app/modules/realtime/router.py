"""WebSocket endpoint: live events, presence, typing and call signalling.

The browser authenticates with its access token in the first frame (never in the URL).
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.websockets import WebSocketState
from sqlalchemy import or_, select, update

from app.core.database import SessionLocal
from app.core.deps import principal_from_token
from app.core.errors import AppError
from app.core.realtime import dumps, hub, presence_connect, presence_disconnect, presence_heartbeat, publish
from app.core.security import origin_allowed
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.chat.models import Conversation

log = logging.getLogger(__name__)
router = APIRouter()

MAX_FRAME = 64 * 1024


def _origin_allowed(ws: WebSocket) -> bool:
    return origin_allowed(ws.headers.get("origin"), ws.headers.get("host"))


async def _counterparts(user_id: uuid.UUID) -> list[uuid.UUID]:
    async with SessionLocal() as db:
        rows = (await db.execute(
            select(Conversation.lawyer_id, Conversation.client_id).where(
                or_(Conversation.lawyer_id == user_id, Conversation.client_id == user_id)
            )
        )).all()
    out = {a for a, _ in rows} | {b for _, b in rows}
    out.discard(user_id)
    return list(out)


async def _broadcast_presence(user_id: uuid.UUID, online: bool) -> None:
    try:
        targets = await _counterparts(user_id)
        await publish(targets, "presence.updated", {"user_id": str(user_id), "online": online})
        if not online:
            async with SessionLocal() as db:
                await db.execute(update(User).where(User.id == user_id).values(last_seen_at=now_utc()))
                await db.commit()
    except Exception:
        log.exception("presence broadcast failed")


@router.websocket("/ws")
async def websocket(ws: WebSocket) -> None:
    if not _origin_allowed(ws):
        await ws.close(code=4403)
        return
    await ws.accept()
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
        if first.get("type") != "auth" or not isinstance(first.get("token"), str):
            raise ValueError("auth required")
        async with SessionLocal() as db:
            principal = await principal_from_token(db, first["token"])
    except (asyncio.TimeoutError, ValueError, AppError, json.JSONDecodeError, WebSocketDisconnect):
        try:
            await ws.close(code=4401)
        except Exception:
            pass
        return

    from app.modules.calls.service import relay_signal
    from app.modules.chat.service import relay_typing

    user_id = str(principal.id)
    conn = hub.register(user_id, ws)
    conn.push(dumps({"type": "ready", "data": {"user_id": user_id}}))
    if await presence_connect(user_id, conn.id):
        asyncio.create_task(_broadcast_presence(principal.id, True))
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > MAX_FRAME:
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            kind = msg.get("type")
            if kind == "ping":
                await presence_heartbeat(user_id, conn.id)
                conn.push('{"type":"pong"}')
            elif kind == "call.signal":
                await relay_signal(user_id, msg)
            elif kind == "typing":
                await relay_typing(user_id, msg)
    except WebSocketDisconnect:
        pass
    except RuntimeError:
        # The writer task found the socket gone first and Starlette marked it closed, so the next
        # receive raises RuntimeError rather than WebSocketDisconnect. That is a normal disconnect.
        if ws.application_state == WebSocketState.CONNECTED and ws.client_state == WebSocketState.CONNECTED:
            log.exception("websocket error")
    except Exception:
        log.exception("websocket error")
    finally:
        hub.unregister(conn)
        if await presence_disconnect(user_id, conn.id):
            asyncio.create_task(_broadcast_presence(principal.id, False))
