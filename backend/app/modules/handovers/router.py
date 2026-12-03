from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.database import commit
from app.core.deps import DB, ClientUser, CurrentUser, LawyerUser
from app.core.ratelimit import rate_limit
from app.modules.auth.schemas import clean_name, normalize_phone
from app.modules.handovers import service

router = APIRouter(tags=["handovers"])


class HandoverCreate(BaseModel):
    client_id: uuid.UUID
    to_user_id: uuid.UUID
    note: str = Field(default="", max_length=4000)
    request_id: uuid.UUID | None = None


class SwitchRequest(BaseModel):
    lawyer_id: uuid.UUID
    prefer: Literal["lawyer", "support", "any"] = "any"
    reason: str = Field(default="", max_length=2000)


class Cancel(BaseModel):
    reason: str | None = Field(default=None, max_length=2000)


class MemberCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = None
    role: Literal["lawyer", "staff"] = "staff"

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)


@router.get("/team")
async def team(principal: LawyerUser, db: DB) -> list[dict]:
    return await service.team(db, principal.tenant_id)


@router.post("/team", status_code=201, dependencies=[rate_limit("team", 30, 3600)])
async def add_member(body: MemberCreate, principal: LawyerUser, db: DB) -> dict:
    result = await service.add_member(db, principal, body)
    await commit(db)
    return result


@router.get("/clients/{client_id}/handover")
async def handover_preview(client_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    return await service.preview(db, principal, client_id)


@router.get("/handovers")
async def list_handovers(
    principal: CurrentUser, db: DB,
    status: Literal["requested", "completed", "cancelled"] | None = Query(default=None),
    client_id: uuid.UUID | None = None,
) -> list[dict]:
    return await service.list_for(db, principal, status, client_id)


@router.post("/handovers", status_code=201)
async def hand_over(body: HandoverCreate, principal: LawyerUser, db: DB) -> dict:
    record = await service.hand_over(
        db, principal, client_id=body.client_id, to_user_id=body.to_user_id, note=body.note, request_id=body.request_id,
    )
    await commit(db)
    return (await service.serialize_many(db, [record], for_practice=True))[0]


@router.post("/handovers/request", status_code=201, dependencies=[rate_limit("handover-request", 10, 3600)])
async def request_switch(body: SwitchRequest, principal: ClientUser, db: DB) -> dict:
    record = await service.request_switch(db, principal.user, body.lawyer_id, body.reason, body.prefer)
    await commit(db)
    return (await service.serialize_many(db, [record], for_practice=False))[0]


@router.post("/handovers/{handover_id}/cancel")
async def cancel(handover_id: uuid.UUID, body: Cancel, principal: CurrentUser, db: DB) -> dict:
    record = await service.cancel(db, principal, handover_id, body.reason)
    await commit(db)
    return (await service.serialize_many(db, [record], for_practice=not principal.is_client))[0]
