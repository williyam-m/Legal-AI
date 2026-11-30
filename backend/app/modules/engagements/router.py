from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from app.core.database import commit
from app.core.deps import DB, ClientUser, CurrentUser, LawyerUser
from app.core.ratelimit import rate_limit
from app.modules.engagements import service
from app.modules.engagements.schemas import AddClient, ConsultationRequest, Decline, Respond

router = APIRouter(tags=["engagements"])


@router.get("/engagements")
async def list_engagements(
    principal: CurrentUser, db: DB, status: str | None = Query(default=None, max_length=16)
) -> list[dict]:
    return await service.list_for(db, principal, status)


@router.post("/engagements", status_code=201, dependencies=[rate_limit("engagement", 20, 3600)])
async def request_consultation(body: ConsultationRequest, principal: ClientUser, db: DB) -> dict:
    engagement = await service.request_consultation(db, principal.user, body)
    await commit(db)
    return service.serialize(engagement)


@router.post("/engagements/{engagement_id}/accept")
async def accept(engagement_id: uuid.UUID, body: Respond, principal: LawyerUser, db: DB) -> dict:
    e = await service.accept(db, principal, engagement_id, body.message)
    await commit(db)
    return service.serialize(e)


@router.post("/engagements/{engagement_id}/decline")
async def decline(engagement_id: uuid.UUID, body: Decline, principal: LawyerUser, db: DB) -> dict:
    e = await service.decline(db, principal, engagement_id, body.reason)
    await commit(db)
    return service.serialize(e)


@router.post("/engagements/{engagement_id}/close")
async def close(engagement_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    e = await service.close(db, principal, engagement_id)
    await commit(db)
    return service.serialize(e)


@router.post("/engagements/{engagement_id}/withdraw")
async def withdraw(engagement_id: uuid.UUID, principal: ClientUser, db: DB) -> dict:
    e = await service.withdraw(db, principal.id, engagement_id)
    await commit(db)
    return service.serialize(e)


@router.get("/clients")
async def clients(principal: LawyerUser, db: DB, q: str | None = Query(default=None, max_length=100)) -> list[dict]:
    return await service.clients_overview(db, principal, (q or "").strip() or None)


@router.post("/clients", status_code=201)
async def add_client(body: AddClient, principal: LawyerUser, db: DB) -> dict:
    result = await service.add_client(db, principal, body)
    await commit(db)
    return result


@router.get("/clients/{client_id}")
async def client_detail(client_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    return await service.client_detail(db, principal, client_id)
