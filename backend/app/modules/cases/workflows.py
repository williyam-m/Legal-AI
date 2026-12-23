"""Reusable team templates. Launches use normal task checks, reminders and visibility."""
import uuid
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select

from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import bad_request, forbidden, not_found
from app.core.timeutil import IST
from app.modules.cases import preparation, service
from app.modules.cases.models import Case, CaseTask
from app.modules.cases.operations_models import Contract, PracticeTemplate, WorkflowRun
from app.modules.cases.schemas import TaskCreate

router = APIRouter(tags=["workflows"])
Column = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Kind = Literal["workflow", "prompt", "table"]


class Step(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    title: str = Field(min_length=2, max_length=200)
    days: int = Field(ge=-730, le=730)
    kind: Literal["document", "filing", "payment", "callback", "other"] = "other"
    priority: Literal["normal", "high"] = "normal"
    assignee: Literal["lawyer", "client"] = "lawyer"


class Template(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    name: str = Field(min_length=2, max_length=100)
    kind: Kind
    steps: list[Step] = Field(default_factory=list, max_length=15)
    prompt: str = Field(default="", max_length=2000)
    columns: list[Column] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def validate_template(self):
        if not {"workflow": self.steps, "prompt": self.prompt, "table": self.columns}[self.kind]:
            raise ValueError("Add content to the template.")
        if len(set(c.casefold() for c in self.columns)) != len(self.columns):
            raise ValueError("Use distinct column names.")
        return self


class Launch(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    request_id: uuid.UUID
    name: str = Field(min_length=2, max_length=100)
    steps: list[Step] = Field(min_length=1, max_length=15)
    anchor: date = Field(ge=date(1901, 1, 1), le=date(9996, 1, 1))
    owner_id: uuid.UUID | None = None
    hearing_id: uuid.UUID | None = None
    hearing_revision: int | None = Field(default=None, ge=1)
    contract_id: uuid.UUID | None = None
    confirm_client: bool = False


@router.get("/practice-templates")
async def templates(kind: Kind, principal: LawyerUser, db: DB):
    rows = await db.scalars(select(PracticeTemplate).where(
        PracticeTemplate.tenant_id == principal.tenant_id, PracticeTemplate.kind == kind
    ).order_by(PracticeTemplate.created_at.desc()))
    return [{"id": row.id, **row.content, "can_delete": row.author_id == principal.id or principal.is_owner}
            for row in rows if row.content]


@router.post("/practice-templates", status_code=201)
async def save_template(body: Template, principal: LawyerUser, db: DB):
    row = PracticeTemplate(tenant_id=principal.tenant_id, author_id=principal.id, kind=body.kind,
                           content=body.model_dump(mode="json"))
    db.add(row)
    await commit(db)
    return {"id": row.id}


@router.delete("/practice-templates/{template_id}")
async def remove(template_id: uuid.UUID, principal: LawyerUser, db: DB):
    row = await db.get(PracticeTemplate, template_id)
    if not row or row.tenant_id != principal.tenant_id:
        raise not_found("Template")
    if row.author_id != principal.id and not principal.is_owner:
        raise forbidden()
    await db.delete(row)
    await commit(db)
    return {"removed": True}


@router.post("/cases/{case_id}/workflows")
async def launch(case_id: uuid.UUID, body: Launch, principal: LawyerUser, db: DB):
    if body.hearing_id:
        if not body.hearing_revision:
            raise bad_request("Confirm the current hearing date.")
        hearing = await preparation.lock_hearing(db, principal.tenant_id, body.hearing_id, body.hearing_revision)
        preparation.check_link(hearing, case_id)
        if hearing.starts_at.astimezone(IST).date() != body.anchor:
            raise bad_request("Use the date of the selected hearing.")
    case = await db.scalar(select(Case).where(
        Case.id == case_id, Case.tenant_id == principal.tenant_id).with_for_update())
    if not case:
        raise not_found("Case")
    existing = await db.scalar(select(WorkflowRun.id).where(
        WorkflowRun.case_id == case.id, WorkflowRun.request_id == body.request_id))
    if existing:
        return {"id": existing, "replayed": True}
    if case.status == "closed":
        raise bad_request("Reopen the case before starting a workflow.")
    if body.contract_id and not await db.scalar(select(Contract.id).where(
        Contract.id == body.contract_id, Contract.case_id == case.id, Contract.stage != "archived"
    )):
        raise not_found("Active contract")
    if not body.confirm_client and any(step.assignee == "client" for step in body.steps):
        raise bad_request("Confirm the tasks that will be sent to the client.")
    ids = []
    for step in body.steps:
        task = await service.add_task(db, principal, case, TaskCreate(
            title=step.title, kind=step.kind, priority=step.priority, assignee=step.assignee,
            due_at=datetime.combine(body.anchor + timedelta(days=step.days), time(17), IST),
            owner_id=body.owner_id if step.assignee == "lawyer" else None,
            hearing_id=body.hearing_id, hearing_revision=body.hearing_revision,
        ))
        ids.append(str(task.id))
    row = WorkflowRun(case_id=case.id, request_id=body.request_id, contract_id=body.contract_id,
                      record={"name": body.name, "actor": principal.user.full_name,
                              "anchor": body.anchor.isoformat(), "tasks": ids})
    db.add(row)
    await commit(db)
    return {"id": row.id, "replayed": False}


@router.get("/cases/{case_id}/workflows")
async def runs(case_id: uuid.UUID, principal: LawyerUser, db: DB, contract_id: uuid.UUID | None = None):
    await service.get_case_for(db, principal, case_id)
    stmt = select(WorkflowRun).where(WorkflowRun.case_id == case_id)
    if contract_id:
        stmt = stmt.where(WorkflowRun.contract_id == contract_id)
    rows = (await db.scalars(stmt.order_by(WorkflowRun.created_at.desc()))).all()
    tasks = await db.execute(select(CaseTask.id, CaseTask.title, CaseTask.status, CaseTask.due_at,
        CaseTask.assignee).where(CaseTask.tenant_id == principal.tenant_id, CaseTask.case_id == case_id))
    by_id = {str(t.id): dict(t) for t in tasks.mappings()}
    return [{"id": row.id, "created_at": row.created_at, **row.record,
             "tasks": [by_id[i] for i in row.record["tasks"] if i in by_id]} for row in rows if row.record]
