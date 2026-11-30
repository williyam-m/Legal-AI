"""In-app notifications (stored, and pushed live to open sessions)."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.realtime import publish_after_commit
from app.core.timeutil import now_utc
from app.modules.notifications.models import Notification


def serialize(n: Notification) -> dict[str, Any]:
    return {
        "id": n.id,
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "link": n.link,
        "priority": n.priority,
        "read": n.read_at is not None,
        "created_at": n.created_at,
    }


async def notify(
    db: AsyncSession,
    user_id: uuid.UUID | None,
    *,
    kind: str,
    title: str,
    body: str = "",
    link: str | None = None,
    tenant_id: uuid.UUID | None = None,
    priority: str = "normal",
) -> Notification | None:
    if user_id is None:
        return None
    n = Notification(
        user_id=user_id, tenant_id=tenant_id, kind=kind, title=title[:200], body=body or "",
        link=link, priority=priority,
    )
    db.add(n)
    await db.flush()
    publish_after_commit(db, [user_id], "notification.new", serialize(n))
    return n


async def list_for(db: AsyncSession, user_id: uuid.UUID, limit: int = 30) -> dict[str, Any]:
    items = (
        await db.scalars(
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
    ).all()
    unread = await db.scalar(
        select(func.count()).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    )
    return {"items": [serialize(n) for n in items], "unread": unread or 0}


async def mark_read(db: AsyncSession, user_id: uuid.UUID, ids: list[uuid.UUID] | None) -> None:
    stmt = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    await db.execute(stmt.values(read_at=now_utc()))
