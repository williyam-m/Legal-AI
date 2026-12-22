"""Async SQLAlchemy engine, session factory and declarative base."""
from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.config import settings

log = logging.getLogger(__name__)

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {datetime: DateTime(timezone=True)}
    # Fetch server-generated values (created_at, updated_at) via RETURNING so they are
    # never lazily loaded later (lazy IO is not allowed under asyncio).
    __mapper_args__ = {"eager_defaults": True}


class UUIDPk:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class CreatedAt:
    # clock_timestamp(): distinct, ordered values even for rows written in the same transaction.
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp(), index=False)


engine = create_async_engine(
    settings.database_url,
    hide_parameters=True,
    pool_size=10,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=1800,
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def unique_slug(db: AsyncSession, column, base: str) -> str:
    """Return `base`, or `base-N` if already taken in `column`."""
    from sqlalchemy import select

    taken = set((await db.scalars(select(column).where(column.like(f"{base}%")))).all())
    if base not in taken:
        return base
    i = 2
    while f"{base}-{i}" in taken:
        i += 1
    return f"{base}-{i}"


def after_commit(db: AsyncSession, fn: Callable[[], Awaitable[None]]) -> None:
    """Run `fn` once the current transaction commits (realtime pushes, job enqueues).

    Callbacks registered on a transaction that is rolled back are discarded.
    """
    db.info.setdefault("after_commit", []).append(fn)


async def commit(db: AsyncSession) -> None:
    """Commit, then run the after-commit callbacks (failures are logged, never raised)."""
    await db.commit()
    callbacks = db.info.pop("after_commit", [])
    for fn in callbacks:
        try:
            await fn()
        except Exception:
            log.exception("after-commit callback failed")


async def rollback(db: AsyncSession) -> None:
    db.info.pop("after_commit", None)
    await db.rollback()


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Transactional scope for background jobs and scripts."""
    async with SessionLocal() as session:
        try:
            yield session
            await commit(session)
        except Exception:
            await rollback(session)
            raise
