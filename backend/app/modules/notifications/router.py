from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.database import commit
from app.core.deps import DB, CurrentUser
from app.modules.notifications import service

router = APIRouter(prefix="/notifications", tags=["notifications"])


class MarkRead(BaseModel):
    ids: list[uuid.UUID] | None = Field(default=None, max_length=200)


@router.get("")
async def list_notifications(principal: CurrentUser, db: DB) -> dict:
    return await service.list_for(db, principal.id)


@router.post("/read")
async def mark_read(body: MarkRead, principal: CurrentUser, db: DB) -> dict:
    await service.mark_read(db, principal.id, body.ids)
    await commit(db)
    return {"ok": True}
