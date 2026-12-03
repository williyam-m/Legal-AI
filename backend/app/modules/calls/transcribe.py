"""Live transcription of person-to-person calls (voice and video).

Call media stays peer-to-peer. Each participant's browser additionally streams *its own* microphone
(16 kHz mono PCM16) over this socket, so every line is attributed to the right speaker without any
diarisation. Each finished utterance is transcribed, appended to the call's transcript, and pushed to
both parties as a live caption. When the call ends the transcript is summarised and saved to the case
memory (see service.summarize).

Protocol: client -> server {"type": "auth", "token"} then binary PCM16 frames ({"type": "flush"} ends the
current utterance); server -> client {"type": "ready"}, {"type": "line", ...}, {"type": "error", "message"}.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import timedelta

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect

from app.core.database import SessionLocal, commit
from app.core.deps import principal_from_token
from app.core.errors import AppError
from app.core.ratelimit import hit
from app.core.realtime import publish
from app.core.security import origin_allowed
from app.core.text import display_name
from app.core.timeutil import now_utc
from app.modules.calls import service
from app.modules.calls.live import MAX_FRAME, SpeechGate
from app.modules.calls.models import Call
from app.modules.memory import service as memory
from app.modules.voice import service as voice

log = logging.getLogger(__name__)
LATE_SECONDS = 60  # lines still arriving just after hang-up are kept


async def _append(call_id: uuid.UUID, speaker_id: uuid.UUID, role: str, name: str, text: str, language: str | None) -> dict | None:
    async with SessionLocal() as db:
        call = await db.get(Call, call_id, with_for_update=True)
        if call is None:
            return None
        late = call.ended_at is not None and now_utc() - call.ended_at > timedelta(seconds=LATE_SECONDS)
        if call.status not in ("active", "ended") or late:
            return None
        line = {"role": role, "name": name, "speaker_id": str(speaker_id), "text": text,
                "language": language, "at": now_utc().isoformat()}
        call.transcript = [*(call.transcript or []), line][-service.MAX_HUMAN_LINES:]
        if call.status == "ended" and call.summary:
            memory.index_after_commit(db, "call", call.id)  # summarised already: keep memory complete
        await commit(db)
        return {"call_id": str(call.id), "parties": [call.lawyer_id, call.client_id], **line}


async def handle(ws: WebSocket, call_id: uuid.UUID) -> None:
    if not origin_allowed(ws.headers.get("origin"), ws.headers.get("host")):
        await ws.close(code=4403)
        return
    await ws.accept()
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
        if not isinstance(first, dict) or first.get("type") != "auth" or not isinstance(first.get("token"), str):
            raise ValueError("auth required")
        async with SessionLocal() as db:
            principal = await principal_from_token(db, first["token"])
            call = await service.get_call_for(db, principal, call_id)
            if call.handled_by != "human":
                raise AppError(403, "forbidden", "Only calls between people are transcribed here.")
            if call.status not in ("ringing", "active"):
                raise AppError(409, "call_over", "This call has ended.")
            if not await service.transcription_on(db, call):
                raise AppError(403, "transcripts_off", "Transcripts are turned off for this practice.")
            role = "client" if principal.id == call.client_id else ("staff" if principal.user.role == "staff" else "lawyer")
            name = display_name(principal.user.full_name, principal.user.role)
            speaker_id = principal.id
        await hit(f"call-transcribe:{principal.id}", 30, 600)
    except AppError as exc:
        try:
            await ws.send_text(json.dumps({"type": "error", "message": exc.message}))
            await ws.close(code=4409 if exc.code == "call_over" else 4403 if exc.status_code == 403 else 4429
                           if exc.status_code == 429 else 4401)
        except Exception:
            pass
        return
    except (asyncio.TimeoutError, ValueError, json.JSONDecodeError, WebSocketDisconnect, RuntimeError):
        try:
            await ws.close(code=4401)
        except Exception:
            pass
        return

    gate = SpeechGate()
    queue: asyncio.Queue[np.ndarray | None] = asyncio.Queue()
    hint: dict[str, str | None] = {"language": None}

    async def worker() -> None:
        while True:
            audio = await queue.get()
            if audio is None:
                return
            try:
                r = await voice.transcribe_samples(audio, hint["language"], final=True)
            except voice.VoiceUnavailable:
                continue
            text = (r.get("text") or "").strip()
            if not text:
                continue
            if r.get("probability", 0) >= 0.8:
                hint["language"] = r.get("language")
            try:
                line = await _append(call_id, speaker_id, role, name, text, r.get("language"))
            except Exception:
                log.exception("could not save a transcript line")
                continue
            if line is None:
                continue
            parties = line.pop("parties")
            await publish(parties, "call.caption", line)

    await ws.send_text(json.dumps({"type": "ready", "sample_rate": 16000}))
    task = asyncio.create_task(worker())
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            data = msg.get("bytes")
            if data is not None:
                if len(data) > MAX_FRAME or len(data) % 2:
                    continue
                samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
                for event, audio in gate.feed(samples, strict=False):
                    if event == "end" and audio is not None:
                        queue.put_nowait(audio)
                continue
            text = msg.get("text") or ""
            if '"flush"' in text:
                audio = gate.force_end()
                if audio is not None:
                    queue.put_nowait(audio)
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        log.exception("call transcription socket error")
    finally:
        audio = gate.force_end()
        if audio is not None:
            queue.put_nowait(audio)
        queue.put_nowait(None)
        try:
            await asyncio.wait_for(task, timeout=45)  # finish the last lines after hang-up
        except (asyncio.TimeoutError, asyncio.CancelledError):
            task.cancel()
        try:
            await ws.close()
        except Exception:
            pass
