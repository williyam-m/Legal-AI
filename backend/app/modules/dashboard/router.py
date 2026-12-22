"""Home-screen summaries for lawyers and clients."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.deps import DB, CurrentUser
from app.core.timeutil import IST, now_ist, now_utc
from app.modules.assistant.models import AssistantAction, Outreach
from app.modules.assistant.service import ACTION_LABELS, get_config, live_status
from app.modules.calendar import service as calendar
from app.modules.cases import service as cases
from app.modules.cases.models import Case, CaseTask
from app.modules.cases.workspace import task_scope
from app.modules.chat.service import unread_total
from app.modules.engagements.models import Engagement

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard")
async def dashboard(principal: CurrentUser, db: DB) -> dict:
    now = now_utc()
    today = now_ist().replace(hour=0, minute=0, second=0, microsecond=0)
    week_end = today + timedelta(days=7)
    events = await calendar.list_events(db, principal, today.astimezone(IST), week_end)
    upcoming = [e for e in events if e["ends_at"] > now]
    tasks = await cases.list_tasks(db, principal, status="open",
                                   assignee="lawyer" if principal.is_lawyer else "client", limit=8, actionable=True)
    my_cases = await cases.list_cases(db, principal, status="active", limit=6)
    data = {
        "today": [e for e in upcoming if e["starts_at"] < today + timedelta(days=1)],
        "upcoming": upcoming[:8],
        "next_hearing": next((e for e in upcoming if e["kind"] == "hearing" and e["starts_at"] >= now), None),
        "cases": my_cases,
        "unread_messages": await unread_total(db, principal.id),
    }
    if principal.is_lawyer:
        tid = principal.tenant_id
        open_cases = await db.scalar(select(func.count()).select_from(Case).where(Case.tenant_id == tid, Case.status != "closed"))
        requests = await db.scalar(select(func.count()).select_from(Engagement).where(
            Engagement.tenant_id == tid, Engagement.status == "requested"))
        clients = await db.scalar(select(func.count(func.distinct(Engagement.client_id))).where(
            Engagement.tenant_id == tid, Engagement.status == "active"))
        overdue = await db.scalar(select(func.count()).select_from(CaseTask).where(
            CaseTask.tenant_id == tid, CaseTask.status == "open", CaseTask.assignee == "lawyer", CaseTask.due_at < now))
        hearings_week = sum(1 for e in events if e["kind"] == "hearing")
        handled = await db.scalar(select(func.count()).select_from(AssistantAction).where(
            AssistantAction.lawyer_id == principal.id, AssistantAction.created_at > now - timedelta(days=7)))
        reminders = await db.scalar(select(func.count()).select_from(Outreach).where(
            Outreach.lawyer_id == principal.id, Outreach.status == "scheduled"))
        recent = (await db.scalars(
            select(AssistantAction).where(AssistantAction.lawyer_id == principal.id)
            .order_by(AssistantAction.created_at.desc()).limit(5)
        )).all()
        cfg = await get_config(db, principal.id)
        data.update({
            "stats": {
                "open_cases": open_cases or 0, "pending_requests": requests or 0, "active_clients": clients or 0,
                "hearings_this_week": hearings_week, "overdue_tasks": overdue or 0,
                "assistant_actions_week": handled or 0, "scheduled_reminders": reminders or 0,
            },
            "tasks": tasks,
            "assistant": {
                "name": cfg.persona.name, "enabled": cfg.enabled, "status": await live_status(db, principal.id, cfg),
                "recent": [{"id": a.id, "label": ACTION_LABELS.get(a.action, a.action), "summary": a.summary,
                            "created_at": a.created_at} for a in recent],
            },
        })
    else:
        lawyers = await db.scalar(select(func.count(func.distinct(Engagement.lawyer_id))).where(
            Engagement.client_id == principal.id, Engagement.status == "active"))
        pending = await db.scalar(select(func.count()).select_from(Engagement).where(
            Engagement.client_id == principal.id, Engagement.status == "requested"))
        open_tasks = await db.scalar(select(func.count()).select_from(CaseTask).where(
            task_scope(principal), CaseTask.status == "open", ~CaseTask.awaiting_review))
        active_cases = await db.scalar(select(func.count()).select_from(Case).where(
            Case.client_id == principal.id, Case.status != "closed"))
        data.update({
            "stats": {"active_cases": active_cases, "my_lawyers": lawyers or 0, "pending_requests": pending or 0,
                      "things_to_do": open_tasks},
            "tasks": tasks,
        })
    return data
