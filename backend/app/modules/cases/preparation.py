"""Concurrency and deadline checks shared by hearing and task edits."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, bad_request, not_found
from app.core.timeutil import now_utc
from app.modules.cases.models import CaseTask, Hearing
from app.modules.cases.schemas import ReviewedTask


def stale_review() -> AppError:
    return AppError(409, "stale_review", "The hearing or its tasks changed. Reload and review the latest dates.")


async def lock_hearing(db: AsyncSession, tenant_id: uuid.UUID, hearing_id: uuid.UUID,
                       revision: int | None = None) -> Hearing:
    hearing = await db.scalar(select(Hearing).where(
        Hearing.tenant_id == tenant_id, Hearing.id == hearing_id,
    ).with_for_update().execution_options(populate_existing=True))
    if hearing is None:
        raise not_found("Hearing")
    if revision is not None and revision != hearing.revision:
        raise stale_review()
    return hearing


def check_link(hearing: Hearing, case_id: uuid.UUID | None) -> None:
    if hearing.case_id != case_id or hearing.status != "scheduled":
        raise bad_request("Choose a scheduled hearing for this case.")


async def review_preparation(
    db: AsyncSession, hearing: Hearing, target: datetime | None, review: list[ReviewedTask] | None,
) -> tuple[list[CaseTask], dict[uuid.UUID, datetime]]:
    """Lock in stable order before writing any events. An omitted review never moves dates."""
    tasks = list((await db.scalars(select(CaseTask).where(
        CaseTask.tenant_id == hearing.tenant_id, CaseTask.case_id == hearing.case_id,
        CaseTask.hearing_id == hearing.id, CaseTask.status == "open",
    ).order_by(CaseTask.id).with_for_update().execution_options(populate_existing=True))).all())
    if review is None:
        return tasks, {}
    if {t.id: t.revision for t in tasks} != {item.id: item.revision for item in review}:
        raise stale_review()
    proposed = {item.id: item.due_at for item in review if item.due_at is not None}
    now = now_utc()
    for task in tasks:
        due = proposed.get(task.id)
        if due is None:
            continue
        if task.awaiting_review:
            raise bad_request("This file is already waiting for practice review.")
        if not target or not now < due < target:
            raise bad_request("Choose a future preparation deadline before the new hearing.")
    return tasks, proposed
