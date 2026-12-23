"""Case management: matters, process stages, hearings, tasks, notes and the case timeline."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import bad_request, forbidden, not_found
from app.core.realtime import publish_after_commit
from app.core.text import clip, display_name, initials, like_escape
from app.core.timeutil import fmt_date, fmt_datetime, now_utc
from app.modules.assistant import planner
from app.modules.auth.models import User
from app.modules.calendar import service as calendar
from app.modules.cases import preparation
from app.modules.cases.models import Case, CaseEvent, CaseNote, CaseTask, Hearing
from app.modules.cases.schemas import (
    CaseCreate,
    CaseUpdate,
    HearingCreate,
    HearingUpdate,
    NoteCreate,
    TaskCreate,
    TaskUpdate,
)
from app.modules.chat.models import Conversation
from app.modules.engagements.models import Engagement
from app.modules.india.catalog import (
    CASE_TYPE_BY_KEY,
    TRACKS,
    court_type_label,
    practice_area_label,
    stage_label,
    track_stages,
)
from app.modules.memory import service as memory
from app.modules.notifications.service import notify
from app.modules.tenants.models import TenantMember


# ---------------------------------------------------------------- labels & serialisers
def case_type_label(key: str | None) -> str:
    entry = CASE_TYPE_BY_KEY.get(key or "")
    return entry["label"] if entry else (key or "").replace("_", " ").capitalize()


def stages_for(case: Case) -> tuple[list[dict[str, Any]], int, int]:
    stages = track_stages(case.track)
    keys = [s["key"] for s in stages]
    idx = keys.index(case.stage) if case.stage in keys else 0
    out = []
    for i, s in enumerate(stages):
        if case.status == "closed" or i < idx:
            state = "done"
        elif i == idx:
            state = "current"
        else:
            state = "upcoming"
        out.append({**s, "state": state})
    return out, idx + 1, len(stages)


def serialize_hearing(h: Hearing, case: Case | None = None) -> dict[str, Any]:
    data = {
        "id": h.id,
        "revision": h.revision,
        "case_id": h.case_id,
        "starts_at": h.starts_at,
        "ends_at": h.ends_at,
        "court_name": h.court_name,
        "court_hall": h.court_hall,
        "judge": h.judge,
        "purpose": h.purpose,
        "status": h.status,
        "outcome_notes": h.outcome_notes,
        "client_must_attend": h.client_must_attend,
    }
    if case is not None:
        data["case_title"] = case.title
        data["case_number"] = case.case_number
    return data


def serialize_task(t: CaseTask, case_title: str | None = None, *, now: datetime | None = None) -> dict[str, Any]:
    return {
        "id": t.id,
        "revision": t.revision,
        "hearing_id": t.hearing_id,
        "awaiting_review": t.awaiting_review,
        "case_id": t.case_id,
        "case_title": case_title,
        "client_id": t.client_id,
        "title": t.title,
        "description": t.description,
        "kind": t.kind,
        "assignee": t.assignee,
        "owner_id": t.owner_id,
        "expected_type": t.expected_type,
        "due_at": t.due_at,
        "status": t.status,
        "priority": t.priority,
        "completed_at": t.completed_at,
        "created_by_assistant": t.created_by_assistant,
        "document_id": t.document_id,
        "created_at": t.created_at,
        "overdue": bool(t.due_at and t.status == "open" and not t.awaiting_review and t.due_at < (now or now_utc())),
    }


def serialize_note(n: CaseNote, author: str | None) -> dict[str, Any]:
    return {
        "id": n.id,
        "body": n.body,
        "visibility": n.visibility,
        "source": n.source,
        "author": author,
        "created_at": n.created_at,
    }


def serialize_event(e: CaseEvent) -> dict[str, Any]:
    return {
        "id": e.id,
        "kind": e.kind,
        "title": e.title,
        "detail": e.detail,
        "visibility": e.visibility,
        "actor_type": e.actor_type,
        "ref_type": e.ref_type,
        "ref_id": e.ref_id,
        "created_at": e.created_at,
    }


def _base_case(case: Case) -> dict[str, Any]:
    stages, current, total = stages_for(case)
    return {
        "id": case.id,
        "title": case.title,
        "case_number": case.case_number,
        "cnr_number": case.cnr_number,
        "practice_area": case.practice_area,
        "practice_area_label": practice_area_label(case.practice_area),
        "case_type": case.case_type,
        "case_type_label": case_type_label(case.case_type),
        "track": case.track,
        "track_label": TRACKS.get(case.track, TRACKS["advisory"])["label"],
        "stage": case.stage,
        "stage_label": stage_label(case.track, case.stage),
        "stage_index": current,
        "stage_count": total,
        "progress": 1.0 if case.status == "closed" else round(current / total, 3),
        "status": case.status,
        "priority": case.priority,
        "court_type": case.court_type,
        "court_type_label": court_type_label(case.court_type) if case.court_type else None,
        "court_name": case.court_name,
        "court_state": case.court_state,
        "court_district": case.court_district,
        "judge": case.judge,
        "client_role": case.client_role,
        "opposing_party": case.opposing_party,
        "opposing_counsel": case.opposing_counsel,
        "acts_sections": case.acts_sections or [],
        "filing_date": case.filing_date,
        "description": case.description,
        "outcome": case.outcome,
        "closed_at": case.closed_at,
        "created_at": case.created_at,
        "updated_at": case.updated_at,
        "_stages": stages,
    }


def _person(user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "name": display_name(user.full_name, user.role),
        "initials": initials(user.full_name),
        "email": user.email,
        "phone": user.phone,
    }


# ---------------------------------------------------------------- access
async def get_case_for(db: AsyncSession, principal: Any, case_id: uuid.UUID) -> Case:
    case = await db.get(Case, case_id)
    if case is None:
        raise not_found("Case")
    if principal.is_lawyer:
        if case.tenant_id != principal.tenant_id:
            raise not_found("Case")
    elif case.client_id != principal.id:
        raise not_found("Case")
    return case


def _require_lawyer(principal: Any) -> None:
    if not principal.is_lawyer:
        raise forbidden("Only your lawyer can make this change.")


# ---------------------------------------------------------------- timeline
async def add_event(
    db: AsyncSession,
    case: Case,
    kind: str,
    title: str,
    *,
    detail: str = "",
    visibility: str = "client",
    actor_type: str = "system",
    actor_id: uuid.UUID | None = None,
    ref_type: str | None = None,
    ref_id: uuid.UUID | None = None,
) -> CaseEvent:
    event = CaseEvent(
        tenant_id=case.tenant_id,
        case_id=case.id,
        kind=kind,
        title=clip(title, 240),
        detail=detail or "",
        visibility=visibility,
        actor_type=actor_type,
        actor_id=actor_id,
        ref_type=ref_type,
        ref_id=ref_id,
    )
    db.add(event)
    case.updated_at = now_utc()
    await db.flush()
    targets = [case.lead_lawyer_id] + ([case.client_id] if visibility == "client" else [])
    publish_after_commit(db, targets, "case.updated", {"case_id": str(case.id), "kind": kind})
    memory.index_after_commit(db, "event", event.id)
    memory.schedule_brief(db, case.id)
    return event


async def timeline(
    db: AsyncSession, principal: Any, case: Case, before: datetime | None, limit: int
) -> list[dict[str, Any]]:
    stmt = select(CaseEvent).where(CaseEvent.case_id == case.id)
    if not principal.is_lawyer:
        stmt = stmt.where(CaseEvent.visibility == "client")
    if before is not None:
        stmt = stmt.where(CaseEvent.created_at < before)
    rows = (await db.scalars(stmt.order_by(CaseEvent.created_at.desc()).limit(limit))).all()
    return [serialize_event(e) for e in rows]


# ---------------------------------------------------------------- cases
async def _next_hearing(db: AsyncSession, case_id: uuid.UUID) -> Hearing | None:
    return await db.scalar(
        select(Hearing)
        .where(Hearing.case_id == case_id, Hearing.status == "scheduled", Hearing.starts_at >= now_utc())
        .order_by(Hearing.starts_at)
        .limit(1)
    )


async def case_summary(db: AsyncSession, case: Case) -> dict[str, Any]:
    data = _base_case(case)
    data.pop("_stages", None)
    nh = await _next_hearing(db, case.id)
    data["next_hearing"] = serialize_hearing(nh) if nh else None
    return data


async def list_cases(
    db: AsyncSession,
    principal: Any,
    *,
    status: str | None = None,
    q: str | None = None,
    client_id: uuid.UUID | None = None,
    practice_area: str | None = None,
    limit: int = 300,
) -> list[dict[str, Any]]:
    now = now_utc()
    next_h = (
        select(func.min(Hearing.starts_at))
        .where(Hearing.case_id == Case.id, Hearing.status == "scheduled", Hearing.starts_at >= now)
        .correlate(Case)
        .scalar_subquery()
    )
    if principal.is_lawyer:
        stmt = (
            select(Case, User, next_h.label("next_hearing"))
            .join(User, User.id == Case.client_id)
            .where(Case.tenant_id == principal.tenant_id)
        )
        if client_id:
            stmt = stmt.where(Case.client_id == client_id)
    else:
        stmt = (
            select(Case, User, next_h.label("next_hearing"))
            .join(User, User.id == Case.lead_lawyer_id)
            .where(Case.client_id == principal.id)
        )
    if status == "active":
        stmt = stmt.where(Case.status != "closed")
    elif status:
        stmt = stmt.where(Case.status == status)
    if practice_area:
        stmt = stmt.where(Case.practice_area == practice_area)
    if q:
        pattern = f"%{like_escape(q)}%"
        stmt = stmt.where(
            or_(
                Case.title.ilike(pattern),
                Case.case_number.ilike(pattern),
                Case.cnr_number.ilike(pattern),
                Case.opposing_party.ilike(pattern),
                User.full_name.ilike(pattern),
            )
        )
    rows = (await db.execute(stmt.order_by(Case.status == "closed", Case.updated_at.desc(), Case.id).limit(limit))).all()
    out = []
    for case, other, next_at in rows:
        item = _base_case(case)
        item.pop("_stages", None)
        if not principal.is_lawyer:
            item.pop("opposing_counsel", None)
        item["next_hearing_at"] = next_at
        item["client" if principal.is_lawyer else "lawyer"] = _person(other)
        out.append(item)
    return out


async def create_case(db: AsyncSession, principal: Any, data: CaseCreate) -> Case:
    from app.modules.engagements.service import require_client_of_tenant

    client = await require_client_of_tenant(db, principal.tenant_id, data.client_id)
    ct = CASE_TYPE_BY_KEY[data.case_type]
    engagement_id = data.engagement_id
    if engagement_id is None:
        engagement_id = await db.scalar(
            select(Engagement.id)
            .where(Engagement.tenant_id == principal.tenant_id, Engagement.client_id == client.id, Engagement.status == "active")
            .order_by(Engagement.created_at.desc())
            .limit(1)
        )
    else:
        owner = await db.get(Engagement, engagement_id)
        if owner is None or owner.tenant_id != principal.tenant_id or owner.client_id != client.id:
            raise bad_request("That engagement does not belong to this client.")
    from app.modules.lawyers.models import LawyerProfile

    profile = await db.get(LawyerProfile, principal.id)
    case = Case(
        tenant_id=principal.tenant_id,
        client_id=client.id,
        lead_lawyer_id=principal.id,
        engagement_id=engagement_id,
        title=data.title,
        case_number=data.case_number,
        cnr_number=data.cnr_number,
        practice_area=ct["practice_area"],
        case_type=data.case_type,
        track=ct["track"],
        stage=data.stage,
        status="open",
        priority=data.priority or "normal",
        court_type=data.court_type or ct["court_type"],
        court_name=data.court_name,
        court_state=data.court_state or (profile.state if profile else None),
        court_district=data.court_district or (profile.district if profile else None),
        judge=data.judge,
        client_role=data.client_role,
        opposing_party=data.opposing_party,
        opposing_counsel=data.opposing_counsel,
        acts_sections=data.acts_sections or [],
        filing_date=data.filing_date,
        description=(data.description or "").strip(),
    )
    db.add(case)
    await db.flush()
    conv = await db.scalar(
        select(Conversation).where(
            Conversation.tenant_id == principal.tenant_id,
            Conversation.lawyer_id == principal.id,
            Conversation.client_id == client.id,
        )
    )
    if conv is not None and conv.case_id is None:
        conv.case_id = case.id
    if profile is not None:
        profile.cases_handled = (profile.cases_handled or 0) + 1
    await add_event(
        db, case, "case_opened", f"Case opened: {case.title}",
        detail=f"{case_type_label(case.case_type)} · current stage: {stage_label(case.track, case.stage)}",
        actor_type="lawyer", actor_id=principal.id,
    )
    await notify(
        db, client.id, kind="case.created", title=f"New case opened: {case.title}",
        body="Track every stage, hearing and document in one place.",
        link=f"/client/cases/{case.id}", tenant_id=case.tenant_id,
    )
    memory.index_after_commit(db, "case", case.id)
    return case


async def update_case(db: AsyncSession, principal: Any, case: Case, data: CaseUpdate) -> Case:
    _require_lawyer(principal)
    changes = data.model_dump(exclude_unset=True)
    stage_note = (changes.pop("stage_note", None) or "").strip()
    new_stage = changes.pop("stage", None)
    new_status = changes.pop("status", None)
    if ("cnr_number" in changes and changes["cnr_number"] != case.cnr_number) or new_status == "closed":
        case.watch_cnr = case.feed_checked = None
        case.feed_failed = False
    if "acts_sections" in changes and changes["acts_sections"] is None:
        changes["acts_sections"] = []
    for field, value in changes.items():
        if field == "title" and not value:
            continue
        setattr(case, field, value)

    if new_stage and new_stage != case.stage:
        keys = [s["key"] for s in track_stages(case.track)]
        if new_stage not in keys:
            raise bad_request("Choose a valid stage for this case type.")
        old_label = stage_label(case.track, case.stage)
        case.stage = new_stage
        label = stage_label(case.track, new_stage)
        description = next((s["description"] for s in track_stages(case.track) if s["key"] == new_stage), "")
        await add_event(
            db, case, "stage_changed", f"Moved to: {label}",
            detail=stage_note or f"Previously: {old_label}. {description}",
            actor_type="lawyer", actor_id=principal.id,
        )
        await notify(
            db, case.client_id, kind="case.stage", title=f"{case.title}: now at '{label}'",
            body=stage_note or description, link=f"/client/cases/{case.id}", tenant_id=case.tenant_id,
        )
        await planner.plan_case_update(
            db, case,
            f"Update on your case '{case.title}': it has moved to the '{label}' stage. "
            + (stage_note or description),
        )

    if new_status and new_status != case.status:
        case.status = new_status
        if new_status == "closed":
            case.closed_at = now_utc()
            await add_event(
                db, case, "case_closed", "Case closed",
                detail=case.outcome or "", actor_type="lawyer", actor_id=principal.id,
            )
            await notify(
                db, case.client_id, kind="case.closed", title=f"Case closed: {case.title}",
                body=clip(case.outcome or "Your lawyer has marked this case as closed.", 200),
                link=f"/client/cases/{case.id}", tenant_id=case.tenant_id,
            )
        else:
            case.closed_at = None
            await add_event(
                db, case, "status_changed",
                "Case reopened" if new_status == "open" else "Case put on hold",
                actor_type="lawyer", actor_id=principal.id,
            )
    elif changes:
        memory.schedule_brief(db, case.id)
    case.updated_at = now_utc()
    if {"description", "title", "acts_sections", "opposing_party", "court_name"} & set(changes):
        memory.index_after_commit(db, "case", case.id)
    publish_after_commit(db, [case.lead_lawyer_id, case.client_id], "case.updated", {"case_id": str(case.id)})
    return case


async def case_detail(db: AsyncSession, principal: Any, case: Case) -> dict[str, Any]:
    from app.modules.documents.service import list_documents

    data = _base_case(case)
    data["stages"] = data.pop("_stages")
    client = await db.get(User, case.client_id)
    lawyer = await db.get(User, case.lead_lawyer_id)
    data["client"] = _person(client)
    data["lawyer"] = _person(lawyer)
    hearings = (
        await db.scalars(select(Hearing).where(Hearing.case_id == case.id).order_by(Hearing.starts_at.desc()))
    ).all()
    data["hearings"] = [serialize_hearing(h) for h in hearings]
    nh = await _next_hearing(db, case.id)
    data["next_hearing"] = serialize_hearing(nh) if nh else None
    task_stmt = select(CaseTask).where(CaseTask.case_id == case.id, CaseTask.status != "cancelled")
    if not principal.is_lawyer:
        task_stmt = task_stmt.where(CaseTask.assignee == "client", CaseTask.client_id == principal.id)
    tasks = (await db.scalars(task_stmt.order_by((CaseTask.status == "open").desc(), CaseTask.due_at.asc().nulls_last(), CaseTask.id))).all()
    dates = {h.id: h.starts_at for h in hearings}
    data["tasks"] = [{**serialize_task(t), "hearing_at": dates.get(t.hearing_id)} for t in tasks]
    note_stmt = (
        select(CaseNote, User.full_name, User.role)
        .outerjoin(User, User.id == CaseNote.author_id)
        .where(CaseNote.case_id == case.id)
    )
    if not principal.is_lawyer:
        note_stmt = note_stmt.where(CaseNote.visibility == "client")
    notes = (await db.execute(note_stmt.order_by(CaseNote.created_at.desc()).limit(100))).all()
    data["notes"] = [serialize_note(n, display_name(name, role) if name else "Assistant") for n, name, role in notes]
    data["documents"] = await list_documents(db, principal, case_id=case.id)
    data["brief"] = await memory.brief_payload(db, case, for_lawyer=principal.is_lawyer)
    data["conversation_id"] = await db.scalar(
        select(Conversation.id).where(
            Conversation.tenant_id == case.tenant_id,
            Conversation.lawyer_id == case.lead_lawyer_id,
            Conversation.client_id == case.client_id,
        )
    )
    if not principal.is_lawyer:
        data.pop("opposing_counsel", None)
    return data


# ---------------------------------------------------------------- hearings
async def add_hearing(
    db: AsyncSession,
    principal: Any,
    case: Case,
    data: HearingCreate,
    *,
    announce: bool = True,
) -> Hearing:
    _require_lawyer(principal)
    if case.status == "closed":
        raise bad_request("Reopen the case before adding hearings.")
    hearing = Hearing(
        tenant_id=case.tenant_id,
        case_id=case.id,
        starts_at=data.starts_at,
        ends_at=data.ends_at or data.starts_at + timedelta(hours=1),
        court_name=data.court_name or case.court_name,
        court_hall=data.court_hall,
        judge=data.judge or case.judge,
        purpose=(data.purpose or "").strip() or "Hearing",
        client_must_attend=data.client_must_attend,
        status="scheduled",
    )
    db.add(hearing)
    await db.flush()
    await calendar.sync_hearing_event(db, case, hearing)
    where = f" at {hearing.court_name}" if hearing.court_name else ""
    await add_event(
        db, case, "hearing_scheduled", f"Hearing on {fmt_datetime(hearing.starts_at)}",
        detail=f"{hearing.purpose}{where}" + (f", Court Hall {hearing.court_hall}" if hearing.court_hall else ""),
        actor_type="lawyer", actor_id=principal.id, ref_type="hearing", ref_id=hearing.id,
    )
    if announce:
        await notify(
            db, case.client_id, kind="hearing.scheduled",
            title=f"Hearing on {fmt_date(hearing.starts_at)}",
            body=f"{case.title} · {hearing.purpose}{where}"
            + (" · Your presence is required." if hearing.client_must_attend else ""),
            link=f"/client/cases/{case.id}", tenant_id=case.tenant_id, priority="high",
        )
    await planner.plan_hearing(db, hearing, case)
    return hearing


async def update_hearing(db: AsyncSession, principal: Any, hearing_id: uuid.UUID, data: HearingUpdate) -> Hearing:
    _require_lawyer(principal)
    hearing = await preparation.lock_hearing(db, principal.tenant_id, hearing_id, data.expected_revision)
    case = await get_case_for(db, principal, hearing.case_id)
    changes = data.model_dump(exclude_unset=True, exclude={"expected_revision", "task_review"})
    next_date = changes.pop("next_date", None)
    next_purpose = changes.pop("next_purpose", None)
    new_status = changes.pop("status", None) or hearing.status
    original = hearing.starts_at
    previous_details = (hearing.client_must_attend, hearing.court_name, hearing.court_hall, hearing.purpose)
    start = changes.get("starts_at") or original
    moved = start != original
    ending = hearing.status == "scheduled" and new_status != "scheduled"
    if next_date and (new_status not in {"completed", "adjourned"} or next_date <= start):
        raise bad_request("Choose a later date for a heard or adjourned hearing.")

    # Lock an existing follow-up before any tasks or case activity, in chronological order.
    follow_up = None
    if next_date:
        follow_up = await db.scalar(select(Hearing).where(
            Hearing.case_id == case.id, Hearing.tenant_id == case.tenant_id,
            Hearing.id != hearing.id, Hearing.starts_at == next_date, Hearing.status != "cancelled",
        ).order_by(Hearing.id).limit(1).with_for_update())
        if follow_up and follow_up.status != "scheduled" and ending:
            raise bad_request("The next hearing at that time has already ended.")

    linked, proposed = [], {}
    if ending or (moved and new_status == "scheduled"):
        target = next_date if ending else start
        linked, proposed = await preparation.review_preparation(db, hearing, target, data.task_review)
    elif data.task_review:
        raise bad_request("Change the hearing date before reviewing preparation deadlines.")
    duration = (hearing.ends_at - hearing.starts_at) if hearing.ends_at else timedelta(hours=1)
    for field, value in changes.items():
        if value is None and field in {"starts_at", "purpose", "client_must_attend"}:
            continue
        setattr(hearing, field, value)
    if moved and not changes.get("ends_at"):
        hearing.ends_at = hearing.starts_at + duration
    if hearing.ends_at and hearing.ends_at <= hearing.starts_at:
        raise bad_request("End time must be after the start time.")
    details_changed = previous_details != (
        hearing.client_must_attend, hearing.court_name, hearing.court_hall, hearing.purpose,
    )
    attendance = "Your attendance is required." if hearing.client_must_attend else "Your attendance is optional."
    if new_status != hearing.status:
        hearing.status = new_status
        labels = {"completed": "Hearing held", "adjourned": "Hearing adjourned", "cancelled": "Hearing cancelled"}
        if new_status in labels:
            await add_event(
                db, case, f"hearing_{new_status}", f"{labels[new_status]} ({fmt_date(hearing.starts_at)})",
                detail=hearing.outcome_notes or "", actor_type="lawyer", actor_id=principal.id,
                ref_type="hearing", ref_id=hearing.id,
            )
            memory.index_after_commit(db, "hearing", hearing.id)
        await planner.cancel_for_ref(db, "hearing", hearing.id)
        if new_status == "scheduled":
            await planner.plan_hearing(db, hearing, case)
        if new_status in {"cancelled", "adjourned", "scheduled"}:
            label = "Hearing restored" if new_status == "scheduled" else labels[new_status]
            await notify(db, case.client_id, kind=f"hearing.{new_status}",
                         title=f"{label} · {fmt_datetime(hearing.starts_at)} IST", body=case.title,
                         link=f"/client/cases/{case.id}?tab=hearings", tenant_id=case.tenant_id, priority="high")
    elif moved and hearing.status == "scheduled":
        await planner.cancel_for_ref(db, "hearing", hearing.id)
        await planner.plan_hearing(db, hearing, case)
        await add_event(
            db, case, "hearing_rescheduled", f"Hearing moved to {fmt_datetime(hearing.starts_at)}",
            detail=f"Previously {fmt_datetime(original)} IST · {attendance}",
            actor_type="lawyer", actor_id=principal.id, ref_type="hearing", ref_id=hearing.id,
        )
        await notify(
            db, case.client_id, kind="hearing.rescheduled",
            title=f"Hearing moved to {fmt_datetime(hearing.starts_at)} IST", body=f"{case.title} · {attendance}",
            link=f"/client/cases/{case.id}?tab=hearings", tenant_id=case.tenant_id, priority="high",
        )
    elif details_changed and hearing.status == "scheduled":
        details = " · ".join(part for part in (
            hearing.purpose, hearing.court_name or case.court_name,
            f"Hall {hearing.court_hall}" if hearing.court_hall else None, attendance,
        ) if part)
        title = f"Hearing details updated · {fmt_datetime(hearing.starts_at)} IST"
        await add_event(db, case, "hearing_updated", title, detail=details, actor_type="lawyer",
                        actor_id=principal.id, ref_type="hearing", ref_id=hearing.id)
        await notify(db, case.client_id, kind="hearing.updated", title=title, body=f"{case.title} · {details}",
                     link=f"/client/cases/{case.id}?tab=hearings", tenant_id=case.tenant_id, priority="high")
    elif "outcome_notes" in changes and hearing.outcome_notes:
        memory.index_after_commit(db, "hearing", hearing.id)
    await calendar.sync_hearing_event(db, case, hearing)

    if next_date and not follow_up:
        follow_up = await add_hearing(
            db, principal, case,
            HearingCreate(
                starts_at=next_date, court_name=hearing.court_name, court_hall=hearing.court_hall,
                judge=hearing.judge, purpose=next_purpose or hearing.purpose,
                client_must_attend=hearing.client_must_attend,
            ),
        )
    # Deadline changes use the ordinary task path for reminders, visibility and notifications.
    # Finished tasks stay on the historical hearing. Without a next date, open work is case-wide.
    for task in linked:
        if task.id in proposed:
            await update_task(db, principal, task.id, TaskUpdate(due_at=proposed[task.id]))
        if ending:
            task.hearing_id = follow_up.id if follow_up else None
    await db.flush()
    return hearing


async def delete_hearing(db: AsyncSession, principal: Any, hearing_id: uuid.UUID) -> None:
    _require_lawyer(principal)
    hearing = await preparation.lock_hearing(db, principal.tenant_id, hearing_id)
    case = await get_case_for(db, principal, hearing.case_id)
    await planner.cancel_for_ref(db, "hearing", hearing.id)
    await calendar.remove_hearing_event(db, hearing.id)
    await db.delete(hearing)
    await add_event(db, case, "hearing_removed", f"Hearing on {fmt_date(hearing.starts_at)} removed",
                    visibility="internal", actor_type="lawyer", actor_id=principal.id)


async def list_hearings(
    db: AsyncSession, principal: Any, start: datetime | None, end: datetime | None, limit: int = 100
) -> list[dict[str, Any]]:
    stmt = select(Hearing, Case).join(Case, Case.id == Hearing.case_id)
    if principal.is_lawyer:
        stmt = stmt.where(Hearing.tenant_id == principal.tenant_id)
    else:
        stmt = stmt.where(Case.client_id == principal.id)
    if start:
        stmt = stmt.where(Hearing.starts_at >= start)
    if end:
        stmt = stmt.where(Hearing.starts_at < end)
    rows = (await db.execute(stmt.where(Hearing.status != "cancelled").order_by(Hearing.starts_at).limit(limit))).all()
    return [serialize_hearing(h, c) for h, c in rows]


# ---------------------------------------------------------------- tasks
async def validate_owner(db, tenant_id, assignee, owner_id):
    if owner_id is None:
        return
    if assignee != "lawyer":
        raise bad_request("Only practice tasks can be assigned to a team member.")
    member = await db.scalar(select(User).join(TenantMember, TenantMember.user_id == User.id).where(
        TenantMember.tenant_id == tenant_id, User.id == owner_id, User.role.in_(("lawyer", "staff")),
    ))
    if not member or not member.can_sign_in:
        raise bad_request("Choose an active member of this practice.")


async def _notify_owner(db, task, principal):
    if task.owner_id and task.owner_id != principal.id and task.status == "open":
        await notify(db, task.owner_id, kind="task.assigned", title=f"Assigned to you: {task.title}",
                     link="/lawyer/tasks?assignee=mine", tenant_id=task.tenant_id, priority=task.priority)


async def add_task(
    db: AsyncSession,
    principal: Any,
    case: Case | None,
    data: TaskCreate,
    *,
    by_assistant: bool = False,
) -> CaseTask:
    if case is None and data.client_id is None and data.assignee == "client":
        raise bad_request("Choose the client this task is for.")
    client_id = case.client_id if case is not None else data.client_id
    if case is None and client_id is not None and principal.is_lawyer:
        from app.modules.engagements.service import require_client_of_tenant

        await require_client_of_tenant(db, principal.tenant_id, client_id)
    tenant_id = case.tenant_id if case is not None else principal.tenant_id
    await validate_owner(db, tenant_id, data.assignee, data.owner_id)
    if data.expected_type:
        from app.modules.documents.analysis import DOC_TYPES
        if data.kind != "document" or data.assignee != "client" or data.expected_type not in DOC_TYPES:
            raise bad_request("Select a supported type for a client document request.")
    if data.source_document_id:
        from app.modules.documents.service import get_document_for
        if not case or not principal.is_lawyer or data.assignee != "lawyer":
            raise bad_request("Evidence links are private to case tasks for the practice.")
        source = await get_document_for(db, principal, data.source_document_id)
        if source.case_id != case.id or source.status != "ready":
            raise bad_request("Choose a processed document from this case.")
    if data.hearing_revision is not None and not data.hearing_id:
        raise bad_request("Choose the hearing for this revision.")
    if data.hearing_id:
        _require_lawyer(principal)
        hearing = await preparation.lock_hearing(db, principal.tenant_id, data.hearing_id, data.hearing_revision)
        preparation.check_link(hearing, case.id if case else None)
    task = CaseTask(
        hearing_id=data.hearing_id,
        document_id=data.source_document_id,
        tenant_id=tenant_id, owner_id=data.owner_id, expected_type=data.expected_type,
        case_id=case.id if case is not None else None,
        client_id=client_id,
        title=" ".join(data.title.split()),
        description=data.description.strip(),
        kind=data.kind,
        assignee=data.assignee,
        due_at=data.due_at,
        priority=data.priority,
        status="open",
        created_by=None if by_assistant else principal.id,
        created_by_assistant=by_assistant,
    )
    db.add(task)
    await db.flush()
    if case is not None:
        visibility = "client" if task.assignee == "client" else "internal"
        await add_event(
            db, case, "task_added",
            ("Document requested: " if task.kind == "document" and task.assignee == "client" else "Task added: ") + task.title,
            detail=(f"Due {fmt_datetime(task.due_at)} IST" if task.due_at else ""),
            visibility=visibility, actor_type="assistant" if by_assistant else "lawyer",
            actor_id=None if by_assistant else principal.id, ref_type="task", ref_id=task.id,
        )
    if task.assignee == "client" and client_id:
        await notify(
            db, client_id, kind="task.assigned",
            title=("Please share: " if task.kind == "document" else "Action needed: ") + task.title,
            body=(f"Due {fmt_datetime(task.due_at)} IST. " if task.due_at else "") + clip(task.description, 160),
            link=f"/client/cases/{case.id}?tab=tasks" if case is not None else "/client/tasks",
            tenant_id=task.tenant_id, priority=task.priority,
        )
        if principal.is_lawyer:
            await planner.plan_task(db, task, case.lead_lawyer_id if case else principal.id)
    await _notify_owner(db, task, principal)
    targets = {principal.id, task.owner_id, case.lead_lawyer_id if case else None}
    if task.assignee == "client":
        targets.add(client_id)
    publish_after_commit(db, targets, "task.updated", {"id": str(task.id)})
    return task


async def update_task(db: AsyncSession, principal: Any, task_id: uuid.UUID, data: TaskUpdate,
                      *, reviewed: uuid.UUID | None = None) -> CaseTask:
    # A hearing edit takes the same locks in hearing-then-task order.
    target = None
    if principal.is_lawyer and data.hearing_id:
        target = await preparation.lock_hearing(db, principal.tenant_id, data.hearing_id, data.hearing_revision)
    elif data.status == "open":
        # A closed task is outside the hearing review snapshot. Serialize a reopen with
        # an adjournment so it cannot be stranded on an appearance that just ended.
        visible = CaseTask.tenant_id == principal.tenant_id if principal.is_lawyer else (
            (CaseTask.client_id == principal.id) & (CaseTask.assignee == "client")
        )
        await db.scalar(select(Hearing.id).join(CaseTask, CaseTask.hearing_id == Hearing.id).where(
            CaseTask.id == task_id, visible,
        ).with_for_update(of=Hearing))
    # Serialise completion, upload and cancellation so retries cannot duplicate notifications.
    task = await db.get(CaseTask, task_id, with_for_update=True)
    if task is None:
        raise not_found("Task")
    changes = data.model_dump(exclude_unset=True, exclude={"expected_revision", "hearing_revision"})
    if principal.is_lawyer:
        if task.tenant_id != principal.tenant_id:
            raise not_found("Task")
    else:
        if task.client_id != principal.id or task.assignee != "client" or task.status == "cancelled":
            raise not_found("Task")
        if set(changes) != {"status"} or data.status not in {"open", "done"}:
            raise forbidden("You can only complete or reopen your own tasks.")

    if data.expected_revision is not None and data.expected_revision != task.revision:
        raise preparation.stale_review()
    if target:
        preparation.check_link(target, task.case_id)
    elif data.hearing_revision is not None:
        raise bad_request("Choose the hearing for this revision.")
    previous_owner = task.owner_id
    if "owner_id" in changes:
        await validate_owner(db, task.tenant_id, task.assignee, data.owner_id)
    new_status = changes.pop("status", None)
    if task.expected_type and new_status and new_status != task.status:
        if principal.is_client:
            raise forbidden("This request needs a practice review.")
        if new_status == "done":
            if not reviewed or reviewed != task.document_id:
                raise bad_request("Open the submitted file to review it.")
            from app.modules.documents.models import Document
            doc = await db.get(Document, task.document_id, with_for_update=True) if task.document_id else None
            if not doc or doc.status != "ready" or doc.tenant_id != task.tenant_id or doc.client_id != task.client_id or doc.case_id != task.case_id:
                raise bad_request("Review a processed upload before accepting this request.")
        if new_status == "open":
            task.document_id = None
    previous_due = task.due_at
    previous_status = task.status
    for field, value in changes.items():
        if value is not None or field in ("due_at", "owner_id", "hearing_id"):
            setattr(task, field, value.strip() if isinstance(value, str) else value)
    if new_status and new_status != task.status:
        if new_status == "open" and task.hearing_id:
            anchor = await db.get(Hearing, task.hearing_id)
            if not anchor or anchor.status != "scheduled":
                task.hearing_id = None
        task.status = new_status
        task.completed_at = now_utc() if new_status == "done" else None
    if not db.is_modified(task):
        return task

    case = await db.get(Case, task.case_id) if task.case_id else None
    lead = case.lead_lawyer_id if case else task.created_by
    shared = task.assignee == "client"
    status_changed = task.status != previous_status
    due_changed = task.due_at != previous_due
    if shared and (status_changed or due_changed):
        await planner.cancel_for_ref(db, "task", task.id)
        if task.status == "open" and lead and not (task.expected_type and task.document_id):
            await planner.plan_task(db, task, lead)

    labels = {"open": "Reopened", "done": "Completed", "cancelled": "Cancelled"}
    action = labels[task.status] if status_changed else "Updated"
    detail = ""
    if due_changed:
        detail = f"Due {fmt_datetime(task.due_at)} IST" if task.due_at else "Due date removed"
        if previous_due:
            detail += f" · Previously {fmt_datetime(previous_due)} IST"
    if case:
        await add_event(
            db, case, f"task_{task.status}" if status_changed else "task_updated",
            f"{action}: {task.title}", detail=detail, visibility="client" if shared else "internal",
            actor_type="client" if principal.is_client else "lawyer", actor_id=principal.id,
            ref_type="task", ref_id=task.id,
        )
    if principal.is_client and lead:
        await notify(
            db, lead, kind=f"task.{task.status}", title=f"{principal.user.full_name} {action.lower()}: {task.title}",
            link=f"/lawyer/cases/{case.id}?tab=tasks" if case else "/lawyer/tasks", tenant_id=task.tenant_id,
        )
    elif shared and principal.is_lawyer:
        await notify(
            db, task.client_id, kind="task.updated", title=f"{action}: {task.title}", body=detail,
            link=f"/client/cases/{case.id}?tab=tasks" if case else "/client/tasks", tenant_id=task.tenant_id,
        )
    if previous_owner != task.owner_id:
        await _notify_owner(db, task, principal)
    elif due_changed and task.owner_id and task.owner_id != principal.id and task.status == "open":
        await notify(db, task.owner_id, kind="task.updated", title=f"Deadline changed: {task.title}",
                     body=detail, link="/lawyer/tasks?assignee=mine", tenant_id=task.tenant_id)
    targets = {principal.id, lead, previous_owner, task.owner_id}
    if shared:
        targets.add(task.client_id)
    publish_after_commit(db, targets, "task.updated", {"id": str(task.id)})
    return task


async def list_tasks(
    db: AsyncSession, principal: Any, *, status: str | None, assignee: str | None, limit: int = 200, actionable: bool = False
) -> list[dict[str, Any]]:
    stmt = select(CaseTask, Case.title).outerjoin(Case, Case.id == CaseTask.case_id)
    if principal.is_lawyer:
        stmt = stmt.where(CaseTask.tenant_id == principal.tenant_id)
        if assignee:
            stmt = stmt.where(CaseTask.assignee == assignee)
    else:
        stmt = stmt.where(CaseTask.client_id == principal.id, CaseTask.assignee == "client")
    if actionable:
        stmt = stmt.where(~CaseTask.awaiting_review)
    if status:
        stmt = stmt.where(CaseTask.status == status)
    else:
        stmt = stmt.where(CaseTask.status != "cancelled")
    rows = (
        await db.execute(stmt.order_by(CaseTask.status, CaseTask.due_at.asc().nulls_last(), CaseTask.created_at.desc()).limit(limit))
    ).all()
    return [serialize_task(t, title) for t, title in rows]


# ---------------------------------------------------------------- notes
async def add_note(db: AsyncSession, principal: Any, case: Case, data: NoteCreate) -> CaseNote:
    _require_lawyer(principal)
    note = CaseNote(
        tenant_id=case.tenant_id, case_id=case.id, author_id=principal.id,
        body=data.body.strip(), visibility=data.visibility, source=data.source,
    )
    db.add(note)
    await db.flush()
    if note.visibility == "client":
        await add_event(
            db, case, "note_shared", "Your lawyer shared an update", detail=clip(note.body, 600),
            actor_type="lawyer", actor_id=principal.id, ref_type="note", ref_id=note.id,
        )
        await notify(
            db, case.client_id, kind="case.note", title=f"Update on {case.title}", body=clip(note.body, 180),
            link=f"/client/cases/{case.id}", tenant_id=case.tenant_id,
        )
    else:
        case.updated_at = now_utc()
        memory.schedule_brief(db, case.id)
    memory.index_after_commit(db, "note", note.id)
    return note


async def delete_note(db: AsyncSession, principal: Any, note_id: uuid.UUID) -> None:
    _require_lawyer(principal)
    note = await db.get(CaseNote, note_id)
    if note is None or note.tenant_id != principal.tenant_id:
        raise not_found("Note")
    await memory.delete_source(db, "note", note.id)
    await db.delete(note)
