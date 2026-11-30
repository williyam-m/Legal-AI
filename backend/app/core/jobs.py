"""Background job queue (arq on Redis). With JOBS_EAGER=true jobs run inline (tests)."""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import settings

log = logging.getLogger(__name__)
_pool: ArqRedis | None = None


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_job_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(redis_settings())
    return _pool


async def close_job_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None


async def enqueue(
    name: str,
    *args: Any,
    defer_seconds: float | None = None,
    job_id: str | None = None,
    skip_when_eager: bool = False,
) -> None:
    """Queue a background job.

    In eager mode (tests) jobs run inline and immediately. Timers such as "ring timeout"
    must not fire instantly, so they pass `skip_when_eager=True`.
    """
    if settings.jobs_eager:
        if skip_when_eager:
            return
        from app.workers.tasks import TASKS

        await TASKS[name]({}, *args)
        return
    pool = await get_job_pool()
    await pool.enqueue_job(
        name,
        *args,
        _job_id=job_id,
        _defer_by=timedelta(seconds=defer_seconds) if defer_seconds else None,
    )


def enqueue_after_commit(db: Any, name: str, *args: Any, **kwargs: Any) -> None:
    """Queue a job once the session's transaction commits (so the job sees committed data)."""
    from app.core.database import after_commit

    async def _run() -> None:
        await enqueue(name, *args, **kwargs)

    after_commit(db, _run)
