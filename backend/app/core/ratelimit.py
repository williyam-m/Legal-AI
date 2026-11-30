"""Fixed-window rate limiting backed by Redis."""
from __future__ import annotations

import time

from fastapi import Depends, Request

from app.core.config import settings
from app.core.errors import AppError
from app.core.redis import get_redis


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _limited() -> AppError:
    return AppError(429, "rate_limited", "Too many requests. Please wait a moment and try again.")


async def hit(key: str, limit: int, window_seconds: int) -> None:
    if not settings.rate_limits_enabled:
        return
    redis = get_redis()
    bucket = f"rl:{key}:{int(time.time() // window_seconds)}"
    count = await redis.incr(bucket)
    if count == 1:
        await redis.expire(bucket, window_seconds)
    if count > limit:
        raise _limited()


def rate_limit(name: str, limit: int, window_seconds: int):
    """Dependency limiting requests per client IP."""

    async def _dependency(request: Request) -> None:
        await hit(f"{name}:{client_ip(request)}", limit, window_seconds)

    return Depends(_dependency)


# ---------------------------------------------------------------- failure counters
async def failures_exceeded(key: str, limit: int) -> bool:
    if not settings.rate_limits_enabled:
        return False
    count = await get_redis().get(f"rlf:{key}")
    return int(count or 0) >= limit


async def record_failure(key: str, window_seconds: int) -> None:
    if not settings.rate_limits_enabled:
        return
    redis = get_redis()
    name = f"rlf:{key}"
    count = await redis.incr(name)
    if count == 1:
        await redis.expire(name, window_seconds)


async def clear_failures(key: str) -> None:
    if settings.rate_limits_enabled:
        await get_redis().delete(f"rlf:{key}")
