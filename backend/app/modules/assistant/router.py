from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app.core.database import commit
from app.core.deps import DB, CurrentUser, LawyerUser
from app.core.errors import bad_request
from app.core.ratelimit import hit
from app.core.realtime import json_default
from app.core.timeutil import ensure_aware, now_utc
from app.modules.assistant import agent, copilot, outbound, planner, service
from app.modules.assistant.config import AssistantConfig
from app.modules.auth.models import User
from app.modules.engagements.models import Engagement
from app.modules.india.catalog import LANGUAGES

router = APIRouter(prefix="/assistant", tags=["assistant"])


class Preview(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    client_id: uuid.UUID | None = None
    channel: Literal["chat", "call"] = "chat"


class OutreachCreate(BaseModel):
    client_id: uuid.UUID
    case_id: uuid.UUID | None = None
    channel: Literal["call", "message"] = "message"
    message: str = Field(min_length=3, max_length=1500)
    scheduled_for: datetime | None = None

    @model_validator(mode="after")
    def _tz(self) -> "OutreachCreate":
        self.scheduled_for = ensure_aware(self.scheduled_for)
        return self


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    case_id: uuid.UUID | None = None
    history: list[tuple[Literal["user", "assistant"], str]] = Field(default_factory=list, max_length=12)
    language: str | None = Field(default=None, max_length=8)


# ---------------------------------------------------------------- settings
@router.get("/settings")
async def get_settings(principal: LawyerUser, db: DB) -> dict:
    return await service.settings_payload(db, principal.id)


@router.put("/settings")
async def put_settings(body: AssistantConfig, principal: LawyerUser, db: DB) -> dict:
    before = (await service.get_config(db, principal.id)).outbound.model_dump()
    await service.save_config(db, principal.id, principal.tenant_id, body)
    if body.outbound.model_dump() != before or not body.enabled:
        await planner.replan_all(db, principal.id)
    await commit(db)
    return await service.settings_payload(db, principal.id)


@router.post("/preview")
async def preview(body: Preview, principal: LawyerUser, db: DB) -> dict:
    """Try the assistant as a client would see it. Nothing is booked, sent or logged."""
    await hit(f"preview:{principal.id}", 30, 300)
    client = None
    if body.client_id:
        from app.modules.engagements.service import require_client_of_tenant

        client = await require_client_of_tenant(db, principal.tenant_id, body.client_id)
    if client is None:
        client_id = await db.scalar(
            select(Engagement.client_id).where(Engagement.tenant_id == principal.tenant_id, Engagement.status == "active")
            .order_by(Engagement.created_at.desc()).limit(1)
        )
        client = await db.get(User, client_id) if client_id else User(
            id=uuid.uuid4(), full_name="Sample Client", role="client", email="sample@example.com", password_hash="",
            preferred_language="en",
        )
    cfg = await service.get_config(db, principal.id)
    turn = await agent.respond(
        db, lawyer=principal.user, client=client, tenant_id=principal.tenant_id, cfg=cfg, text=body.message,
        channel=body.channel, away=True, dry_run=True,
    )
    as_client = client.full_name  # read before the rollback expires loaded objects
    await db.rollback()
    return {"reply": turn.reply, "intent": turn.intent, "language": turn.language, "as_client": as_client}


@router.get("/activity")
async def activity(principal: LawyerUser, db: DB, before: datetime | None = None,
                   limit: int = Query(default=50, ge=1, le=100)) -> list[dict]:
    return await service.activity(db, principal.id, before=ensure_aware(before), limit=limit)


# ---------------------------------------------------------------- outbound
@router.get("/outreach")
async def outreach(principal: LawyerUser, db: DB, scope: Literal["upcoming", "past"] = "upcoming") -> list[dict]:
    return await outbound.list_for_lawyer(db, principal.id, scope=scope)


@router.post("/outreach", status_code=201)
async def create_outreach(body: OutreachCreate, principal: LawyerUser, db: DB) -> dict:
    o = await outbound.create_custom(
        db, principal, client_id=body.client_id, case_id=body.case_id, channel=body.channel,
        message=body.message, when=body.scheduled_for,
    )
    await commit(db)
    client = await db.get(User, o.client_id)
    return outbound.serialize(o, client.full_name, None)


@router.post("/outreach/{outreach_id}/cancel")
async def cancel_outreach(outreach_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    o = await outbound.get_for_lawyer(db, principal, outreach_id)
    if o.status != "scheduled":
        raise bad_request("Only upcoming reminders can be cancelled.")
    o.status, o.completed_at = "cancelled", now_utc()
    await commit(db)
    return {"id": o.id, "status": o.status}


@router.post("/outreach/{outreach_id}/send-now")
async def send_now(outreach_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    o = await outbound.get_for_lawyer(db, principal, outreach_id)
    if o.status != "scheduled":
        raise bad_request("This reminder has already been handled.")
    await outbound.run(db, o.id, force=True)
    await commit(db)
    client = await db.get(User, o.client_id)
    return outbound.serialize(o, client.full_name, None)


# ---------------------------------------------------------------- AI chat bar
@router.post("/ask")
async def ask(body: Ask, principal: CurrentUser, db: DB) -> StreamingResponse:
    await hit(f"ask:{principal.id}", 40, 300)
    language = body.language if body.language in LANGUAGES else (principal.user.preferred_language or "en")
    sources, gen = await copilot.ask(
        db, principal, body.question.strip(), case_id=body.case_id, history=list(body.history), language=language,
    )

    async def _ndjson():
        yield json.dumps({"type": "sources", "sources": sources}, default=json_default) + "\n"
        async for piece in gen:
            yield json.dumps({"type": "delta", "text": piece}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(_ndjson(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


@router.get("/status")
async def status(principal: LawyerUser, db: DB) -> dict:
    cfg = await service.get_config(db, principal.id)
    return await service.live_status(db, principal.id, cfg)
