"""Stage board with case activity and open work, scoped to the signed-in practice."""
from datetime import timedelta
import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import AppError, not_found
from app.core.text import like_escape
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.cases import service
from app.modules.cases.models import Case, CaseEvent, CaseTask
from app.modules.cases.schemas import CaseUpdate
from app.modules.chat.models import Conversation
from app.modules.india.catalog import TRACKS, stage_label, track_stages

router = APIRouter(prefix="/cases", tags=["case board"])


class Board(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    query: str = Field(default="", max_length=100)
    practice_area: str = Field(default="", max_length=48)
    mine: bool = False
    quiet_days: int = Field(default=0, ge=0, le=365)
    page: int = Field(default=1, ge=1, le=100000)


class Advance(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    current: str = Field(min_length=1, max_length=64)
    target: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=1000)


def progress(track, stage):
    steps = track_stages(track)
    index = next((i for i, s in enumerate(steps) if s["key"] == stage), len(steps))
    following = steps[index + 1] if index + 1 < len(steps) else None
    return {"step": index + 1 if index < len(steps) else 0,
            "next": {"key": following["key"], "label": following["label"]} if following else None}


@router.post("/board")
async def board(body: Board, principal: LawyerUser, db: DB):
    now = now_utc()
    tenant = principal.tenant_id
    lead = aliased(User)
    last_event = (select(func.max(CaseEvent.created_at)).where(
        CaseEvent.case_id == Case.id, CaseEvent.tenant_id == tenant).correlate(Case).scalar_subquery())
    chats = (select(Conversation.case_id, func.max(Conversation.last_message_at).label("last_message"))
             .where(Conversation.tenant_id == tenant, Conversation.case_id.is_not(None))
             .group_by(Conversation.case_id).subquery())
    last = func.greatest(Case.updated_at, last_event, chats.c.last_message)
    stmt = (select(Case.id, Case.title, Case.case_number, Case.status, Case.priority, Case.track, Case.stage,
                   last.label("activity"), User.full_name.label("client"), lead.full_name.label("lawyer"),
                   Case.lead_lawyer_id)
            .join(User, Case.client_id == User.id).join(lead, Case.lead_lawyer_id == lead.id)
            .outerjoin(chats, chats.c.case_id == Case.id)
            .where(Case.tenant_id == tenant, Case.status != "closed"))
    if body.mine:
        stmt = stmt.where(Case.lead_lawyer_id == principal.id)
    if body.practice_area:
        stmt = stmt.where(Case.practice_area == body.practice_area)
    if body.query:
        pattern = f"%{like_escape(body.query)}%"
        stmt = stmt.where(or_(*(c.ilike(pattern) for c in (
            Case.title, Case.case_number, Case.cnr_number, Case.opposing_party, User.full_name, lead.full_name))))
    if body.quiet_days:
        stmt = stmt.where(last <= now - timedelta(days=body.quiet_days))
    cases = (await db.execute(stmt.order_by(last, Case.id).offset((body.page - 1) * 60).limit(61))).all()
    ids = [row.id for row in cases[:60]]
    work = {}
    if ids:
        summary = select(CaseTask.case_id, func.count(CaseTask.id),
                         func.count(CaseTask.id).filter(~CaseTask.awaiting_review, CaseTask.due_at < now),
                         func.min(CaseTask.due_at).filter(~CaseTask.awaiting_review)).where(
            CaseTask.case_id.in_(ids), CaseTask.tenant_id == tenant, CaseTask.status == "open").group_by(CaseTask.case_id)
        work = {cid: (count, overdue, due) for cid, count, overdue, due in await db.execute(summary)}
    items = []
    for row in cases[:60]:
        count, overdue, due = work.get(row.id, (0, 0, None))
        items.append({**row._mapping, **progress(row.track, row.stage),
                      "track_label": TRACKS.get(row.track, TRACKS["advisory"])["label"],
                      "stage_label": stage_label(row.track, row.stage),
                      "quiet_days": max(0, (now - row.activity).days),
                      "open_tasks": count, "overdue": overdue, "due": due})
    return {"items": items, "more": len(cases) > 60}


@router.post("/{case_id}/advance")
async def advance(case_id: uuid.UUID, body: Advance, principal: LawyerUser, db: DB):
    case = await db.scalar(select(Case).where(
        Case.id == case_id, Case.tenant_id == principal.tenant_id).with_for_update().execution_options(populate_existing=True))
    if not case:
        raise not_found("Case")
    step = progress(case.track, case.stage)["next"]
    if case.status != "open" or case.stage != body.current or not step or step["key"] != body.target:
        raise AppError(409, "stage_changed", "The case or its next stage changed. Refresh the board to review it.")
    await service.update_case(db, principal, case, CaseUpdate(stage=body.target, stage_note=body.note))
    await commit(db)
    return {"stage": case.stage}
