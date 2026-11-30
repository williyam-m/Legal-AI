from __future__ import annotations

from fastapi import APIRouter, Query, Response

from app.core.deps import DB
from app.core.errors import not_found
from app.modules.knowledge import service

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


@router.get("/articles")
async def articles(
    db: DB,
    response: Response,
    category: str | None = Query(default=None, max_length=48),
    practice_area: str | None = Query(default=None, max_length=48),
    q: str | None = Query(default=None, max_length=100),
) -> dict:
    response.headers["Cache-Control"] = "public, max-age=300"
    return await service.list_articles(db, category=category, practice_area=practice_area, q=(q or "").strip() or None)


@router.get("/articles/{slug}")
async def article(slug: str, db: DB, response: Response) -> dict:
    data = await service.get_article(db, slug)
    if data is None:
        raise not_found("Guide")
    response.headers["Cache-Control"] = "public, max-age=300"
    return data


@router.get("/search")
async def search(db: DB, q: str = Query(min_length=2, max_length=300)) -> list[dict]:
    hits = await service.search(db, q, limit=6)
    for h in hits:
        h.pop("score", None)
        h["chunk_id"] = str(h["chunk_id"])
    return hits
