"""Read models for the practice and client task lists and hearing preparation."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import Principal
from app.core.text import like_escape
from app.core.timeutil import now_utc, to_ist
from app.modules.auth.models import User
from app.modules.calendar.models import CalendarEvent
from app.modules.cases.models import Case, CaseTask, Hearing
from app.modules.cases.service import serialize_task


class TaskSearch(BaseModel):
    model_config = {"extra": "forbid"}

    view: Literal["open", "overdue", "today", "upcoming", "undated", "done"] = "open"
    assignee: Literal["lawyer", "client", "mine"] | None = None
    case_id: uuid.UUID | None = None
    high_only: bool = False
    q: str = Field(default="", max_length=100)
    page: int = Field(default=1, ge=1, le=100000)
    limit: int = Field(default=25, ge=1, le=100)


class CaseLookup(BaseModel):
    q: str = Field(default="", max_length=100)


async def task_cases(db: AsyncSession, principal: Principal, filters: CaseLookup) -> dict:
    """A narrow case picker, without loading entire case files or contact details."""
    upcoming = (
        select(func.min(Hearing.starts_at))
        .where(Hearing.case_id == Case.id, Hearing.status == "scheduled", Hearing.starts_at >= now_utc())
        .correlate(Case).scalar_subquery()
    )
    stmt = (
        select(Case.id, Case.title, Case.case_number, User.full_name.label("client_name"),
               upcoming.label("next_hearing_at"))
        .join(User, User.id == Case.client_id)
        .where(Case.tenant_id == principal.tenant_id, Case.status != "closed")
    )
    if q := filters.q.strip():
        pattern = f"%{like_escape(q)}%"
        stmt = stmt.where(or_(Case.title.ilike(pattern), Case.case_number.ilike(pattern),
                              Case.cnr_number.ilike(pattern), User.full_name.ilike(pattern)))
    rows = (await db.execute(stmt.order_by(Case.updated_at.desc(), Case.id).limit(31))).mappings().all()
    return {"items": [dict(row) for row in rows[:30]], "has_more": len(rows) > 30}


def task_scope(principal: Principal):
    if principal.is_lawyer:
        return CaseTask.tenant_id == principal.tenant_id
    return and_(CaseTask.client_id == principal.id, CaseTask.assignee == "client")


def _views(now: datetime):
    # Disjoint deadline buckets. A deadline earlier today has already become overdue.
    tomorrow = to_ist(now).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    pending = CaseTask.status == "open"
    due = CaseTask.due_at
    return {
        "open": pending,
        "overdue": and_(pending, due < now),
        "today": and_(pending, due >= now, due < tomorrow),
        "upcoming": and_(pending, due >= tomorrow, due < tomorrow + timedelta(days=7)),
        "undated": and_(pending, due.is_(None)),
        "done": CaseTask.status == "done",
    }


async def search_tasks(db: AsyncSession, principal: Principal, filters: TaskSearch) -> dict:
    now = now_utc()
    views = _views(now)
    # No client name or case fields are joined from a different practice.
    stmt = (
        select(CaseTask, Case.title, Case.case_number, User.full_name)
        .outerjoin(Case, and_(Case.id == CaseTask.case_id, Case.tenant_id == CaseTask.tenant_id,
                              Case.client_id == CaseTask.client_id))
        .outerjoin(User, User.id == CaseTask.client_id)
        .where(task_scope(principal), CaseTask.status.in_(("open", "done")))
    )
    if filters.assignee == "mine":
        stmt = stmt.where(CaseTask.owner_id == principal.id)
    elif filters.assignee:
        stmt = stmt.where(CaseTask.assignee == filters.assignee)
    if filters.case_id:
        stmt = stmt.where(CaseTask.case_id == filters.case_id)
    if filters.high_only:
        stmt = stmt.where(CaseTask.priority == "high")
    if q := filters.q.strip():
        pattern = f"%{like_escape(q)}%"
        stmt = stmt.where(or_(CaseTask.title.ilike(pattern), Case.title.ilike(pattern),
                              Case.case_number.ilike(pattern), User.full_name.ilike(pattern)))

    # Count in SQL before paging. Encrypted descriptions are only fetched for the selected page.
    totals = stmt.with_only_columns(
        *(func.count().filter(expr).label(name) for name, expr in views.items()),
        maintain_column_froms=True,
    )
    counts = dict((await db.execute(totals)).mappings().one())
    total = counts[filters.view]
    page = min(filters.page, max(1, (total + filters.limit - 1) // filters.limit))
    order = (CaseTask.completed_at.desc().nulls_last(),) if filters.view == "done" else (
        CaseTask.due_at.asc().nulls_last(), (CaseTask.priority == "high").desc(),
    )
    rows = await db.execute(
        stmt.where(views[filters.view]).order_by(*order, CaseTask.created_at.desc(), CaseTask.id)
        .limit(filters.limit).offset((page - 1) * filters.limit)
    )
    items = [
        {**serialize_task(task, title, now=now), "case_number": number,
         "client_name": client if principal.is_lawyer else None}
        for task, title, number, client in rows
    ]
    return {"items": items, "counts": counts, "page": page, "limit": filters.limit,
            "total": total, "as_of": now}


async def hearing_preparation(db: AsyncSession, principal: Principal, page: int, limit: int) -> dict:
    """Scheduled hearings and open work on their matters. Never infer legal deadlines."""
    now = now_utc()
    until = now + timedelta(days=14)
    scope = Case.tenant_id == principal.tenant_id if principal.is_lawyer else Case.client_id == principal.id
    stmt = (
        select(Hearing.id, Hearing.case_id, Hearing.starts_at, Hearing.ends_at, Hearing.court_hall,
               Hearing.purpose, Hearing.client_must_attend, Case.title, Case.case_number,
               func.coalesce(Hearing.court_name, Case.court_name).label("court"),
               Case.lead_lawyer_id, Case.client_id, Case.tenant_id)
        .join(Case, and_(Case.id == Hearing.case_id, Case.tenant_id == Hearing.tenant_id))
        .where(scope, Hearing.status == "scheduled", Hearing.starts_at >= now, Hearing.starts_at < until)
    )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    page = min(page, max(1, (total + limit - 1) // limit))
    hearings = stmt.order_by(Hearing.starts_at, Hearing.id).limit(limit).offset((page - 1) * limit).cte()
    h = hearings.c
    tasks = (
        select(h.id, func.count().label("pending"),
               func.count().filter(CaseTask.due_at < now).label("overdue"),
               func.count().filter(CaseTask.due_at >= h.starts_at).label("due_after"),
               func.count().filter(CaseTask.due_at.is_(None)).label("undated"),
               func.count().filter(CaseTask.assignee == "client", CaseTask.kind == "document").label("documents"))
        .join(CaseTask, and_(CaseTask.case_id == h.case_id, CaseTask.tenant_id == h.tenant_id))
        .where(task_scope(principal), CaseTask.status == "open").group_by(h.id).subquery()
    )
    columns = [h.id, h.case_id, h.starts_at, h.court, h.court_hall, h.purpose, h.client_must_attend,
               h.title, h.case_number]
    if principal.is_lawyer:
        overlap = select(CalendarEvent.id).where(
            CalendarEvent.tenant_id == h.tenant_id, CalendarEvent.owner_id == h.lead_lawyer_id,
            CalendarEvent.status != "cancelled", CalendarEvent.hearing_id.is_distinct_from(h.id),
            CalendarEvent.starts_at < func.coalesce(h.ends_at, h.starts_at + timedelta(hours=1)),
            CalendarEvent.ends_at > h.starts_at,
        ).exists()
        columns.append(overlap.label("overlap"))
    rows = await db.execute(
        select(*columns, *(func.coalesce(col, 0).label(col.key) for col in tasks.c if col.key != "id"))
        .select_from(hearings).outerjoin(tasks, tasks.c.id == h.id).order_by(h.starts_at, h.id)
    )
    return {"items": [dict(row) for row in rows.mappings()], "total": total,
            "page": page, "limit": limit, "as_of": now, "until": until}
