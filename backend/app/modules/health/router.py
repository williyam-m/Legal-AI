from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import ORJSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis import get_redis

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> dict:
    return {"status": "ok"}


@router.get("/meta")
async def meta() -> dict:
    """Public, non-sensitive app settings for the web client."""
    demo = None
    if settings.demo_mode:
        from app.seed.data import CLIENTS, LAWYERS

        demo = {
            "password": settings.demo_password,
            "accounts": [
                {"label": f"Client · {CLIENTS[0]['full_name']}", "email": CLIENTS[0]["email"]},
                {"label": f"Lawyer · Adv. {LAWYERS[1]['full_name']}", "email": LAWYERS[1]["email"]},
                {"label": f"Lawyer · Adv. {LAWYERS[0]['full_name']}", "email": LAWYERS[0]["email"]},
            ],
        }
    return {
        "demo": demo,
        "google_calendar": settings.google_enabled,
        "default_location": {"state": settings.default_state, "district": settings.default_district},
    }


@router.get("/ready")
async def ready() -> ORJSONResponse:
    checks: dict[str, str] = {}
    try:
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "unavailable"
    try:
        await get_redis().ping()
        checks["cache"] = "ok"
    except Exception:
        checks["cache"] = "unavailable"
    healthy = all(v == "ok" for v in checks.values())
    return ORJSONResponse({"status": "ok" if healthy else "degraded", "checks": checks}, status_code=200 if healthy else 503)
