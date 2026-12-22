"""Live voice for calls answered by the assistant: the caller simply talks, as on a phone call.

The browser streams microphone audio (16 kHz mono, 16-bit PCM) over a WebSocket. The server:

1. finds where each utterance starts and ends with an adaptive energy gate (no button to press),
2. transcribes while the caller is still talking (live captions) and again, more carefully, when they stop,
3. runs the assistant on the final words (the same agent as typed calls: bookings, case facts, escalation), and
4. speaks the reply sentence by sentence, so playback begins before the whole answer is synthesised.

If the caller talks over the reply, playback stops at once and the assistant listens (barge-in).
Typed lines are accepted too, for noisy places or when speech isn't recognised.

Protocol (JSON text frames unless noted)
  client -> server: {"type": "auth", "token"} (first frame), binary PCM16 frames, {"type": "start"} (greeting),
                    {"type": "text", "text"}, {"type": "flush"} (done speaking), {"type": "playback", "playing"},
                    {"type": "interrupt"}, {"type": "discard"} (switch to typing), {"type": "ping"}
  server -> client: ready, speech {on}, partial {text, utt}, final {text, utt, language}, status {state},
                    reply {text, gen, end_call}, audio {gen, seq, data (base64 WAV or null), text, last},
                    interrupt, ended, error {message}
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
import uuid
from collections import deque
from typing import Any

import numpy as np
from fastapi import WebSocket, WebSocketDisconnect

from app.core.database import SessionLocal, commit
from app.core.deps import principal_for_user_id, principal_from_token
from app.core.errors import AppError
from app.core.ratelimit import hit
from app.core.security import origin_allowed
from app.modules.calls import service
from app.modules.voice import service as voice

log = logging.getLogger(__name__)

RATE = 16000
WINDOW = 320                 # 20 ms analysis windows
WINDOW_MS = 20
PRE_ROLL = 15                # keep 300 ms before the detected start so first syllables aren't clipped
START_WINDOWS = 4            # 80 ms above the gate starts an utterance
BARGE_IN_WINDOWS = 12        # 240 ms of speech over the reply interrupts it
END_SILENCE_MS = 750         # pause that ends an utterance
MIN_SPEECH_MS = 300          # shorter blips (clicks, coughs) are ignored
MAX_UTTERANCE_S = 25
PARTIAL_EVERY_S = 1.0
MAX_FRAME = 64 * 1024
_SENTENCE_RE = re.compile(r"(?<=[.!?।])\s+")
_ABBREV_END = re.compile(
    r"(?:^|[\s(])(?:adv|mr|mrs|ms|dr|smt|shri|sri|st|no|nos|v|vs|ltd|pvt|co|hon|sec|art|ch|cl|para|j|jj|i\.e|e\.g|etc)\.$",
    re.IGNORECASE,
)


class SpeechGate:
    """Utterance detection on a stream of samples, with an adaptive noise floor and hysteresis."""

    def __init__(self) -> None:
        self.floor = 0.006
        self.active = False
        self.loud_run = 0
        self.voiced = 0
        self.silence = 0
        self.barged = False
        self.pre: deque[np.ndarray] = deque(maxlen=PRE_ROLL)
        self.buf: list[np.ndarray] = []
        self.rem = np.zeros(0, dtype=np.float32)

    def threshold(self, strict: bool) -> float:
        # While the reply is playing, only clear speech counts (residual echo must not interrupt).
        return max(0.035, self.floor * 6.0) if strict else max(0.012, self.floor * 3.0)

    def feed(self, samples: np.ndarray, strict: bool) -> list[tuple[str, np.ndarray | None]]:
        events: list[tuple[str, np.ndarray | None]] = []
        data = np.concatenate([self.rem, samples]) if len(self.rem) else samples
        n = len(data) // WINDOW
        self.rem = data[n * WINDOW:]
        for i in range(n):
            w = data[i * WINDOW:(i + 1) * WINDOW]
            rms = float(np.sqrt(np.mean(w * w)) + 1e-9)
            thr = self.threshold(strict)
            if not self.active:
                self.pre.append(w)
                if rms > thr:
                    self.loud_run += 1
                else:
                    self.loud_run = 0
                    self.floor = min(max(0.95 * self.floor + 0.05 * min(rms, 0.05), 0.002), 0.05)
                if self.loud_run >= START_WINDOWS:
                    self.active, self.buf = True, list(self.pre)
                    self.voiced, self.silence, self.loud_run, self.barged = START_WINDOWS, 0, 0, False
                    events.append(("start", None))
                continue
            self.buf.append(w)
            if rms > thr * 0.7:  # hysteresis: softer syllables keep the utterance open
                self.silence = 0
                if rms > thr:
                    self.voiced += 1
                    if not self.barged and self.voiced >= BARGE_IN_WINDOWS:
                        self.barged = True
                        events.append(("voiced", None))
            else:
                self.silence += 1
            if self.silence * WINDOW_MS >= END_SILENCE_MS or len(self.buf) * WINDOW >= MAX_UTTERANCE_S * RATE:
                events.append(("end", self._finish()))
        return events

    def _finish(self) -> np.ndarray | None:
        audio = np.concatenate(self.buf) if self.buf else None
        keep_tail = max(0, self.silence - 10) * WINDOW  # drop trailing silence beyond 200 ms
        ok = self.voiced * WINDOW_MS >= MIN_SPEECH_MS
        self.active, self.buf, self.silence, self.voiced = False, [], 0, 0
        self.pre.clear()
        if audio is None or not ok:
            return None
        return audio[: max(len(audio) - keep_tail, WINDOW)]

    def force_end(self) -> np.ndarray | None:
        if not self.active:
            return None
        return self._finish()

    def snapshot(self) -> np.ndarray | None:
        return np.concatenate(self.buf) if self.active and self.buf else None


def _split_sentences(text: str) -> list[str]:
    """Sentence split that doesn't break after titles and short forms ("Adv. Karthik", "Ravi v. Suresh")."""
    parts = [s.strip() for s in _SENTENCE_RE.split(re.sub(r"\s+", " ", text or "").strip()) if s.strip()]
    out: list[str] = []
    for part in parts:
        if out and _ABBREV_END.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def speech_chunks(text: str) -> list[str]:
    """Sentences grouped into chunks of a comfortable length; the first is short so audio starts quickly."""
    sentences = _split_sentences(text)
    chunks: list[str] = []
    for s in sentences:
        limit = 90 if not chunks else 260
        if chunks and len(chunks[-1]) + len(s) < limit and len(chunks) > 0 and len(chunks[-1]) < 40:
            chunks[-1] = f"{chunks[-1]} {s}"
        else:
            chunks.append(s)
    return chunks or ([text.strip()] if (text or "").strip() else [])


class LiveCall:
    def __init__(self, ws: WebSocket, user_id: uuid.UUID, call_id: uuid.UUID) -> None:
        self.ws = ws
        self.user_id = user_id
        self.call_id = call_id
        self.gate = SpeechGate()
        self.turns: asyncio.Queue[tuple[str, Any, int]] = asyncio.Queue()
        self.send_lock = asyncio.Lock()
        self.closed = False
        self.playing = False      # the browser is playing the assistant's voice
        self.sending = False      # we are still producing speech for the current reply
        self.reply_gen = 0
        self.utt = 0
        self.greeted = False
        self.final_running = False
        self.language_hint: str | None = None
        self.last_partial = 0.0
        self.tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------ plumbing
    async def send(self, obj: dict[str, Any]) -> None:
        if self.closed:
            return
        async with self.send_lock:
            try:
                await self.ws.send_text(json.dumps(obj, ensure_ascii=False))
            except Exception:
                self.closed = True

    def spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def receive_loop(self) -> None:
        while not self.closed:
            msg = await self.ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            data = msg.get("bytes")
            if data is not None:
                await self.on_audio(data)
                continue
            text = msg.get("text")
            if not text or len(text) > MAX_FRAME:
                continue
            try:
                ctl = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(ctl, dict):
                await self.on_control(ctl)

    # ------------------------------------------------------------ input
    async def on_control(self, ctl: dict[str, Any]) -> None:
        kind = ctl.get("type")
        if kind == "start" and not self.greeted:
            self.greeted = True
            self.spawn(self.greet())
        elif kind == "text":
            said = str(ctl.get("text") or "").strip()[:1000]
            if said:
                await self.stop_speaking()
                self.turns.put_nowait(("text", said, self.utt))
        elif kind == "discard":
            # Drop unfinished speech and any partial result still being transcribed.
            self.utt += 1
            self.gate = SpeechGate()
        elif kind == "flush":
            audio = self.gate.force_end()
            await self.send({"type": "speech", "on": False})
            if audio is not None:
                self.turns.put_nowait(("audio", audio, self.utt))
        elif kind == "playback":
            self.playing = bool(ctl.get("playing"))
        elif kind == "interrupt":
            await self.stop_speaking(notify=False)
        elif kind == "ping":
            await self.send({"type": "pong"})

    async def on_audio(self, data: bytes) -> None:
        if len(data) > MAX_FRAME or len(data) % 2:
            return
        samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        for event, audio in self.gate.feed(samples, strict=self.playing or self.sending):
            if event == "start":
                self.utt += 1
                await self.send({"type": "speech", "on": True, "utt": self.utt})
            elif event == "voiced":
                if self.playing or self.sending:
                    await self.stop_speaking()
            else:
                await self.send({"type": "speech", "on": False, "utt": self.utt})
                if audio is None:
                    await self.send({"type": "final", "text": "", "utt": self.utt})
                else:
                    self.turns.put_nowait(("audio", audio, self.utt))
        if self.gate.active and not self.final_running and time.monotonic() - self.last_partial >= PARTIAL_EVERY_S:
            snap = self.gate.snapshot()
            if snap is not None and len(snap) >= RATE * 0.7:
                self.last_partial = time.monotonic()
                self.spawn(self.partial(snap, self.utt))

    async def stop_speaking(self, notify: bool = True) -> None:
        """Barge-in: drop the rest of the current reply and tell the browser to stop playing."""
        if self.playing or self.sending:
            self.reply_gen += 1
            self.sending = False
            if notify:
                await self.send({"type": "interrupt"})
        self.playing = False

    async def partial(self, audio: np.ndarray, utt: int) -> None:
        try:
            r = await voice.transcribe_samples(audio, self.language_hint, final=False)
        except voice.VoiceUnavailable:
            return
        if utt == self.utt and self.gate.active and r["text"]:
            await self.send({"type": "partial", "text": r["text"], "utt": utt})

    # ------------------------------------------------------------ turns
    async def turn_loop(self) -> None:
        while not self.closed:
            try:
                await self._next_turn()
            except asyncio.CancelledError:
                raise
            except Exception:
                self.final_running = False
                log.exception("live call turn loop error")
                await self.send({"type": "error", "message": "Sorry, something went wrong. Please say that again."})
                await self.send({"type": "status", "state": "listening"})

    async def _next_turn(self) -> None:
        pending = [await self.turns.get()]
        while not self.turns.empty():  # the caller kept talking: answer everything together
            pending.append(self.turns.get_nowait())
        texts: list[str] = []
        language = None
        for kind, payload, utt in pending:
            if kind == "text":
                texts.append(payload)
                continue
            self.final_running = True
            await self.send({"type": "status", "state": "transcribing"})
            try:
                r = await voice.transcribe_samples(payload, None, final=True)
            except voice.VoiceUnavailable:
                await self.send({"type": "final", "text": "", "utt": utt})
                await self.send({"type": "error", "message": "Speech isn't available right now. You can type instead."})
                continue
            finally:
                self.final_running = False
            await self.send({"type": "final", "text": r["text"], "utt": utt, "language": r["language"]})
            if r["text"]:
                texts.append(r["text"])
                language = r["language"]
                if r.get("probability", 0) >= 0.8:
                    self.language_hint = r["language"]
        said = " ".join(texts).strip()
        if not said:
            await self.send({"type": "status", "state": "listening"})
            return
        await self.respond(said, language)

    async def _with_principal(self, fn):
        async with SessionLocal() as db:
            principal = await principal_for_user_id(db, self.user_id)
            result = await fn(db, principal)
            await commit(db)
            return result

    async def greet(self) -> None:
        try:
            r = await self._with_principal(
                lambda db, p: service.assistant_start(db, p, self.call_id, speak=False))
        except AppError as exc:
            await self.send({"type": "ended" if exc.code == "call_over" else "error", "message": exc.message})
            return
        except Exception:
            log.exception("live call greeting failed")
            await self.send({"type": "error", "message": "Couldn't connect to the assistant. Please call again."})
            return
        await self.speak(r["reply"], r["language"])

    async def respond(self, said: str, language: str | None) -> None:
        await self.send({"type": "status", "state": "thinking"})
        try:
            r = await self._with_principal(
                lambda db, p: service.assistant_live_turn(db, p, self.call_id, said=said, language=language))
        except AppError as exc:
            if exc.code == "call_over":
                await self.send({"type": "ended"})
                self.closed = True
            else:
                await self.send({"type": "error", "message": exc.message})
            return
        except Exception:
            log.exception("live call turn failed")
            await self.send({"type": "error", "message": "Sorry, something went wrong. Please say that again."})
            return
        await self.speak(r["reply"], r["language"], end_call=r["end_call"])

    async def speak(self, text: str, language: str | None, *, end_call: bool = False) -> None:
        self.reply_gen += 1
        gen = self.reply_gen
        await self.send({"type": "reply", "text": text, "language": language, "gen": gen, "end_call": end_call})
        chunks = speech_chunks(text)
        self.sending = True
        try:
            for i, chunk in enumerate(chunks):
                if gen != self.reply_gen or self.closed:
                    break
                try:
                    audio, _ = await voice.synthesize(chunk, language)
                    data = base64.b64encode(audio).decode()
                except voice.VoiceUnavailable:
                    data = None  # the browser reads it with its own voice
                if gen != self.reply_gen:
                    break
                await self.send({"type": "audio", "gen": gen, "seq": i, "data": data, "text": chunk,
                                 "language": language, "last": i == len(chunks) - 1})
        finally:
            if gen == self.reply_gen:
                self.sending = False
        if end_call:
            await self.send({"type": "ended"})
            self.closed = True
        else:
            await self.send({"type": "status", "state": "listening"})


async def _refuse(ws: WebSocket, code: int, message: str) -> None:
    try:
        await ws.send_text(json.dumps({"type": "error", "message": message}))
        await ws.close(code=code)
    except Exception:
        pass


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
            if principal.id != call.client_id or call.handled_by != "assistant":
                raise AppError(403, "forbidden", "This call isn't with the assistant.")
            if call.status != "active":
                raise AppError(409, "call_over", "This call has ended.")
        await hit(f"call-live:{principal.id}", 20, 600)
    except AppError as exc:
        await _refuse(ws, 4409 if exc.code == "call_over" else 4403 if exc.status_code == 403 else 4429
                      if exc.status_code == 429 else 4401, exc.message)
        return
    except (asyncio.TimeoutError, ValueError, json.JSONDecodeError, WebSocketDisconnect, RuntimeError):
        await _refuse(ws, 4401, "Please sign in again.")
        return

    live = LiveCall(ws, principal.id, call_id)
    await live.send({"type": "ready", "sample_rate": RATE})
    worker = asyncio.create_task(live.turn_loop())
    try:
        await live.receive_loop()
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        log.exception("live call error")
    finally:
        live.closed = True
        worker.cancel()
        for task in list(live.tasks):
            task.cancel()
        try:
            await ws.close()
        except Exception:
            pass
