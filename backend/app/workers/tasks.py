"""Background jobs. Each runs in its own transaction; failures are logged and never crash the worker."""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select

import app.models  # noqa: F401  (eager mode runs jobs without the worker module)
from app.core.database import session_scope
from app.core.timeutil import now_utc

log = logging.getLogger(__name__)


def _uuid(value: str) -> uuid.UUID:
    return uuid.UUID(str(value))


# ---------------------------------------------------------------- assistant
async def assistant_reply(ctx: dict[str, Any], conversation_id: str, message_id: str) -> None:
    from app.modules.assistant.inbound import reply_to_message

    async with session_scope() as db:
        await reply_to_message(db, _uuid(conversation_id), _uuid(message_id))


async def run_outreach(ctx: dict[str, Any], outreach_id: str) -> None:
    from app.modules.assistant.outbound import run

    async with session_scope() as db:
        await run(db, _uuid(outreach_id))


async def outreach_sweep(ctx: dict[str, Any]) -> None:
    from app.modules.assistant.outbound import sweep

    async with session_scope() as db:
        await sweep(db)


# ---------------------------------------------------------------- calls
async def call_ring_timeout(ctx: dict[str, Any], call_id: str) -> None:
    from app.modules.calls.service import ring_timeout

    async with session_scope() as db:
        await ring_timeout(db, _uuid(call_id))


async def summarize_call(ctx: dict[str, Any], call_id: str) -> None:
    from app.modules.calls.service import summarize

    async with session_scope() as db:
        await summarize(db, _uuid(call_id))


async def stale_calls(ctx: dict[str, Any]) -> None:
    """Close calls left open by closed browsers (no hang-up received)."""
    from app.modules.calls.models import Call
    from app.modules.calls.service import finish

    async with session_scope() as db:
        rows = (await db.scalars(
            select(Call).where(
                (Call.status == "ringing") & (Call.created_at < now_utc() - timedelta(minutes=3))
                # assistant calls are capped in length; an abandoned one (tab closed) is closed quickly
                | (Call.status == "active") & (Call.handled_by == "assistant")
                & (Call.created_at < now_utc() - timedelta(minutes=20))
                | (Call.status == "active") & (Call.created_at < now_utc() - timedelta(hours=3))
            ).with_for_update(skip_locked=True).limit(50)
        )).all()
        for call in rows:
            await finish(db, call, "ended" if call.status == "active" else "missed", "timeout")

    # A person-to-person call needs both browsers open. If either side has gone offline (tab closed
    # without the hang-up getting through), close the call so neither party is left "busy".
    from app.core.realtime import is_online

    async with session_scope() as db:
        rows = (await db.scalars(
            select(Call).where(
                Call.status.in_(("ringing", "active")), Call.handled_by == "human",
                Call.created_at < now_utc() - timedelta(minutes=1),
            ).with_for_update(skip_locked=True).limit(50)
        )).all()
        for call in rows:
            if await is_online(call.lawyer_id) and await is_online(call.client_id):
                continue
            await finish(db, call, "ended" if call.status == "active" else "missed", "disconnected")


# ---------------------------------------------------------------- chat / voice
async def transcribe_voice_message(ctx: dict[str, Any], message_id: str) -> None:
    from app.modules.assistant.inbound import transcribe_voice_message as run

    async with session_scope() as db:
        await run(db, _uuid(message_id))


# ---------------------------------------------------------------- documents & memory
async def process_document(ctx: dict[str, Any], document_id: str) -> None:
    from app.modules.documents.service import process

    async with session_scope() as db:
        await process(db, _uuid(document_id))


async def index_memory(ctx: dict[str, Any], source_type: str, source_id: str) -> None:
    from app.modules.memory.service import index_source

    async with session_scope() as db:
        await index_source(db, source_type, _uuid(source_id))


async def refresh_case_brief(ctx: dict[str, Any], case_id: str) -> None:
    from app.modules.memory.service import refresh_brief

    async with session_scope() as db:
        await refresh_brief(db, _uuid(case_id))


async def generate_draft(ctx: dict[str, Any], draft_id: str) -> None:
    from app.modules.studio.drafting import generate

    async with session_scope() as db:
        await generate(db, _uuid(draft_id))


async def run_analysis(ctx: dict[str, Any], analysis_id: str) -> None:
    from app.modules.studio.review import run

    async with session_scope() as db:
        await run(db, _uuid(analysis_id))


async def backfill_embeddings(ctx: dict[str, Any]) -> None:
    """Embed anything stored while the embedding model was unavailable."""
    from app.modules.knowledge.service import backfill_embeddings as knowledge_backfill
    from app.modules.memory.service import backfill_embeddings as memory_backfill

    async with session_scope() as db:
        await knowledge_backfill(db)
        await memory_backfill(db)


# ---------------------------------------------------------------- calendar
async def google_push_event(ctx: dict[str, Any], event_id: str) -> None:
    from app.modules.calendar.integrations import push_event

    async with session_scope() as db:
        await push_event(db, _uuid(event_id))


async def google_delete_event(ctx: dict[str, Any], owner_id: str, google_event_id: str) -> None:
    from app.modules.calendar.integrations import delete_remote

    async with session_scope() as db:
        await delete_remote(db, _uuid(owner_id), google_event_id)


async def google_initial_sync(ctx: dict[str, Any], user_id: str) -> None:
    """After connecting: copy upcoming events to Google, then import Google busy times."""
    from app.modules.calendar.integrations import pull_busy, push_event
    from app.modules.calendar.models import CalendarEvent

    uid = _uuid(user_id)
    async with session_scope() as db:
        ids = (await db.scalars(
            select(CalendarEvent.id).where(
                CalendarEvent.owner_id == uid, CalendarEvent.source != "google",
                CalendarEvent.status != "cancelled", CalendarEvent.starts_at > now_utc() - timedelta(days=1),
            ).limit(200)
        )).all()
    for event_id in ids:
        try:
            async with session_scope() as db:
                await push_event(db, event_id)
        except Exception:
            log.exception("google push failed")
    async with session_scope() as db:
        await pull_busy(db, uid)


async def google_pull_all(ctx: dict[str, Any]) -> None:
    from app.core.config import settings
    from app.modules.calendar.integrations import pull_busy
    from app.modules.calendar.models import CalendarConnection

    if not settings.google_enabled:
        return
    async with session_scope() as db:
        users = (await db.scalars(
            select(CalendarConnection.user_id).where(CalendarConnection.google_refresh_token_enc.is_not(None))
        )).all()
    for uid in users:
        try:
            async with session_scope() as db:
                await pull_busy(db, uid)
        except Exception:
            log.exception("google pull failed")


async def practice_sweep(ctx: dict[str, Any]) -> None:
    from app.modules.cases import contracts, court_records

    async with session_scope() as db:
        await contracts.renewal_alerts(db)
    await court_records.sweep()


TASKS = {
    fn.__name__: fn
    for fn in (
        assistant_reply, run_outreach, outreach_sweep, call_ring_timeout, summarize_call, stale_calls,
        transcribe_voice_message, process_document, index_memory, refresh_case_brief, backfill_embeddings,
        generate_draft, run_analysis, google_push_event, google_delete_event, google_initial_sync, google_pull_all,
    )
}
