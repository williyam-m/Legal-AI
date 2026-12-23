from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.core.database import commit
from app.core.deps import DB, CurrentUser, LawyerUser
from app.core.timeutil import ensure_aware
from app.modules.cases import billing, board, contracts, court_records, dispatch, docket, screening, service, workflows, workspace
from app.modules.cases.schemas import (
    CaseCreate,
    CaseUpdate,
    HearingCreate,
    HearingUpdate,
    NoteCreate,
    TaskCreate,
    TaskUpdate,
)
from app.modules.memory import service as memory

router = APIRouter(tags=["cases"])
router.include_router(court_records.router)
router.include_router(billing.router)
router.include_router(board.router)
router.include_router(contracts.router)
router.include_router(dispatch.router)
router.include_router(docket.router)
router.include_router(workflows.router)


@router.get("/cases")
async def list_cases(
    principal: CurrentUser,
    db: DB,
    status: str | None = Query(default=None, max_length=16),
    q: str | None = Query(default=None, max_length=100),
    client_id: uuid.UUID | None = None,
    practice_area: str | None = Query(default=None, max_length=48),
) -> list[dict]:
    return await service.list_cases(
        db, principal, status=status, q=(q or "").strip() or None, client_id=client_id, practice_area=practice_area
    )


@router.post("/cases", status_code=201)
async def create_case(body: CaseCreate, principal: LawyerUser, db: DB) -> dict:
    case = await service.create_case(db, principal, body)
    await commit(db)
    return await service.case_detail(db, principal, case)


@router.get("/cases/{case_id}")
async def get_case(case_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    return await service.case_detail(db, principal, case)


@router.patch("/cases/{case_id}")
async def update_case(case_id: uuid.UUID, body: CaseUpdate, principal: LawyerUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    await service.update_case(db, principal, case, body)
    await commit(db)
    return await service.case_detail(db, principal, case)


@router.get("/cases/{case_id}/timeline")
async def timeline(
    case_id: uuid.UUID, principal: CurrentUser, db: DB, before: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict]:
    case = await service.get_case_for(db, principal, case_id)
    return await service.timeline(db, principal, case, ensure_aware(before), limit)


@router.get("/cases/{case_id}/brief")
async def brief(case_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    return {"brief": await memory.brief_payload(db, case, for_lawyer=principal.is_lawyer)}


@router.post("/cases/{case_id}/brief/refresh")
async def refresh_brief(case_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    await memory.refresh_brief(db, case.id, force=True)
    await commit(db)
    return {"brief": await memory.brief_payload(db, case, for_lawyer=True)}


@router.get("/cases/{case_id}/memory")
async def search_memory(
    case_id: uuid.UUID, principal: CurrentUser, db: DB, q: str = Query(min_length=2, max_length=300)
) -> list[dict]:
    case = await service.get_case_for(db, principal, case_id)
    items = await memory.search(
        db, tenant_id=case.tenant_id, query=q, case_id=case.id, client_id=case.client_id,
        client_visible=not principal.is_lawyer, limit=8,
    )
    for it in items:
        it.pop("score", None)
    return items


# ---------------------------------------------------------------- hearings
@router.get("/hearings")
async def hearings(
    principal: CurrentUser, db: DB, start: datetime | None = None, end: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[dict]:
    return await service.list_hearings(db, principal, ensure_aware(start), ensure_aware(end), limit)


@router.post("/cases/{case_id}/hearings", status_code=201)
async def add_hearing(case_id: uuid.UUID, body: HearingCreate, principal: LawyerUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    hearing = await service.add_hearing(db, principal, case, body)
    await commit(db)
    return service.serialize_hearing(hearing, case)


@router.patch("/hearings/{hearing_id}")
async def update_hearing(hearing_id: uuid.UUID, body: HearingUpdate, principal: LawyerUser, db: DB) -> dict:
    hearing = await service.update_hearing(db, principal, hearing_id, body)
    await commit(db)
    return service.serialize_hearing(hearing)


@router.delete("/hearings/{hearing_id}", status_code=204)
async def delete_hearing(hearing_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    await service.delete_hearing(db, principal, hearing_id)
    await commit(db)
    return Response(status_code=204)


# ---------------------------------------------------------------- tasks
@router.post("/conflicts/search")
async def conflicts(body: screening.PartySearch, principal: LawyerUser, db: DB) -> dict:
    return await screening.conflicts(db, principal, body)


@router.get("/tasks/document-types")
async def document_types(principal: LawyerUser) -> dict:
    from app.modules.documents.analysis import DOC_TYPES

    return DOC_TYPES


@router.post("/tasks/{task_id}/review")
async def review_submission(task_id: uuid.UUID, body: screening.SubmissionReview, principal: LawyerUser, db: DB) -> dict:
    task = await screening.review_submission(db, principal, task_id, body)
    await commit(db)
    return service.serialize_task(task)


@router.post("/tasks/cases")
async def task_cases(body: workspace.CaseLookup, principal: LawyerUser, db: DB) -> dict:
    return await workspace.task_cases(db, principal, body)


@router.post("/tasks/search")
async def search_tasks(body: workspace.TaskSearch, principal: CurrentUser, db: DB) -> dict:
    # Keep potentially sensitive client names and query terms out of access log URLs.
    return await workspace.search_tasks(db, principal, body)


@router.get("/cases/{case_id}/task-hearings")
async def task_hearings(case_id: uuid.UUID, principal: LawyerUser, db: DB) -> list[dict]:
    case = await service.get_case_for(db, principal, case_id)
    return await workspace.scheduled_hearings(db, case)


@router.get("/tasks/hearings")
async def hearing_preparation(
    principal: CurrentUser, db: DB, page: int = Query(1, ge=1, le=100000), limit: int = Query(12, ge=1, le=50),
) -> dict:
    return await workspace.hearing_preparation(db, principal, page, limit)


@router.get("/tasks")
async def tasks(
    principal: CurrentUser, db: DB, status: str | None = Query(default=None, max_length=16),
    assignee: str | None = Query(default=None, max_length=16),
) -> list[dict]:
    return await service.list_tasks(db, principal, status=status, assignee=assignee)


@router.post("/tasks", status_code=201)
async def add_general_task(body: TaskCreate, principal: LawyerUser, db: DB) -> dict:
    task = await service.add_task(db, principal, None, body)
    await commit(db)
    return service.serialize_task(task)


@router.post("/cases/{case_id}/tasks", status_code=201)
async def add_task(case_id: uuid.UUID, body: TaskCreate, principal: LawyerUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    task = await service.add_task(db, principal, case, body)
    await commit(db)
    return service.serialize_task(task, case.title)


@router.patch("/tasks/{task_id}")
async def update_task(task_id: uuid.UUID, body: TaskUpdate, principal: CurrentUser, db: DB) -> dict:
    task = await service.update_task(db, principal, task_id, body)
    await commit(db)
    return service.serialize_task(task)


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    await service.update_task(db, principal, task_id, TaskUpdate(status="cancelled"))
    await commit(db)
    return Response(status_code=204)


# ---------------------------------------------------------------- notes
@router.post("/cases/{case_id}/notes", status_code=201)
async def add_note(case_id: uuid.UUID, body: NoteCreate, principal: LawyerUser, db: DB) -> dict:
    case = await service.get_case_for(db, principal, case_id)
    note = await service.add_note(db, principal, case, body)
    await commit(db)
    return service.serialize_note(note, principal.user.full_name)


@router.delete("/notes/{note_id}", status_code=204)
async def delete_note(note_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    await service.delete_note(db, principal, note_id)
    await commit(db)
    return Response(status_code=204)
