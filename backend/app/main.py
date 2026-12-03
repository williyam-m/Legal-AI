"""FastAPI application: wires middleware, error handling, routers and the realtime hub."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import engine
from app.core.errors import install_error_handlers
from app.core.jobs import close_job_pool
from app.core.logging import setup_logging
from app.core.middleware import SecurityHeadersMiddleware
from app.core.realtime import hub
from app.core.redis import close_redis
from app.modules.assistant.router import router as assistant_router
from app.modules.auth.router import router as auth_router
from app.modules.calendar.router import router as calendar_router
from app.modules.calls.router import router as calls_router
from app.modules.cases.router import router as cases_router
from app.modules.chat.router import router as chat_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.documents.router import router as documents_router
from app.modules.engagements.router import router as engagements_router
from app.modules.handovers.router import router as handovers_router
from app.modules.health.router import router as health_router
from app.modules.india.router import router as india_router
from app.modules.knowledge.router import router as knowledge_router
from app.modules.lawyers.router import router as lawyers_router
from app.modules.notifications.router import router as notifications_router
from app.modules.realtime.router import router as realtime_router
from app.modules.studio.router import router as studio_router
from app.modules.voice.router import router as voice_router

import app.models  # noqa: F401  (register every table)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    await hub.start()
    try:
        yield
    finally:
        await hub.stop()
        await close_job_pool()
        await close_redis()
        await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Legal AI API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )
    # Compression is left to the web server: it would buffer the streamed assistant answers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    install_error_handlers(app)

    api = APIRouter(prefix="/api")
    for r in (
        health_router, auth_router, india_router, lawyers_router, engagements_router, cases_router,
        calendar_router, chat_router, calls_router, documents_router, knowledge_router, assistant_router,
        notifications_router, voice_router, dashboard_router, realtime_router, studio_router, handovers_router,
    ):
        api.include_router(r)
    app.include_router(api)
    return app


app = create_app()
