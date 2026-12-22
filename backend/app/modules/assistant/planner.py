"""Outbound planning: turns hearings, appointments, tasks and case updates into scheduled outreach.

Reminder times and channels come from each lawyer's assistant settings. Every planned contact is
an Outreach row (visible to the lawyer and cancellable) that the worker dispatches when due.
Reminder texts are rebuilt from live data at send time, so they never go out with stale details.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.jobs import enqueue_after_commit
from app.core.text import clip, display_name
from app.core.timeutil import fmt_datetime, now_utc
from app.modules.assistant.config import AssistantConfig, ReminderRule, load_config
from app.modules.assistant.models import AssistantSettings, Outreach
from app.modules.auth.models import User
from app.modules.calendar.models import CalendarEvent
from app.modules.cases.models import Case, CaseTask, Hearing

RULES = {
    "hearing_reminder": "hearing_reminders",
    "appointment_reminder": "appointment_reminders",
    "deadline_reminder": "deadline_reminders",
    "document_request": "document_requests",
    "case_update": "case_updates",
}
KIND_LABELS = {
    "hearing_reminder": "Hearing reminder",
    "appointment_reminder": "Appointment reminder",
    "deadline_reminder": "Deadline reminder",
    "document_request": "Document request",
    "case_update": "Case update",
    "custom": "Message",
}
MODE_LABELS = {"call": "phone call", "video": "video call", "in_person": "in-person meeting"}
REMINDER_KINDS = ("hearing_reminder", "appointment_reminder", "deadline_reminder", "document_request")


async def config_for(db: AsyncSession, lawyer_id: uuid.UUID) -> AssistantConfig:
    row = await db.get(AssistantSettings, lawyer_id)
    return load_config(row.config if row else None)


def active_rule(cfg: AssistantConfig, kind: str) -> ReminderRule | None:
    name = RULES.get(kind)
    if name is None or not cfg.enabled or not cfg.outbound.enabled:
        return None
    rule: ReminderRule = getattr(cfg.outbound, name)
    return rule if rule.enabled else None


# ---------------------------------------------------------------- message texts
def lawyer_label(lawyer: User | None) -> str:
    return display_name(lawyer.full_name, lawyer.role) if lawyer else "your lawyer"


def attendance_text(h: Hearing) -> str:
    if h.client_must_attend:
        return "Your lawyer has asked you to attend. Check with them about when to arrive and what to bring."
    return "Your lawyer has marked your attendance as optional."


def hearing_text(lawyer: User | None, case: Case, h: Hearing) -> str:
    where = h.court_name or case.court_name
    first = f"Reminder from {lawyer_label(lawyer)}'s office: your case \"{case.title}\" has a hearing on {fmt_datetime(h.starts_at)}"
    if where:
        first += f" at {where}" + (f", Court Hall {h.court_hall}" if h.court_hall else "")
    parts = [first + "."]
    if h.purpose and h.purpose.lower() != "hearing":
        parts.append(f"Purpose: {h.purpose}.")
    parts.append(attendance_text(h))
    return " ".join(parts)


def appointment_text(lawyer: User | None, ev: CalendarEvent) -> str:
    mode = MODE_LABELS.get(ev.meeting_mode or "", "meeting")
    text = f"Reminder: your {mode} with {lawyer_label(lawyer)} is on {fmt_datetime(ev.starts_at)}."
    if ev.meeting_mode == "in_person" and ev.location:
        text += f" Venue: {ev.location}."
    elif ev.meeting_mode in ("call", "video"):
        text += " Please keep the app open so you can take the call."
    return text


def task_text(lawyer: User | None, task: CaseTask, case: Case | None, kind: str) -> str:
    about = f" for your case \"{case.title}\"" if case else ""
    due = f" by {fmt_datetime(task.due_at)} IST" if task.due_at else ""
    if kind == "document_request":
        text = f"{lawyer_label(lawyer)} needs a document from you{about}: {task.title}."
        if task.description:
            text += f" {clip(task.description, 240)}"
        return text + f" Please upload it from your to-do list{due}."
    return f"Reminder: \"{task.title}\"{about} is due{due or ' soon'}. You can mark it done from your to-do list."


async def compose_message(db: AsyncSession, o: Outreach) -> str | None:
    """Current text for an outreach, or None if it is no longer needed."""
    lawyer = await db.get(User, o.lawyer_id)
    now = now_utc()
    if o.ref_type == "hearing" and o.ref_id:
        hearing = await db.get(Hearing, o.ref_id)
        if hearing is None or hearing.status != "scheduled" or hearing.starts_at <= now:
            return None
        case = await db.get(Case, hearing.case_id)
        return hearing_text(lawyer, case, hearing) if case else None
    if o.ref_type == "event" and o.ref_id:
        ev = await db.get(CalendarEvent, o.ref_id)
        if ev is None or ev.status == "cancelled" or ev.starts_at <= now:
            return None
        return appointment_text(lawyer, ev)
    if o.ref_type == "task" and o.ref_id:
        task = await db.get(CaseTask, o.ref_id)
        if task is None or task.status != "open" or (task.expected_type and task.document_id):
            return None
        case = await db.get(Case, task.case_id) if task.case_id else None
        return task_text(lawyer, task, case, o.kind)
    return o.message or None


# ---------------------------------------------------------------- scheduling
async def schedule(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    lawyer_id: uuid.UUID,
    client_id: uuid.UUID,
    case_id: uuid.UUID | None,
    kind: str,
    channel: str,
    when: datetime,
    message: str,
    ref_type: str | None = None,
    ref_id: uuid.UUID | None = None,
    dedupe_key: str | None = None,
    created_by: str = "system",
    note: str = "",
) -> Outreach:
    now = now_utc()
    when = max(when, now)
    if dedupe_key:
        existing = await db.scalar(select(Outreach).where(Outreach.dedupe_key == dedupe_key))
        if existing is not None:
            if existing.status in ("cancelled", "skipped"):
                existing.status, existing.scheduled_for, existing.channel = "scheduled", when, channel
                existing.message, existing.attempts, existing.result, existing.completed_at = message, 0, {}, None
                existing.call_id, existing.last_attempt_at, existing.lawyer_id = None, None, lawyer_id
                await db.flush()
                _run_if_due(db, existing)
            return existing
    o = Outreach(
        tenant_id=tenant_id, lawyer_id=lawyer_id, client_id=client_id, case_id=case_id, kind=kind,
        ref_type=ref_type, ref_id=ref_id, dedupe_key=dedupe_key, channel=channel, scheduled_for=when,
        status="scheduled", message=message, note=note, result={}, created_by=created_by,
    )
    db.add(o)
    await db.flush()
    _run_if_due(db, o)
    return o


def _run_if_due(db: AsyncSession, o: Outreach) -> None:
    if o.scheduled_for <= now_utc() + timedelta(seconds=5):
        enqueue_after_commit(db, "run_outreach", str(o.id))


async def plan_hearing(db: AsyncSession, hearing: Hearing, case: Case) -> None:
    cfg = await config_for(db, case.lead_lawyer_id)
    rule = active_rule(cfg, "hearing_reminder")
    now = now_utc()
    if rule is None or hearing.status != "scheduled" or hearing.starts_at <= now:
        return
    lawyer = await db.get(User, case.lead_lawyer_id)
    text = hearing_text(lawyer, case, hearing)
    stamp = int(hearing.starts_at.timestamp())
    planned = 0
    for hours in rule.offsets_hours:
        when = hearing.starts_at - timedelta(hours=hours)
        if when < now - timedelta(minutes=1):
            continue
        await schedule(
            db, tenant_id=case.tenant_id, lawyer_id=case.lead_lawyer_id, client_id=case.client_id,
            case_id=case.id, kind="hearing_reminder", channel=rule.channel, when=when, message=text,
            ref_type="hearing", ref_id=hearing.id, dedupe_key=f"hearing:{hearing.id}:{stamp}:{hours}",
        )
        planned += 1
    if planned == 0 and hearing.starts_at - now > timedelta(hours=1):
        # Added at short notice: every reminder time has passed, so remind once right away.
        await schedule(
            db, tenant_id=case.tenant_id, lawyer_id=case.lead_lawyer_id, client_id=case.client_id,
            case_id=case.id, kind="hearing_reminder", channel=rule.channel, when=now, message=text,
            ref_type="hearing", ref_id=hearing.id, dedupe_key=f"hearing:{hearing.id}:{stamp}:now",
        )


async def plan_appointment(db: AsyncSession, ev: CalendarEvent) -> None:
    if ev.kind != "appointment" or ev.client_id is None or ev.status == "cancelled":
        return
    cfg = await config_for(db, ev.owner_id)
    rule = active_rule(cfg, "appointment_reminder")
    now = now_utc()
    if rule is None or ev.starts_at <= now:
        return
    lawyer = await db.get(User, ev.owner_id)
    text = appointment_text(lawyer, ev)
    stamp = int(ev.starts_at.timestamp())
    for hours in rule.offsets_hours:
        when = ev.starts_at - timedelta(hours=hours)
        if when < now - timedelta(minutes=1):
            continue
        await schedule(
            db, tenant_id=ev.tenant_id, lawyer_id=ev.owner_id, client_id=ev.client_id, case_id=ev.case_id,
            kind="appointment_reminder", channel=rule.channel, when=when, message=text,
            ref_type="event", ref_id=ev.id, dedupe_key=f"event:{ev.id}:{stamp}:{hours}",
        )


async def plan_task(db: AsyncSession, task: CaseTask, lawyer_id: uuid.UUID) -> None:
    if task.assignee != "client" or task.status != "open" or task.client_id is None or (task.expected_type and task.document_id):
        return
    cfg = await config_for(db, lawyer_id)
    kind = "document_request" if task.kind == "document" else "deadline_reminder"
    rule = active_rule(cfg, kind)
    if rule is None:
        return
    lawyer = await db.get(User, lawyer_id)
    case = await db.get(Case, task.case_id) if task.case_id else None
    text = task_text(lawyer, task, case, kind)
    now = now_utc()
    stamp = int(task.due_at.timestamp()) if task.due_at else 0
    base = dict(
        tenant_id=task.tenant_id, lawyer_id=lawyer_id, client_id=task.client_id, case_id=task.case_id,
        kind=kind, channel=rule.channel, message=text, ref_type="task", ref_id=task.id,
    )
    for hours in rule.offsets_hours:
        if kind == "document_request" and hours == 0:
            await schedule(db, **base, when=now, dedupe_key=f"task:{task.id}:request")
            continue
        if task.due_at is None:
            continue
        when = task.due_at - timedelta(hours=hours)
        if when < now - timedelta(minutes=1):
            continue
        await schedule(db, **base, when=when, dedupe_key=f"task:{task.id}:{stamp}:{hours}")


async def plan_case_update(db: AsyncSession, case: Case, text: str) -> None:
    cfg = await config_for(db, case.lead_lawyer_id)
    rule = active_rule(cfg, "case_update")
    if rule is None:
        return
    await schedule(
        db, tenant_id=case.tenant_id, lawyer_id=case.lead_lawyer_id, client_id=case.client_id,
        case_id=case.id, kind="case_update", channel=rule.channel, when=now_utc(),
        message=clip(text, 1500), ref_type="case", ref_id=case.id,
    )


async def cancel_for_ref(db: AsyncSession, ref_type: str, ref_id: uuid.UUID) -> None:
    await db.execute(
        update(Outreach)
        .where(Outreach.ref_type == ref_type, Outreach.ref_id == ref_id,
               Outreach.status.in_(("scheduled", "in_progress")))
        .values(status="cancelled", completed_at=now_utc())
    )


async def replan_all(db: AsyncSession, lawyer_id: uuid.UUID) -> None:
    """Re-plan every future reminder after the lawyer changes their outbound settings."""
    now = now_utc()
    await db.execute(
        update(Outreach)
        .where(
            Outreach.lawyer_id == lawyer_id, Outreach.status == "scheduled",
            Outreach.created_by == "system", Outreach.kind.in_(REMINDER_KINDS),
        )
        .values(status="cancelled", completed_at=now)
    )
    rows = (await db.execute(
        select(Hearing, Case).join(Case, Case.id == Hearing.case_id).where(
            Case.lead_lawyer_id == lawyer_id, Hearing.status == "scheduled", Hearing.starts_at > now,
        )
    )).all()
    for hearing, case in rows:
        await plan_hearing(db, hearing, case)
    events = (await db.scalars(
        select(CalendarEvent).where(
            CalendarEvent.owner_id == lawyer_id, CalendarEvent.kind == "appointment",
            CalendarEvent.client_id.is_not(None), CalendarEvent.status != "cancelled", CalendarEvent.starts_at > now,
        )
    )).all()
    for ev in events:
        await plan_appointment(db, ev)
    tasks = (await db.scalars(
        select(CaseTask).join(Case, Case.id == CaseTask.case_id).where(
            Case.lead_lawyer_id == lawyer_id, CaseTask.assignee == "client", CaseTask.status == "open",
            CaseTask.due_at.is_not(None), CaseTask.due_at > now,
        )
    )).all()
    for task in tasks:
        await plan_task(db, task, lawyer_id)
