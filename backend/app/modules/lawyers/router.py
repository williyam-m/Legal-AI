from __future__ import annotations

from fastapi import APIRouter, Query

from app.core.config import settings
from app.core.database import commit
from app.core.deps import DB, ClientUser, LawyerUser, OptionalUser
from app.core.errors import bad_request
from app.modules.india.catalog import LANGUAGES
from app.modules.india.locations import canonical_district, canonical_state
from app.modules.lawyers import service
from app.modules.lawyers.schemas import PracticeUpdate, ProfileUpdate, ReviewCreate

router = APIRouter(tags=["lawyers"])


@router.get("/lawyers")
async def directory(
    db: DB,
    state: str | None = Query(default=None, max_length=64),
    district: str | None = Query(default=None, max_length=64),
    practice_area: str | None = Query(default=None, max_length=48),
    language: str | None = Query(default=None, max_length=8),
    q: str | None = Query(default=None, max_length=100),
    sort: str = Query(default="relevance", max_length=16),
    page: int = Query(default=1, ge=1, le=500),
    page_size: int = Query(default=12, ge=1, le=48),
) -> dict:
    if state is None and district is None:
        state, district = settings.default_state, settings.default_district
    canonical = canonical_state(state) if state else None
    if state and not canonical:
        raise bad_request("Choose a valid state.")
    resolved_district = canonical_district(canonical, district) if (canonical and district) else None
    if district and canonical and not resolved_district:
        raise bad_request("Choose a valid district.")
    service.require_practice_area(practice_area)
    if language and language not in LANGUAGES:
        raise bad_request("Unsupported language.")
    return await service.search(
        db,
        state=canonical,
        district=resolved_district,
        practice_area=practice_area,
        language=language,
        q=(q or "").strip() or None,
        sort=sort if sort in service.SORTS else "relevance",
        page=page,
        page_size=page_size,
    )


@router.get("/lawyers/me/profile")
async def my_profile(principal: LawyerUser, db: DB) -> dict:
    return await service.own_profile(db, principal.id)


@router.patch("/lawyers/me/profile")
async def update_my_profile(body: ProfileUpdate, principal: LawyerUser, db: DB) -> dict:
    await service.update_profile(db, principal.id, body)
    await commit(db)
    return await service.own_profile(db, principal.id)


@router.get("/lawyers/{slug}")
async def profile(slug: str, db: DB, viewer: OptionalUser) -> dict:
    return await service.public_profile(db, slug, viewer)


@router.post("/lawyers/{slug}/reviews")
async def review(slug: str, body: ReviewCreate, principal: ClientUser, db: DB) -> dict:
    result = await service.add_review(db, principal.id, slug, body.rating, body.comment)
    await commit(db)
    return result


@router.get("/practice")
async def practice(principal: LawyerUser, db: DB) -> dict:
    return await service.practice_payload(db, principal.tenant_id)


@router.patch("/practice")
async def update_practice(body: PracticeUpdate, principal: LawyerUser, db: DB) -> dict:
    await service.update_practice(db, principal.tenant_id, body.model_dump(exclude_unset=True), principal.member_role)
    await commit(db)
    return await service.practice_payload(db, principal.tenant_id)
