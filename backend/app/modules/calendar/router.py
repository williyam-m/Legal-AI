from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select

from app.core.config import settings
from app.core.database import commit
from app.core.deps import DB, ClientUser, CurrentUser, LawyerUser
from app.core.errors import AppError, bad_request, not_found
from app.core.jobs import enqueue_after_commit
from app.core.ratelimit import rate_limit
from app.core.timeutil import ensure_aware, now_utc
from app.modules.assistant.service import get_config
from app.modules.auth.models import User
from app.modules.calendar import integrations, service
from app.modules.engagements.models import Engagement

router = APIRouter(prefix="/calendar", tags=["calendar"])

Kind = Literal["appointment", "meeting", "deadline", "reminder", "personal", "busy"]
Mode = Literal["call", "video", "in_person"]


class EventCreate(BaseModel):
    kind: Kind = "meeting"
    title: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=255)
    starts_at: datetime
    ends_at: datetime | None = None
    all_day: bool = False
    meeting_mode: Mode | None = None
    client_id: uuid.UUID | None = None
    case_id: uuid.UUID | None = None
    share_with_client: bool = True

    @model_validator(mode="after")
    def _tz(self) -> "EventCreate":
        self.starts_at = ensure_aware(self.starts_at)
        self.ends_at = ensure_aware(self.ends_at)
        return self


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=255)
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    all_day: bool | None = None
    meeting_mode: Mode | None = None
    status: Literal["confirmed", "tentative"] | None = None

    @model_validator(mode="after")
    def _tz(self) -> "EventUpdate":
        self.starts_at = ensure_aware(self.starts_at)
        self.ends_at = ensure_aware(self.ends_at)
        return self


class Cancel(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class Book(BaseModel):
    lawyer_id: uuid.UUID
    starts_at: datetime
    mode: Mode = "call"
    note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def _tz(self) -> "Book":
        self.starts_at = ensure_aware(self.starts_at)
        return self


def _range(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    start = ensure_aware(start) or now_utc() - timedelta(days=7)
    end = ensure_aware(end) or start + timedelta(days=42)
    if end <= start:
        raise bad_request("The end of the range must be after the start.")
    if end - start > timedelta(days=400):
        raise bad_request("Choose a shorter date range.")
    return start, end


@router.get("/events")
async def events(
    principal: CurrentUser, db: DB, start: datetime | None = None, end: datetime | None = None,
    include_cancelled: bool = False,
) -> list[dict]:
    s, e = _range(start, end)
    return await service.list_events(db, principal, s, e, include_cancelled=include_cancelled)


@router.post("/events", status_code=201)
async def create(body: EventCreate, principal: LawyerUser, db: DB) -> dict:
    ev = await service.create_event(db, principal, body)
    await commit(db)
    return service.serialize_event(ev, viewer_is_lawyer=True, other_name=None, case_title=None)


@router.patch("/events/{event_id}")
async def update(event_id: uuid.UUID, body: EventUpdate, principal: LawyerUser, db: DB) -> dict:
    ev = await service.update_event(db, principal, event_id, body)
    await commit(db)
    return service.serialize_event(ev, viewer_is_lawyer=True, other_name=None, case_title=None)


@router.post("/events/{event_id}/cancel")
async def cancel(event_id: uuid.UUID, body: Cancel, principal: CurrentUser, db: DB) -> dict:
    ev = await service.cancel_event(db, principal, event_id, body.reason)
    await commit(db)
    return {"id": ev.id, "status": ev.status}


@router.delete("/events/{event_id}", status_code=204)
async def remove(event_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    await service.delete_event(db, principal, event_id)
    await commit(db)
    return Response(status_code=204)


async def _lawyer_for_client(db, client_id: uuid.UUID, lawyer_id: uuid.UUID) -> tuple[User, uuid.UUID]:
    engagement = await db.scalar(
        select(Engagement).where(
            Engagement.client_id == client_id, Engagement.lawyer_id == lawyer_id, Engagement.status == "active"
        ).limit(1)
    )
    if engagement is None:
        raise bad_request("You can book appointments once this lawyer has accepted your request.")
    lawyer = await db.get(User, lawyer_id)
    if lawyer is None:
        raise not_found("Lawyer")
    return lawyer, engagement.tenant_id


@router.get("/slots")
async def slots(
    principal: CurrentUser, db: DB, lawyer_id: uuid.UUID | None = None, day: date | None = None,
    count: int = Query(default=12, ge=1, le=40),
) -> dict:
    if principal.is_lawyer:
        target = principal.id
    else:
        if lawyer_id is None:
            raise bad_request("Choose a lawyer.")
        await _lawyer_for_client(db, principal.id, lawyer_id)
        target = lawyer_id
    cfg = await get_config(db, target)
    found = await service.free_slots(db, target, cfg, day=day, count=count, per_day=4 if day is None else count, spread=False)
    return {
        "slots": found,
        "duration_minutes": cfg.appointments.duration_minutes,
        "modes": cfg.appointments.modes,
        "auto_confirm": cfg.appointments.auto_confirm,
        "max_days_ahead": cfg.appointments.max_days_ahead,
    }


@router.post("/book", status_code=201, dependencies=[rate_limit("book", 20, 3600)])
async def book(body: Book, principal: ClientUser, db: DB) -> dict:
    lawyer, tenant_id = await _lawyer_for_client(db, principal.id, body.lawyer_id)
    cfg = await get_config(db, lawyer.id)
    if body.mode not in cfg.appointments.modes:
        raise bad_request("This kind of meeting isn't available. Choose another option.")
    ok, reason = await service.is_free(db, lawyer.id, cfg, body.starts_at)
    if not ok:
        messages = {
            "notice": f"Please choose a time at least {cfg.appointments.min_notice_hours} hours from now.",
            "too_far": f"Appointments can be booked up to {cfg.appointments.max_days_ahead} days ahead.",
            "hours": "That time is outside office hours.",
            "busy": "That time was just taken. Please pick another slot.",
        }
        raise AppError(409, "slot_unavailable", messages.get(reason, "That time isn't available."))
    ev = await service.book_appointment(
        db, lawyer=lawyer, client=principal.user, tenant_id=tenant_id, start=body.starts_at, mode=body.mode,
        cfg=cfg, source="client", note=body.note, created_by=principal.id,
    )
    await commit(db)
    return service.serialize_event(ev, viewer_is_lawyer=False, other_name=lawyer.full_name, case_title=None)


# ---------------------------------------------------------------- integrations
@router.get("/integrations")
async def integrations_status(principal: CurrentUser, db: DB) -> dict:
    url = await integrations.ensure_feed(db, principal.id)
    conn = await service.connection(db, principal.id)
    await commit(db)
    return {"feed_url": url, "google": integrations.status_payload(conn)}


@router.post("/feed/rotate")
async def rotate_feed(principal: CurrentUser, db: DB) -> dict:
    url = await integrations.ensure_feed(db, principal.id, rotate=True)
    await commit(db)
    return {"feed_url": url}


@router.get("/feed/{token}.ics", include_in_schema=False)
async def feed(token: str, db: DB) -> Response:
    if len(token) > 100:
        raise not_found("Calendar")
    body = await integrations.render_feed(db, token)
    if body is None:
        raise not_found("Calendar")
    return Response(body, media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "private, max-age=300"})


@router.post("/google/connect")
async def google_connect(principal: CurrentUser) -> dict:
    return {"url": integrations.google_auth_url(principal.id)}


@router.get("/google/callback", include_in_schema=False)
async def google_callback(db: DB, state: str = "", code: str = "", error: str = "") -> RedirectResponse:
    base = settings.public_base_url.rstrip("/")
    try:
        user_id = integrations.user_from_state(state)
    except AppError:
        return RedirectResponse(f"{base}/signin", status_code=302)
    user = await db.get(User, user_id)
    home = f"{base}/{'lawyer' if user and user.role == 'lawyer' else 'client'}/calendar"
    if error or not code:
        return RedirectResponse(f"{home}?google=cancelled", status_code=302)
    try:
        await integrations.complete_oauth(db, user_id, code)
        enqueue_after_commit(db, "google_initial_sync", str(user_id))
        await commit(db)
    except AppError:
        return RedirectResponse(f"{home}?google=failed", status_code=302)
    return RedirectResponse(f"{home}?google=connected", status_code=302)


@router.post("/google/sync")
async def google_sync(principal: CurrentUser, db: DB) -> dict:
    conn = await service.connection(db, principal.id)
    if conn is None or not conn.google_refresh_token_enc:
        raise bad_request("Connect Google Calendar first.")
    enqueue_after_commit(db, "google_initial_sync", str(principal.id))
    await commit(db)
    return {"ok": True}


@router.delete("/google", status_code=204)
async def google_disconnect(principal: CurrentUser, db: DB) -> Response:
    await integrations.disconnect(db, principal.id)
    await commit(db)
    return Response(status_code=204)
