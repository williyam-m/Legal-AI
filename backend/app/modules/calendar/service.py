"""Calendar: hearings, appointments and meetings; free-slot search; booking; client sharing."""
from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import bad_request, forbidden, not_found
from app.core.jobs import enqueue_after_commit
from app.core.realtime import publish_after_commit
from app.core.text import display_name
from app.core.timeutil import IST, fmt_datetime, now_utc, to_ist
from app.modules.assistant import planner
from app.modules.assistant.config import AssistantConfig, parse_hhmm
from app.modules.auth.models import User
from app.modules.calendar.models import CalendarConnection, CalendarEvent
from app.modules.cases.models import Case, Hearing
from app.modules.notifications.service import notify

PARTS = {
    "morning": (time(9, 0), time(12, 0)),
    "afternoon": (time(12, 0), time(16, 0)),
    "evening": (time(16, 0), time(20, 0)),
}
MODE_LABELS = {"call": "Phone call", "video": "Video call", "in_person": "In person"}
CLIENT_KINDS = ("hearing", "appointment", "meeting", "deadline", "reminder")
_STEP = timedelta(minutes=30)


# ---------------------------------------------------------------- google sync hooks
def _push_google(db: AsyncSession, ev: CalendarEvent) -> None:
    if settings.google_enabled:
        enqueue_after_commit(db, "google_push_event", str(ev.id))


def _delete_google(db: AsyncSession, ev: CalendarEvent) -> None:
    if settings.google_enabled and ev.google_event_id:
        enqueue_after_commit(db, "google_delete_event", str(ev.owner_id), ev.google_event_id)


# ---------------------------------------------------------------- hearings -> events
async def sync_hearing_event(db: AsyncSession, case: Case, hearing: Hearing) -> CalendarEvent:
    ev = await db.scalar(select(CalendarEvent).where(CalendarEvent.hearing_id == hearing.id))
    if ev is None:
        ev = CalendarEvent(
            tenant_id=case.tenant_id, owner_id=case.lead_lawyer_id, client_id=case.client_id,
            case_id=case.id, hearing_id=hearing.id, kind="hearing", source="hearing",
            share_with_client=True, title="", starts_at=hearing.starts_at, ends_at=hearing.starts_at,
        )
        db.add(ev)
    court = hearing.court_name or case.court_name
    location = ", ".join(p for p in [court, f"Court Hall {hearing.court_hall}" if hearing.court_hall else None] if p)
    details = [hearing.purpose or "Hearing"]
    if case.case_number:
        details.append(f"Case No. {case.case_number}")
    if hearing.judge:
        details.append(f"Before {hearing.judge}")
    if hearing.client_must_attend:
        details.append("Client to attend")
    ev.title = f"Hearing: {case.title}"[:200]
    ev.description = " · ".join(details)
    ev.location = location[:255] or None
    ev.starts_at = hearing.starts_at
    ev.ends_at = hearing.ends_at or hearing.starts_at + timedelta(hours=1)
    # Preserve past appearances, but a future adjournment must leave calendars and busy slots.
    inactive = hearing.status == "cancelled" or (hearing.status != "scheduled" and hearing.starts_at >= now_utc())
    ev.status = "cancelled" if inactive else "confirmed"
    await db.flush()
    _push_google(db, ev)
    publish_after_commit(db, [ev.owner_id, ev.client_id], "calendar.updated", {"id": str(ev.id)})
    return ev


async def remove_hearing_event(db: AsyncSession, hearing_id: uuid.UUID) -> None:
    ev = await db.scalar(select(CalendarEvent).where(CalendarEvent.hearing_id == hearing_id))
    if ev is not None:
        _delete_google(db, ev)
        publish_after_commit(db, [ev.owner_id, ev.client_id], "calendar.updated", {"id": str(ev.id)})
        await db.delete(ev)
        # Flush now: the hearing row is deleted next and would cascade to this event first.
        await db.flush()


# ---------------------------------------------------------------- reading
def serialize_event(ev: CalendarEvent, *, viewer_is_lawyer: bool, other_name: str | None, case_title: str | None) -> dict[str, Any]:
    title = ev.title
    if not viewer_is_lawyer and ev.kind == "appointment":
        title = f"Appointment with {other_name}" if other_name else "Appointment"
    return {
        "id": ev.id,
        "kind": ev.kind,
        "title": title,
        "description": ev.description if (viewer_is_lawyer or ev.kind != "busy") else "",
        "location": ev.location,
        "starts_at": ev.starts_at,
        "ends_at": ev.ends_at,
        "all_day": ev.all_day,
        "status": ev.status,
        "source": ev.source,
        "meeting_mode": ev.meeting_mode,
        "meeting_mode_label": MODE_LABELS.get(ev.meeting_mode or ""),
        "share_with_client": ev.share_with_client,
        "case_id": ev.case_id,
        "case_title": case_title,
        "hearing_id": ev.hearing_id,
        "client_id": ev.client_id if viewer_is_lawyer else None,
        "with_name": other_name,
        "editable": viewer_is_lawyer and ev.kind != "hearing" and ev.source != "google",
        "cancellable": (viewer_is_lawyer and ev.kind != "hearing" and ev.source != "google")
        or (not viewer_is_lawyer and ev.kind == "appointment" and ev.status != "cancelled"),
        "synced_to_google": bool(ev.google_event_id),
    }


async def list_events(
    db: AsyncSession, principal: Any, start: datetime, end: datetime, *, include_cancelled: bool = False
) -> list[dict[str, Any]]:
    stmt = select(CalendarEvent).where(CalendarEvent.starts_at < end, CalendarEvent.ends_at > start)
    if principal.is_lawyer:
        stmt = stmt.where(CalendarEvent.owner_id == principal.id)
    else:
        stmt = stmt.where(
            CalendarEvent.client_id == principal.id,
            CalendarEvent.share_with_client.is_(True),
            CalendarEvent.kind.in_(CLIENT_KINDS),
        )
    if not include_cancelled:
        stmt = stmt.where(CalendarEvent.status != "cancelled")
    events = (await db.scalars(stmt.order_by(CalendarEvent.starts_at).limit(1000))).all()
    people_ids = {e.client_id if principal.is_lawyer else e.owner_id for e in events} - {None}
    case_ids = {e.case_id for e in events} - {None}
    people = {}
    if people_ids:
        for u in (await db.scalars(select(User).where(User.id.in_(people_ids)))).all():
            people[u.id] = display_name(u.full_name, u.role)
    titles = {}
    if case_ids:
        titles = dict((await db.execute(select(Case.id, Case.title).where(Case.id.in_(case_ids)))).all())
    hearing_ids = [event.hearing_id for event in events if event.hearing_id]
    attendance = {}
    if hearing_ids:
        attendance = dict((await db.execute(select(Hearing.id, Hearing.client_must_attend).where(
            Hearing.id.in_(hearing_ids),
        ))).all())
    result = []
    for event in events:
        item = serialize_event(
            event, viewer_is_lawyer=principal.is_lawyer,
            other_name=people.get(event.client_id if principal.is_lawyer else event.owner_id),
            case_title=titles.get(event.case_id),
        )
        if event.hearing_id in attendance:
            item["client_must_attend"] = attendance[event.hearing_id]
        result.append(item)
    return result


async def upcoming_for_client(
    db: AsyncSession, client_id: uuid.UUID, lawyer_id: uuid.UUID | None = None, kinds: tuple[str, ...] = ("appointment",)
) -> list[CalendarEvent]:
    stmt = select(CalendarEvent).where(
        CalendarEvent.client_id == client_id, CalendarEvent.kind.in_(kinds),
        CalendarEvent.status != "cancelled", CalendarEvent.starts_at > now_utc(),
    )
    if lawyer_id is not None:
        stmt = stmt.where(CalendarEvent.owner_id == lawyer_id)
    return list((await db.scalars(stmt.order_by(CalendarEvent.starts_at).limit(10))).all())


# ---------------------------------------------------------------- availability
async def busy_intervals(db: AsyncSession, lawyer_id: uuid.UUID, start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    events = (await db.scalars(
        select(CalendarEvent).where(
            CalendarEvent.owner_id == lawyer_id, CalendarEvent.status != "cancelled",
            CalendarEvent.starts_at < end, CalendarEvent.ends_at > start,
            CalendarEvent.kind.not_in(("reminder", "deadline")),
        )
    )).all()
    out = []
    for e in events:
        if e.all_day:
            day = to_ist(e.starts_at).date()
            out.append((datetime.combine(day, time(0, 0), IST), datetime.combine(day, time(23, 59), IST)))
        else:
            out.append((e.starts_at, e.ends_at))
    return out


def _overlaps(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]]) -> bool:
    return any(start < b_end and end > b_start for b_start, b_end in busy)


def _window(cfg: AssistantConfig, day: date, part: str | None) -> tuple[datetime, datetime] | None:
    hours = cfg.office_hours
    if day.weekday() not in hours.days:
        return None
    start_t, end_t = parse_hhmm(hours.start), parse_hhmm(hours.end)
    if part in PARTS:
        p_start, p_end = PARTS[part]
        start_t, end_t = max(start_t, p_start), min(end_t, p_end)
        if start_t >= end_t:
            return None
    return datetime.combine(day, start_t, IST), datetime.combine(day, end_t, IST)


async def free_slots(
    db: AsyncSession,
    lawyer_id: uuid.UUID,
    cfg: AssistantConfig,
    *,
    day: date | None = None,
    part: str | None = None,
    after: datetime | None = None,
    count: int = 3,
    per_day: int = 2,
    spread: bool = True,
) -> list[datetime]:
    appt = cfg.appointments
    now = now_utc()
    earliest = now + timedelta(hours=appt.min_notice_hours)
    if after is not None:
        earliest = max(earliest, after)
    horizon = now + timedelta(days=appt.max_days_ahead)
    duration = timedelta(minutes=appt.duration_minutes)
    buffer = timedelta(minutes=appt.buffer_minutes)
    first_day = to_ist(earliest).date()
    days = [day] if day else [first_day + timedelta(days=i) for i in range(appt.max_days_ahead + 1)]
    busy = await busy_intervals(db, lawyer_id, earliest - timedelta(days=1), horizon + timedelta(days=1))
    slots: list[datetime] = []
    for d in days:
        window = _window(cfg, d, part)
        if window is None:
            continue
        t, day_end = window
        # align to the half hour
        if t.minute % 30:
            t = t.replace(minute=30 if t.minute < 30 else 0) + (timedelta(hours=1) if t.minute >= 30 else timedelta())
        picked_today = 0
        while t + duration <= day_end:
            ok = earliest <= t <= horizon and not _overlaps(t - buffer, t + duration + buffer, busy)
            if ok:
                slots.append(t.astimezone(timezone.utc))
                picked_today += 1
                if len(slots) >= count:
                    return slots
                if day is None and picked_today >= per_day:
                    break
                t += max(duration + buffer, timedelta(minutes=90)) if spread else _STEP
                continue
            t += _STEP
    return slots


async def is_free(db: AsyncSession, lawyer_id: uuid.UUID, cfg: AssistantConfig, start: datetime) -> tuple[bool, str]:
    appt = cfg.appointments
    now = now_utc()
    duration = timedelta(minutes=appt.duration_minutes)
    if start < now + timedelta(hours=appt.min_notice_hours):
        return False, "notice"
    if start > now + timedelta(days=appt.max_days_ahead):
        return False, "too_far"
    window = _window(cfg, to_ist(start).date(), None)
    if window is None or not (window[0] <= start and start + duration <= window[1]):
        return False, "hours"
    buffer = timedelta(minutes=appt.buffer_minutes)
    busy = await busy_intervals(db, lawyer_id, start - timedelta(hours=4), start + timedelta(hours=4))
    if _overlaps(start - buffer, start + duration + buffer, busy):
        return False, "busy"
    return True, "ok"


# ---------------------------------------------------------------- writing
async def book_appointment(
    db: AsyncSession,
    *,
    lawyer: User,
    client: User,
    tenant_id: uuid.UUID,
    start: datetime,
    mode: str,
    cfg: AssistantConfig,
    source: str,
    note: str = "",
    case_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> CalendarEvent:
    from app.modules.lawyers.models import LawyerProfile

    profile = await db.get(LawyerProfile, lawyer.id)
    location = profile.office_address if (mode == "in_person" and profile and profile.office_address) else None
    ev = CalendarEvent(
        tenant_id=tenant_id, owner_id=lawyer.id, client_id=client.id, case_id=case_id, kind="appointment",
        title=f"Consultation: {client.full_name}", description=note.strip(), location=location,
        starts_at=start, ends_at=start + timedelta(minutes=cfg.appointments.duration_minutes),
        status="confirmed" if cfg.appointments.auto_confirm else "tentative",
        source=source, meeting_mode=mode, share_with_client=True, created_by=created_by,
    )
    db.add(ev)
    await db.flush()
    await planner.plan_appointment(db, ev)
    when = fmt_datetime(start)
    mode_label = MODE_LABELS.get(mode, "Meeting").lower()
    by = "your assistant" if source == "assistant" else client.full_name
    await notify(
        db, lawyer.id, kind="appointment.booked", title=f"New appointment: {client.full_name}, {when}",
        body=f"{mode_label.capitalize()} · booked by {by}" + (f" · {note.strip()[:120]}" if note.strip() else ""),
        link="/lawyer/calendar", tenant_id=tenant_id,
    )
    await notify(
        db, client.id, kind="appointment.booked",
        title=f"Appointment {'confirmed' if ev.status == 'confirmed' else 'requested'}: {when}",
        body=f"{mode_label.capitalize()} with {display_name(lawyer.full_name, lawyer.role)}",
        link="/client/calendar", tenant_id=tenant_id,
    )
    publish_after_commit(db, [lawyer.id, client.id], "calendar.updated", {"id": str(ev.id)})
    _push_google(db, ev)
    return ev


async def _require_client_link(db: AsyncSession, tenant_id: uuid.UUID, client_id: uuid.UUID) -> User:
    from app.modules.engagements.service import require_client_of_tenant

    return await require_client_of_tenant(db, tenant_id, client_id)


async def create_event(db: AsyncSession, principal: Any, data: Any) -> CalendarEvent:
    client = await _require_client_link(db, principal.tenant_id, data.client_id) if data.client_id else None
    case = None
    if data.case_id:
        case = await db.get(Case, data.case_id)
        if case is None or case.tenant_id != principal.tenant_id:
            raise not_found("Case")
        if client is None:
            client = await db.get(User, case.client_id)
    default_minutes = 30 if data.kind == "appointment" else 60
    ends = data.ends_at or data.starts_at + timedelta(minutes=default_minutes)
    if ends <= data.starts_at:
        raise bad_request("End time must be after the start time.")
    ev = CalendarEvent(
        tenant_id=principal.tenant_id, owner_id=principal.id, client_id=client.id if client else None,
        case_id=case.id if case else None, kind=data.kind, title=data.title.strip(),
        description=(data.description or "").strip(), location=(data.location or "").strip() or None,
        starts_at=data.starts_at, ends_at=ends, all_day=data.all_day, status="confirmed", source="manual",
        meeting_mode=data.meeting_mode, share_with_client=bool(client) and data.share_with_client,
        created_by=principal.id,
    )
    db.add(ev)
    await db.flush()
    if client is not None and ev.share_with_client:
        await planner.plan_appointment(db, ev)
        await notify(
            db, client.id, kind="calendar.event", title=f"{ev.title} · {fmt_datetime(ev.starts_at)}",
            body=f"Added by {display_name(principal.user.full_name, principal.user.role)}", link="/client/calendar",
            tenant_id=principal.tenant_id,
        )
    publish_after_commit(db, [principal.id] + ([client.id] if client else []), "calendar.updated", {"id": str(ev.id)})
    _push_google(db, ev)
    return ev


async def _owned_event(db: AsyncSession, principal: Any, event_id: uuid.UUID) -> CalendarEvent:
    ev = await db.get(CalendarEvent, event_id)
    if ev is None or ev.owner_id != principal.id:
        raise not_found("Event")
    return ev


async def update_event(db: AsyncSession, principal: Any, event_id: uuid.UUID, data: Any) -> CalendarEvent:
    ev = await _owned_event(db, principal, event_id)
    if ev.kind == "hearing":
        raise bad_request("Hearings are updated from the case page.")
    if ev.source == "google":
        raise bad_request("This event comes from your Google Calendar. Edit it there.")
    changes = data.model_dump(exclude_unset=True)
    old_start = ev.starts_at
    for field in ("title", "description", "location", "starts_at", "ends_at", "all_day", "meeting_mode", "status"):
        if field in changes and (changes[field] is not None or field in ("description", "location", "meeting_mode")):
            setattr(ev, field, changes[field].strip() if isinstance(changes[field], str) else changes[field])
    if "starts_at" in changes and changes["starts_at"] and "ends_at" not in changes:
        ev.ends_at = ev.starts_at + (ev.ends_at - old_start)
    if ev.ends_at <= ev.starts_at:
        raise bad_request("End time must be after the start time.")
    if ev.starts_at != old_start:
        await planner.cancel_for_ref(db, "event", ev.id)
        await planner.plan_appointment(db, ev)
        if ev.client_id and ev.share_with_client:
            await notify(
                db, ev.client_id, kind="calendar.moved", title=f"Moved to {fmt_datetime(ev.starts_at)}",
                body=ev.title if ev.kind != "appointment" else "Your appointment time has changed.",
                link="/client/calendar", tenant_id=ev.tenant_id, priority="high",
            )
    await db.flush()
    publish_after_commit(db, [ev.owner_id, ev.client_id], "calendar.updated", {"id": str(ev.id)})
    _push_google(db, ev)
    return ev


async def cancel_event(db: AsyncSession, principal: Any, event_id: uuid.UUID, reason: str | None = None) -> CalendarEvent:
    ev = await db.get(CalendarEvent, event_id)
    if ev is None:
        raise not_found("Event")
    if principal.is_lawyer:
        if ev.owner_id != principal.id:
            raise not_found("Event")
        if ev.kind == "hearing":
            raise bad_request("Hearings are cancelled from the case page.")
    elif ev.client_id != principal.id or ev.kind != "appointment":
        raise forbidden("You can only cancel your own appointments.")
    if ev.status == "cancelled":
        return ev
    ev.status = "cancelled"
    await planner.cancel_for_ref(db, "event", ev.id)
    when = fmt_datetime(ev.starts_at)
    suffix = f" · {reason.strip()[:160]}" if reason and reason.strip() else ""
    if principal.is_lawyer and ev.client_id and ev.share_with_client:
        await notify(
            db, ev.client_id, kind="calendar.cancelled", title=f"Cancelled: appointment on {when}",
            body=f"{display_name(principal.user.full_name, principal.user.role)} cancelled this appointment{suffix}",
            link="/client/calendar", tenant_id=ev.tenant_id, priority="high",
        )
    elif not principal.is_lawyer:
        await notify(
            db, ev.owner_id, kind="calendar.cancelled", title=f"{principal.user.full_name} cancelled the appointment on {when}",
            body=reason.strip()[:200] if reason else "", link="/lawyer/calendar", tenant_id=ev.tenant_id,
        )
    publish_after_commit(db, [ev.owner_id, ev.client_id], "calendar.updated", {"id": str(ev.id)})
    _delete_google(db, ev)
    return ev


async def delete_event(db: AsyncSession, principal: Any, event_id: uuid.UUID) -> None:
    ev = await _owned_event(db, principal, event_id)
    if ev.kind == "hearing":
        raise bad_request("Hearings are removed from the case page.")
    if ev.client_id and ev.status != "cancelled":
        await cancel_event(db, principal, event_id)
    await planner.cancel_for_ref(db, "event", ev.id)
    _delete_google(db, ev)
    await db.delete(ev)
    publish_after_commit(db, [principal.id], "calendar.updated", {"id": str(event_id)})


# ---------------------------------------------------------------- connections
async def connection(db: AsyncSession, user_id: uuid.UUID, *, create: bool = False) -> CalendarConnection | None:
    conn = await db.get(CalendarConnection, user_id)
    if conn is None and create:
        conn = CalendarConnection(user_id=user_id)
        db.add(conn)
        await db.flush()
    return conn
