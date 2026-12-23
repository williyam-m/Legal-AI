"""arq worker: background jobs + periodic sweeps.  Run:  arq app.workers.worker.WorkerSettings"""
from __future__ import annotations

from typing import Any

from arq import cron

import app.models  # noqa: F401  (register every table before any job runs)
from app.core.jobs import redis_settings
from app.core.logging import setup_logging
from app.core.redis import close_redis
from app.workers import tasks


async def startup(ctx: dict[str, Any]) -> None:
    setup_logging()


async def shutdown(ctx: dict[str, Any]) -> None:
    await close_redis()


class WorkerSettings:
    functions = list(tasks.TASKS.values())
    cron_jobs = [
        cron(tasks.outreach_sweep, second={0}, run_at_startup=True),          # every minute
        cron(tasks.stale_calls, minute=set(range(0, 60, 2)), second={30}),    # every 2 minutes
        cron(tasks.backfill_embeddings, minute=set(range(0, 60, 5)), second={15}, run_at_startup=True),
        cron(tasks.practice_sweep, minute=set(range(0, 60, 5)), second={45}),
        cron(tasks.google_pull_all, minute={7, 37}),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = redis_settings()
    max_jobs = 8
    job_timeout = 600
    keep_result = 60
    max_tries = 2
