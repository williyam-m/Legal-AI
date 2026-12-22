"""Voice and video calls between the practice (lawyers and support staff) and clients.

* Human calls are peer-to-peer WebRTC (audio, or video with screen sharing). This module only signals (offer/answer/ICE relayed over the
  live socket) and hands out STUN/TURN servers; media never touches the server unless the browser
  falls back to the TURN relay.
* When the lawyer is away, or doesn't pick up within their ring time, the lawyer's assistant takes
  the call: the client speaks, speech is transcribed, the assistant answers and the reply is spoken.
* The outbound assistant also calls clients (hearing / appointment reminders).
* Human calls are transcribed live (each browser streams its own microphone to calls/transcribe.py). When a
  call ends, the transcript is summarised and saved to the case memory and the case timeline.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.errors import AppError, bad_request, forbidden, not_found
from app.core.jobs import enqueue_after_commit
from app.core.realtime import is_online, publish, publish_after_commit
from app.core.redis import get_redis
from app.core.text import clip, display_name, first_name, initials
from app.core.timeutil import now_utc
from app.modules.assistant import agent, planner
from app.modules.assistant import when as when_mod
from app.modules.assistant.config import AssistantConfig
from app.modules.assistant.models import Outreach
from app.modules.assistant.service import get_config, log_action
from app.modules.auth.models import User
from app.modules.calls.models import Call
from app.modules.cases.models import Hearing
from app.modules.chat.models import Conversation
from app.modules.chat.service import get_conversation_for, get_or_create_conversation, other_party, post_message
from app.modules.lawyers.models import LawyerProfile
from app.modules.memory import service as memory
from app.modules.notifications.service import notify
from app.modules.voice import service as voice

log = logging.getLogger(__name__)

LIVE = ("ringing", "active")
MAX_TURNS = 40
MAX_HUMAN_LINES = 400
MEDIA = ("audio", "video")
CONFIRM_KINDS = ("hearing_reminder", "appointment_reminder")
SUMMARY_PROMPT = (
    "Summarise this phone call between a client and an Indian law office in 2-3 short sentences for the "
    "lawyer: what the client wanted, what was agreed or done, and anything the lawyer must follow up. "
    "Plain English, no preamble."
)
HUMAN_SUMMARY_PROMPT = (
    "Summarise this call between a client and their Indian law office for the case file, in 3-5 short bullet "
    "points: what was discussed, decisions or advice given, documents or dates mentioned, and follow-ups "
    "(who does what). Plain English, no preamble. Use only the transcript: attribute a statement only to "
    "the person shown saying it, and never add advice or answers that nobody gave."
)


# ---------------------------------------------------------------- ICE / TURN
def _static_turn(user_id: uuid.UUID) -> dict[str, Any] | None:
    urls = settings.turn_url_list
    if not urls:
        return None
    if settings.turn_username and settings.turn_credential:
        return {"urls": urls, "username": settings.turn_username, "credential": settings.turn_credential}
    if settings.turn_static_auth_secret:
        # TURN REST credentials: short-lived username "<expiry>:<id>", HMAC-SHA1 of it as the password.
        username = f"{int(time.time()) + settings.turn_ttl_seconds}:{user_id.hex[:12]}"
        digest = hmac.new(settings.turn_static_auth_secret.encode(), username.encode(), hashlib.sha1).digest()
        return {"urls": urls, "username": username, "credential": base64.b64encode(digest).decode()}
    return None


async def _metered_servers() -> list[dict[str, Any]] | None:
    if not (settings.metered_domain and settings.metered_api_key):
        return None
    redis = get_redis()
    cached = await redis.get("ice:metered")
    if cached:
        return json.loads(cached)
    url = f"https://{settings.metered_domain}/api/v1/turn/credentials"
    try:
        async with httpx.AsyncClient(timeout=8) as http:
            resp = await http.get(url, params={"apiKey": settings.metered_api_key})
        resp.raise_for_status()
        servers = resp.json()
    except (httpx.HTTPError, ValueError):
        log.warning("could not fetch relay credentials")
        return None
    if isinstance(servers, list) and servers:
        await redis.set("ice:metered", json.dumps(servers), ex=3600)
        return servers
    return None


async def ice_servers(user_id: uuid.UUID) -> dict[str, Any]:
    servers: list[dict[str, Any]] = []
    if settings.stun_url_list:
        servers.append({"urls": settings.stun_url_list})
    metered = await _metered_servers()
    if metered:
        servers.extend(metered)
    else:
        turn = _static_turn(user_id)
        if turn:
            servers.append(turn)
    return {"ice_servers": servers, "ttl_seconds": settings.turn_ttl_seconds}


# ---------------------------------------------------------------- helpers
def _parties_key(call_id: uuid.UUID | str) -> str:
    return f"call:{call_id}:parties"


def _cache_parties(db: AsyncSession, call: Call) -> None:
    from app.core.database import after_commit

    async def _set() -> None:
        await get_redis().set(_parties_key(call.id), f"{call.lawyer_id},{call.client_id}", ex=4 * 3600)

    after_commit(db, _set)


def _drop_parties(db: AsyncSession, call: Call) -> None:
    from app.core.database import after_commit

    async def _del() -> None:
        await get_redis().delete(_parties_key(call.id))

    after_commit(db, _del)


async def _names(db: AsyncSession, call: Call) -> dict[uuid.UUID, User]:
    users = (await db.scalars(select(User).where(User.id.in_([call.lawyer_id, call.client_id])))).all()
    return {u.id: u for u in users}


def _person(user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {"id": user.id, "name": display_name(user.full_name, user.role), "initials": initials(user.full_name),
            "role": user.role}


def serialize(call: Call, viewer_id: uuid.UUID, people: dict[uuid.UUID, User], assistant_name: str | None = None) -> dict[str, Any]:
    other_id = call.client_id if viewer_id == call.lawyer_id else call.lawyer_id
    meta = call.meta or {}
    return {
        "id": call.id,
        "conversation_id": call.conversation_id,
        "direction": call.direction,
        "handled_by": call.handled_by,
        "media": call.media or "audio",
        "transcribe": bool(meta.get("transcribe")),
        "status": call.status,
        "incoming": call.caller_id != viewer_id,
        "caller_id": call.caller_id,
        "lawyer_id": call.lawyer_id,
        "client_id": call.client_id,
        "other": _person(people.get(other_id)),
        "assistant_name": assistant_name or meta.get("assistant_name"),
        "ring_seconds": meta.get("ring_seconds"),
        "assistant_fallback": bool(meta.get("fallback")),
        "purpose": meta.get("purpose"),
        "created_at": call.created_at,
        "answered_at": call.answered_at,
        "ended_at": call.ended_at,
        "duration_seconds": call.duration_seconds,
        "end_reason": call.end_reason,
        "summary": call.summary if viewer_id != call.client_id else None,
        "transcript": call.transcript or [],
    }


async def payload(db: AsyncSession, call: Call, viewer_id: uuid.UUID) -> dict[str, Any]:
    return serialize(call, viewer_id, await _names(db, call))


async def _push(db: AsyncSession, call: Call, event: str, to: list[uuid.UUID] | None = None) -> None:
    """Send each party its own view of the call once the transaction commits."""
    people = await _names(db, call)
    for uid in to or [call.lawyer_id, call.client_id]:
        publish_after_commit(db, [uid], event, serialize(call, uid, people))


async def _busy(db: AsyncSession, user_ids: list[uuid.UUID], exclude: uuid.UUID | None = None) -> bool:
    stmt = select(Call.id).where(
        Call.status.in_(LIVE),
        Call.created_at > now_utc() - timedelta(hours=3),
        or_(Call.lawyer_id.in_(user_ids), Call.client_id.in_(user_ids)),
    )
    if exclude is not None:
        stmt = stmt.where(Call.id != exclude)
    return (await db.scalar(stmt.limit(1))) is not None


async def get_call_for(db: AsyncSession, principal: Any, call_id: uuid.UUID, *, lock: bool = False) -> Call:
    call = await db.get(Call, call_id, with_for_update=lock)
    if call is None or principal.id not in (call.lawyer_id, call.client_id):
        raise not_found("Call")
    return call


def _assistant_should_answer(cfg: AssistantConfig, online: bool, availability: str | None) -> bool:
    if not (cfg.enabled and cfg.inbound_calls.enabled):
        return False
    return cfg.inbound_calls.mode == "always" or not online or availability in ("away", "busy")


async def transcription_on(db: AsyncSession, call: Call) -> bool:
    cfg = await get_config(db, call.lawyer_id)
    return cfg.call_transcripts.enabled


def _add_turn(call: Call, role: str, text: str) -> None:
    call.transcript = [*(call.transcript or []), {"role": role, "text": text, "at": now_utc().isoformat()}][-MAX_TURNS * 2:]


# ---------------------------------------------------------------- lifecycle
async def start_call(db: AsyncSession, principal: Any, conversation_id: uuid.UUID, media: str = "audio") -> Call:
    if media not in MEDIA:
        raise bad_request("Choose a voice or video call.")
    conv = await get_conversation_for(db, principal, conversation_id)
    callee_id = other_party(conv, principal.id)
    if await _busy(db, [principal.id]):
        raise AppError(409, "busy", "You're already on a call.")
    caller_is_client = principal.id == conv.client_id
    call = Call(
        tenant_id=conv.tenant_id, conversation_id=conv.id, lawyer_id=conv.lawyer_id, client_id=conv.client_id,
        caller_id=principal.id, direction="client_to_lawyer" if caller_is_client else "lawyer_to_client",
        handled_by="human", media=media, status="ringing", transcript=[], meta={},
    )
    callee = await db.get(User, callee_id)
    if caller_is_client:
        cfg = await get_config(db, conv.lawyer_id)
        online = await is_online(conv.lawyer_id)
        availability = await db.scalar(select(LawyerProfile.availability).where(LawyerProfile.user_id == conv.lawyer_id))
        fallback = cfg.enabled and cfg.inbound_calls.enabled
        call.meta = {
            "assistant_name": cfg.persona.name, "fallback": fallback,
            "ring_seconds": cfg.inbound_calls.ring_seconds if fallback else settings.call_ring_seconds,
            "transcribe": cfg.call_transcripts.enabled,
        }
        if _assistant_should_answer(cfg, online, availability) or await _busy(db, [callee_id]):
            if not fallback:
                raise AppError(409, "unavailable", f"{display_name(callee.full_name, callee.role)} can't take calls right "
                                                   "now. Send a message and they'll get back to you.")
            call.handled_by, call.status, call.answered_at, call.media = "assistant", "active", now_utc(), "audio"
    else:
        if not await is_online(callee_id):
            raise AppError(409, "offline", f"{callee.full_name} isn't online right now. Send a message, or ask your "
                                           "assistant to call them later.")
        if await _busy(db, [callee_id]):
            raise AppError(409, "busy", f"{callee.full_name} is on another call. Please try again shortly.")
        cfg = await get_config(db, conv.lawyer_id)
        call.meta = {"ring_seconds": settings.call_ring_seconds, "transcribe": cfg.call_transcripts.enabled}
    db.add(call)
    await db.flush()
    _cache_parties(db, call)
    if call.status == "ringing":
        await _push(db, call, "call.incoming", [callee_id])
        enqueue_after_commit(db, "call_ring_timeout", str(call.id),
                             defer_seconds=int(call.meta["ring_seconds"]) + 2, skip_when_eager=True)
    return call


async def start_outbound(db: AsyncSession, outreach: Outreach, cfg: AssistantConfig) -> Call:
    """The assistant rings a client (reminder call)."""
    conv = await get_or_create_conversation(db, outreach.tenant_id, outreach.lawyer_id, outreach.client_id)
    call = Call(
        tenant_id=outreach.tenant_id, conversation_id=conv.id, lawyer_id=outreach.lawyer_id,
        client_id=outreach.client_id, caller_id=None, direction="assistant_outbound", handled_by="assistant",
        status="ringing", outreach_id=outreach.id, transcript=[],
        meta={"assistant_name": cfg.persona.name, "ring_seconds": settings.call_ring_seconds,
              "purpose": outreach.kind},
    )
    db.add(call)
    await db.flush()
    _cache_parties(db, call)
    await _push(db, call, "call.incoming", [call.client_id])
    enqueue_after_commit(db, "call_ring_timeout", str(call.id), defer_seconds=settings.call_ring_seconds + 2,
                         skip_when_eager=True)
    return call


async def accept(db: AsyncSession, principal: Any, call_id: uuid.UUID) -> Call:
    call = await get_call_for(db, principal, call_id, lock=True)
    if call.caller_id == principal.id:
        raise bad_request("You can't answer your own call.")
    if call.status != "ringing":
        raise AppError(409, "call_over", "This call has already ended.")
    call.status, call.answered_at = "active", now_utc()
    await db.flush()
    await _push(db, call, "call.accepted")
    return call


async def _to_assistant(db: AsyncSession, call: Call, reason: str) -> None:
    """The lawyer didn't pick up (or declined): the assistant takes the client's call."""
    call.handled_by, call.status, call.answered_at, call.media = "assistant", "active", now_utc(), "audio"
    call.meta = {**(call.meta or {}), "fallback_reason": reason}
    await db.flush()
    client = await db.get(User, call.client_id)
    await notify(db, call.lawyer_id, kind="call.missed", title=f"Missed call from {client.full_name}",
                 body=f"{call.meta.get('assistant_name', 'Your assistant')} is taking the call.",
                 link="/lawyer/calls", tenant_id=call.tenant_id)
    await _push(db, call, "call.assistant", [call.client_id])
    await _push(db, call, "call.ended", [call.lawyer_id])


async def decline(db: AsyncSession, principal: Any, call_id: uuid.UUID) -> Call:
    call = await get_call_for(db, principal, call_id, lock=True)
    if call.status != "ringing" or call.caller_id == principal.id:
        raise AppError(409, "call_over", "This call has already ended.")
    if call.direction == "client_to_lawyer" and (call.meta or {}).get("fallback"):
        await _to_assistant(db, call, "declined")
        return call
    await finish(db, call, "declined", "declined")
    return call


async def handoff(db: AsyncSession, principal: Any, call_id: uuid.UUID) -> Call:
    """Caller asks for the assistant after waiting (same as the ring timeout, but immediate)."""
    call = await get_call_for(db, principal, call_id, lock=True)
    if principal.id != call.client_id or call.direction != "client_to_lawyer":
        raise forbidden()
    if call.status == "ringing" and (call.meta or {}).get("fallback"):
        await _to_assistant(db, call, "no_answer")
    return call


async def end(db: AsyncSession, principal: Any, call_id: uuid.UUID, reason: str = "hangup") -> Call:
    call = await get_call_for(db, principal, call_id, lock=True)
    if call.status not in LIVE:
        return call
    if call.status == "ringing":
        if call.caller_id == principal.id:
            await finish(db, call, "missed", "caller_cancelled")
        else:
            await finish(db, call, "declined", "declined")
        return call
    await finish(db, call, "ended", reason)
    return call


async def ring_timeout(db: AsyncSession, call_id: uuid.UUID) -> None:
    call = await db.get(Call, call_id, with_for_update=True)
    if call is None or call.status != "ringing":
        return
    if call.direction == "client_to_lawyer" and (call.meta or {}).get("fallback"):
        await _to_assistant(db, call, "no_answer")
        return
    await finish(db, call, "no_answer" if call.direction == "assistant_outbound" else "missed", "no_answer")


async def finish(db: AsyncSession, call: Call, status: str, reason: str) -> None:
    now = now_utc()
    call.status, call.end_reason, call.ended_at = status, reason, now
    if call.answered_at:
        call.duration_seconds = max(0, int((now - call.answered_at).total_seconds()))
    await db.flush()
    _drop_parties(db, call)
    await _push(db, call, "call.ended")
    await _post_call_message(db, call)
    if call.outreach_id:
        from app.modules.assistant.outbound import call_finished

        await call_finished(db, call)
    if status == "missed" and call.direction != "assistant_outbound" and call.caller_id:
        caller = await db.get(User, call.caller_id)
        callee_id = call.client_id if call.caller_id == call.lawyer_id else call.lawyer_id
        await notify(db, callee_id, kind="call.missed", title=f"Missed call from {display_name(caller.full_name, caller.role)}",
                     link="/lawyer/calls" if callee_id == call.lawyer_id else "/client/messages",
                     tenant_id=call.tenant_id)
    if call.handled_by == "assistant" and len(call.transcript or []) > 1:
        enqueue_after_commit(db, "summarize_call", str(call.id))
    elif call.handled_by == "human" and status == "ended" and (call.meta or {}).get("transcribe"):
        # Give the last spoken lines a moment to arrive from both browsers.
        enqueue_after_commit(db, "summarize_call", str(call.id), defer_seconds=settings.call_summary_delay_seconds)


def _minutes(seconds: int | None) -> str:
    if not seconds:
        return "under a minute"
    m, s = divmod(seconds, 60)
    return f"{m} min {s:02d} sec" if m else f"{s} sec"


async def _post_call_message(db: AsyncSession, call: Call) -> None:
    if call.conversation_id is None:
        return
    conv = await db.get(Conversation, call.conversation_id)
    if conv is None:
        return
    name = (call.meta or {}).get("assistant_name") or "Assistant"
    if call.status == "ended":
        kind = "Video call" if call.media == "video" else "Voice call"
        label = (f"Call answered by {name} · {_minutes(call.duration_seconds)}" if call.handled_by == "assistant"
                 and call.direction != "assistant_outbound" else
                 f"Reminder call from {name} · {_minutes(call.duration_seconds)}" if call.direction == "assistant_outbound"
                 else f"{kind} · {_minutes(call.duration_seconds)}")
    elif call.direction == "assistant_outbound":
        label = f"Missed reminder call from {name}"
    elif call.status == "declined":
        label = "Call declined"
    else:
        label = "Missed call"
    await post_message(
        db, conv, sender=None, sender_type="system", kind="call", body=label, call_id=call.id,
        meta={"call_status": call.status, "call_seconds": call.duration_seconds, "handled_by": call.handled_by,
              "call_media": call.media},
    )


def _speaker(turn: dict[str, Any]) -> str:
    if turn.get("name"):
        return f"{turn['name']} ({'client' if turn.get('role') == 'client' else 'office'})"
    return "Client" if turn.get("role") == "client" else "Assistant"


async def summarize(db: AsyncSession, call_id: uuid.UUID) -> None:
    call = await db.get(Call, call_id)
    if call is None:
        return
    if call.handled_by == "human":
        await _save_human_call(db, call)
        return
    if not call.transcript:
        return
    lines = [f"{_speaker(t)}: {t.get('text', '')}" for t in call.transcript]
    text = "\n".join(lines)[-6000:]
    summary = await llm.complete([("system", SUMMARY_PROMPT), ("human", text)], temperature=0.2, max_tokens=180)
    if not summary:
        client_lines = [t.get("text", "") for t in call.transcript if t.get("role") == "client"]
        summary = "Client said: " + clip(" / ".join(client_lines), 400) if client_lines else "Short call, nothing noted."
    call.summary = clip(summary, 2000)
    await db.flush()
    await memory.index_source(db, "call", call.id)
    client = await db.get(User, call.client_id)
    action = "outbound_call" if call.direction == "assistant_outbound" else "answered_call"
    await log_action(
        db, tenant_id=call.tenant_id, lawyer_id=call.lawyer_id, channel="call", action=action,
        summary=f"{'Called' if action == 'outbound_call' else 'Answered a call from'} {client.full_name}: {clip(call.summary, 300)}",
        client_id=call.client_id, conversation_id=call.conversation_id, call_id=call.id,
    )


async def _save_human_call(db: AsyncSession, call: Call) -> None:
    """Summarise a person-to-person call and file the transcript in the case memory and timeline."""
    from app.modules.cases.models import Case
    from app.modules.cases.service import add_event

    transcript = call.transcript or []
    if not transcript:
        return
    text = "\n".join(f"{_speaker(t)}: {t.get('text', '')}" for t in transcript)[-9000:]
    summary = await llm.complete([("system", HUMAN_SUMMARY_PROMPT), ("human", text)], temperature=0.2, max_tokens=260)
    if not summary:
        client_lines = [t.get("text", "") for t in transcript if t.get("role") == "client"]
        summary = "Client said: " + clip(" / ".join(client_lines), 500) if client_lines else clip(
            " / ".join(t.get("text", "") for t in transcript), 500)
    call.summary = clip(summary, 2000)
    await db.flush()
    await memory.index_source(db, "call", call.id)
    conv = await db.get(Conversation, call.conversation_id) if call.conversation_id else None
    case = await db.get(Case, conv.case_id) if conv and conv.case_id else None
    if case is not None and not (call.meta or {}).get("filed"):
        kind = "Video call" if call.media == "video" else "Call"
        await add_event(
            db, case, "call_transcript", f"{kind} transcript saved ({_minutes(call.duration_seconds)})",
            detail=call.summary, visibility="internal", actor_type="system", ref_type="call", ref_id=call.id,
        )
        call.meta = {**(call.meta or {}), "filed": True}
    publish_after_commit(db, [call.lawyer_id], "call.summarized", {"id": str(call.id)})


# ---------------------------------------------------------------- assistant-handled calls
async def _speak(text: str, language: str | None) -> dict[str, Any]:
    try:
        audio, lang = await voice.synthesize(text, language)
    except voice.VoiceUnavailable:
        return {"audio": None, "audio_language": None}
    return {"audio": base64.b64encode(audio).decode(), "audio_language": lang}


async def _assistant_call(db: AsyncSession, principal: Any, call_id: uuid.UUID) -> tuple[Call, User, User, AssistantConfig]:
    call = await get_call_for(db, principal, call_id, lock=True)
    if principal.id != call.client_id or call.handled_by != "assistant":
        raise forbidden()
    if call.status != "active":
        raise AppError(409, "call_over", "This call has ended.")
    lawyer = await db.get(User, call.lawyer_id)
    return call, lawyer, principal.user, await get_config(db, call.lawyer_id)


async def _current_outreach(db: AsyncSession, call: Call) -> Outreach | None:
    if not call.outreach_id:
        return None
    row = await db.get(Outreach, call.outreach_id, with_for_update=True, populate_existing=True)
    if not row or row.status != "in_progress" or row.call_id != call.id or row.client_id != call.client_id:
        return None
    return row


async def _outbound_opening(db, call: Call, client: User, lawyer: User, cfg: AssistantConfig) -> str:
    # Read the encrypted reminder and the source again after ringing. No script in plain call metadata.
    outreach = await _current_outreach(db, call)
    script = await planner.compose_message(db, outreach) if outreach else None
    if not script:
        call.meta = {**call.meta, "awaiting_confirm": False}
        return "This reminder is no longer current. Please check the latest details in your case."
    confirm = outreach.kind in CONFIRM_KINDS
    if outreach.ref_type == "hearing":
        hearing = await db.get(Hearing, outreach.ref_id)
        confirm = bool(hearing and hearing.client_must_attend)
    outreach.message = script
    call.meta = {**call.meta, "awaiting_confirm": confirm}
    opener = (f"Hello {first_name(client.full_name)}, this is {cfg.persona.name} calling from "
              f"{display_name(lawyer.full_name, lawyer.role)}'s office.")
    question = "Will you be able to make it?" if confirm else "Do you have any questions?"
    return f"{opener} {script} {question}"


async def assistant_start(db: AsyncSession, principal: Any, call_id: uuid.UUID, *, speak: bool = True) -> dict[str, Any]:
    call, lawyer, client, cfg = await _assistant_call(db, principal, call_id)
    existing = [t for t in (call.transcript or []) if t.get("role") == "assistant"]
    if existing:
        reply = existing[-1]["text"]
        if call.direction == "assistant_outbound":
            outreach = await _current_outreach(db, call)
            if not outreach or await planner.compose_message(db, outreach) != outreach.message:
                reply = "This reminder is no longer current. Please check the latest details in your case."
    elif call.direction == "assistant_outbound":
        reply = await _outbound_opening(db, call, client, lawyer, cfg)
        _add_turn(call, "assistant", reply)
    else:
        reply = await agent.call_greeting(db, lawyer=lawyer, client=client, tenant_id=call.tenant_id, cfg=cfg,
                                          call_id=call.id, conversation_id=call.conversation_id)
        _add_turn(call, "assistant", reply)
    language = client.preferred_language or "en"
    reply, language = await agent.translate_text(reply, language) if not existing else (reply, language)
    await db.flush()
    result = {"reply": reply, "language": language, "end_call": False, "assistant_name": cfg.persona.name}
    if speak:
        result.update(await _speak(reply, language))
    return result


async def _confirm_reply(db: AsyncSession, call: Call, client: User, lawyer: User, cfg: AssistantConfig, text: str) -> str | None:
    """Outbound reminder: handle the client's yes/no to 'will you be able to make it?'."""
    if not (call.meta or {}).get("awaiting_confirm"):
        return None
    lawyer_name = display_name(lawyer.full_name, lawyer.role)
    outreach = await _current_outreach(db, call)
    if not outreach or await planner.compose_message(db, outreach) != outreach.message:
        call.meta = {**call.meta, "awaiting_confirm": False}
        return "This reminder has changed. Please check the latest details with your lawyer."
    if when_mod.is_yes(text):
        call.meta = {**call.meta, "awaiting_confirm": False, "confirmed": True}
        outreach.result = {**(outreach.result or {}), "confirmed": True}
        return f"Thank you, {first_name(client.full_name)}. I've noted that you'll be there. Is there anything else?"
    if when_mod.is_no(text):
        call.meta = {**call.meta, "awaiting_confirm": False, "confirmed": False}
        outreach.result = {**(outreach.result or {}), "confirmed": False}
        await notify(db, lawyer.id, kind="assistant.urgent", title=f"{client.full_name} can't make it",
                     body=clip(outreach.message, 200), link="/lawyer/calls",
                     tenant_id=call.tenant_id, priority="high")
        return (f"I understand. I'll let {lawyer_name} know right away so they can plan for it. "
                "Would you like to tell me the reason, or is there anything else?")
    return None


async def assistant_turn(
    db: AsyncSession, principal: Any, call_id: uuid.UUID, *, audio: bytes | None, text: str | None
) -> dict[str, Any]:
    call, lawyer, client, cfg = await _assistant_call(db, principal, call_id)
    said, language = (text or "").strip(), None
    if audio:
        try:
            heard = await voice.transcribe(audio, None)
        except voice.VoiceUnavailable:
            heard = {"text": "", "language": None}
        said, language = (heard.get("text") or "").strip(), heard.get("language")
    if not said:
        reply = "Sorry, I didn't catch that. Could you say it again?"
        return {"heard": "", "reply": reply, "language": "en", "end_call": False, **(await _speak(reply, "en"))}
    result = await _respond_turn(db, call, lawyer, client, cfg, said, language)
    return {**result, **(await _speak(result["reply"], result["language"]))}


async def assistant_live_turn(
    db: AsyncSession, principal: Any, call_id: uuid.UUID, *, said: str, language: str | None
) -> dict[str, Any]:
    """One turn of a live (streamed) call: speech was already transcribed; audio is produced by the caller."""
    call, lawyer, client, cfg = await _assistant_call(db, principal, call_id)
    said = (said or "").strip()
    if not said:
        raise bad_request("Say something, or type a reply.")
    return await _respond_turn(db, call, lawyer, client, cfg, said, language)


async def _respond_turn(
    db: AsyncSession, call: Call, lawyer: User, client: User, cfg: AssistantConfig, said: str, language: str | None
) -> dict[str, Any]:
    if len(call.transcript or []) >= MAX_TURNS * 2:
        reply = f"I've noted everything for {display_name(lawyer.full_name, lawyer.role)}. Thank you for calling, goodbye!"
        _add_turn(call, "client", said)
        _add_turn(call, "assistant", reply)
        await finish(db, call, "ended", "assistant_ended")
        return {"heard": said, "reply": reply, "language": "en", "end_call": True}

    _add_turn(call, "client", said)
    end_call = False
    reply = await _confirm_reply(db, call, client, lawyer, cfg, said)
    if reply is not None:
        reply_lang = "en"
        if client.preferred_language and client.preferred_language != "en":
            reply, reply_lang = await agent.translate_text(reply, client.preferred_language)
    else:
        history = [("client" if t["role"] == "client" else "assistant", t["text"]) for t in (call.transcript or [])[-9:-1]]
        hint = language if language and language != "en" else None
        turn = await agent.respond(
            db, lawyer=lawyer, client=client, tenant_id=call.tenant_id, cfg=cfg, text=said, channel="call",
            memo=(call.meta or {}).get("memo"), history=history, language=hint,
            conversation_id=call.conversation_id, call_id=call.id, away=True,
        )
        reply, reply_lang, end_call = turn.reply, turn.language, turn.end_call
        call.meta = {**(call.meta or {}), "memo": turn.memo}
    _add_turn(call, "assistant", reply)
    await db.flush()
    if end_call:
        await finish(db, call, "ended", "assistant_ended")
    return {"heard": said, "reply": reply, "language": reply_lang, "end_call": end_call}


# ---------------------------------------------------------------- history
async def history(db: AsyncSession, principal: Any, limit: int = 50) -> list[dict[str, Any]]:
    col = Call.lawyer_id if principal.is_lawyer else Call.client_id
    calls = (await db.scalars(select(Call).where(col == principal.id).order_by(Call.created_at.desc()).limit(limit))).all()
    ids = {c.lawyer_id for c in calls} | {c.client_id for c in calls}
    people = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_(ids)))).all()} if ids else {}
    return [serialize(c, principal.id, people) for c in calls]


# ---------------------------------------------------------------- signalling relay (WebSocket)
async def _parties(call_id: str) -> tuple[str, str] | None:
    try:
        cid = uuid.UUID(str(call_id))
    except ValueError:
        return None
    redis = get_redis()
    cached = await redis.get(_parties_key(cid))
    if cached:
        a, b = cached.split(",")
        return a, b
    async with SessionLocal() as db:
        row = (await db.execute(
            select(Call.lawyer_id, Call.client_id, Call.status).where(Call.id == cid)
        )).first()
    if not row or row[2] not in LIVE:
        return None
    await redis.set(_parties_key(cid), f"{row[0]},{row[1]}", ex=4 * 3600)
    return str(row[0]), str(row[1])


async def relay_signal(user_id: str, msg: dict[str, Any]) -> None:
    """Forward an SDP offer/answer or ICE candidate to the other party of a live call."""
    call_id = str(msg.get("call_id") or "")
    data = msg.get("data")
    if not isinstance(data, dict):
        return
    parties = await _parties(call_id)
    if not parties or user_id not in parties:
        return
    other = parties[1] if parties[0] == user_id else parties[0]
    await publish([other], "call.signal", {"call_id": call_id, "from": user_id, "data": data})
