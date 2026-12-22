"""Lawyer profiles, the public directory and reviews."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import unique_slug
from app.core.errors import AppError, forbidden, not_found
from app.core.realtime import online_map
from app.core.text import display_name, initials, like_escape, slugify
from app.core.timeutil import now_ist
from app.modules.assistant.config import default_config
from app.modules.assistant.models import AssistantSettings
from app.modules.auth.models import User
from app.modules.engagements.models import Engagement
from app.modules.india.catalog import LANGUAGES, practice_area_label
from app.modules.india.locations import get_state
from app.modules.lawyers.models import LawyerProfile, LawyerReview
from app.modules.lawyers.schemas import ProfileUpdate
from app.modules.tenants.models import Tenant, TenantMember

SORTS = {"relevance", "rating", "experience", "fee_low"}


def _default_headline(areas: list[str]) -> str:
    labels = [practice_area_label(a) for a in areas[:3]]
    return "Advocate" + (f" · {', '.join(labels)}" if labels else "")


async def create_practice(db: AsyncSession, user: User, data: Any) -> tuple[Tenant, LawyerProfile]:
    """Create the lawyer's practice (tenant), membership, public profile and assistant settings."""
    firm = (getattr(data, "firm_name", None) or "").strip()
    tenant_name = firm or f"Chambers of Adv. {user.full_name}"
    tenant = Tenant(
        name=tenant_name,
        slug=await unique_slug(db, Tenant.slug, slugify(tenant_name, 70)),
        kind="firm" if firm else "solo",
        state=user.state,
        district=user.district,
        city=user.district,
        phone=user.phone,
        email=user.email,
    )
    db.add(tenant)
    await db.flush()
    db.add(TenantMember(tenant_id=tenant.id, user_id=user.id, role="owner"))
    state = get_state(user.state)
    languages = list(dict.fromkeys((getattr(data, "languages", None) or []) + [user.preferred_language, "en"]))
    areas = list(getattr(data, "practice_areas", None) or [])
    profile = LawyerProfile(
        user_id=user.id,
        tenant_id=tenant.id,
        slug=await unique_slug(db, LawyerProfile.slug, slugify(f"adv-{user.full_name}", 90)),
        headline=(getattr(data, "headline", None) or _default_headline(areas))[:160],
        bio="",
        bar_council=getattr(data, "bar_council", None),
        enrolment_number=getattr(data, "enrolment_number", None),
        enrolment_year=getattr(data, "enrolment_year", None),
        practice_areas=areas,
        courts=[state["high_court"]] if state else [],
        languages=[lang for lang in languages if lang in LANGUAGES],
        state=user.state or "Tamil Nadu",
        district=user.district or "Chennai",
        city=user.district,
        consultation_fee=getattr(data, "consultation_fee", None),
        accepting_clients=True,
        availability="available",
    )
    db.add(profile)
    db.add(AssistantSettings(lawyer_id=user.id, tenant_id=tenant.id, config=default_config(user.full_name)))
    await db.flush()
    return tenant, profile


def years_of_practice(profile: LawyerProfile) -> int | None:
    if not profile.enrolment_year:
        return None
    return max(0, now_ist().year - profile.enrolment_year)


def card(profile: LawyerProfile, user: User, *, online: bool = False) -> dict[str, Any]:
    return {
        "id": user.id,
        "slug": profile.slug,
        "name": display_name(user.full_name, user.role),
        "initials": initials(user.full_name),
        "headline": profile.headline,
        "practice_areas": [{"key": a, "label": practice_area_label(a)} for a in profile.practice_areas],
        "languages": [{"code": code, "label": LANGUAGES.get(code, code)} for code in profile.languages],
        "state": profile.state,
        "district": profile.district,
        "city": profile.city,
        "courts": profile.courts,
        "years_of_practice": years_of_practice(profile),
        "consultation_fee": profile.consultation_fee,
        "rating": round(profile.rating_avg or 0, 1),
        "rating_count": profile.rating_count,
        "cases_handled": profile.cases_handled,
        "verified": profile.verified,
        "accepting_clients": profile.accepting_clients,
        "availability": profile.availability,
        "online": online,
        "photo_url": profile.photo_url,
    }


async def search(
    db: AsyncSession,
    *,
    state: str | None,
    district: str | None,
    practice_area: str | None,
    language: str | None,
    q: str | None,
    sort: str,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    base = [User.is_active.is_(True), User.role == "lawyer"]
    if not settings.demo_mode:
        base.append(User.is_demo.is_(False))
    if practice_area:
        base.append(LawyerProfile.practice_areas.contains([practice_area]))
    if language:
        base.append(LawyerProfile.languages.contains([language]))
    if q:
        pattern = f"%{like_escape(q.strip())}%"
        base.append(
            or_(
                User.full_name.ilike(pattern),
                LawyerProfile.headline.ilike(pattern),
                LawyerProfile.bio.ilike(pattern),
                func.array_to_string(LawyerProfile.courts, " ").ilike(pattern),
                LawyerProfile.city.ilike(pattern),
            )
        )

    scopes: list[tuple[str, list[Any]]] = []
    if state and district:
        scopes.append(("district", [LawyerProfile.state == state, LawyerProfile.district == district]))
    if state:
        scopes.append(("state", [LawyerProfile.state == state]))
    scopes.append(("all", []))

    scope_name, filters, total = "all", base, 0
    for name, extra in scopes:
        filters = base + extra
        total = await db.scalar(
            select(func.count()).select_from(LawyerProfile).join(User, User.id == LawyerProfile.user_id).where(and_(*filters))
        ) or 0
        scope_name = name
        if total:
            break

    order = {
        "rating": [LawyerProfile.rating_avg.desc(), LawyerProfile.rating_count.desc()],
        "experience": [LawyerProfile.enrolment_year.asc().nulls_last()],
        "fee_low": [LawyerProfile.consultation_fee.asc().nulls_last()],
    }.get(
        sort,
        [
            LawyerProfile.accepting_clients.desc(),
            LawyerProfile.verified.desc(),
            LawyerProfile.rating_avg.desc(),
            LawyerProfile.rating_count.desc(),
        ],
    )
    rows = (
        await db.execute(
            select(LawyerProfile, User)
            .join(User, User.id == LawyerProfile.user_id)
            .where(and_(*filters))
            .order_by(*order, User.full_name)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    presence = await online_map([u.id for _, u in rows])
    return {
        "items": [card(p, u, online=presence.get(str(u.id), False)) for p, u in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "scope": scope_name,
        "state": state,
        "district": district,
    }


async def get_profile_row(db: AsyncSession, slug: str) -> tuple[LawyerProfile, User]:
    row = (
        await db.execute(
            select(LawyerProfile, User)
            .join(User, User.id == LawyerProfile.user_id)
            .where(LawyerProfile.slug == slug, User.is_active.is_(True), User.role == "lawyer",
                   User.is_demo.is_(False) if not settings.demo_mode else True)
        )
    ).first()
    if not row:
        raise not_found("Lawyer")
    return row[0], row[1]


async def public_profile(db: AsyncSession, slug: str, viewer: Any | None) -> dict[str, Any]:
    profile, user = await get_profile_row(db, slug)
    presence = await online_map([user.id])
    data = card(profile, user, online=presence.get(str(user.id), False))
    tenant = await db.get(Tenant, profile.tenant_id)
    reviews = (
        await db.execute(
            select(LawyerReview, User.full_name)
            .join(User, User.id == LawyerReview.client_id)
            .where(LawyerReview.lawyer_id == user.id)
            .order_by(LawyerReview.created_at.desc())
            .limit(20)
        )
    ).all()
    data.update(
        {
            "bio": profile.bio,
            "bar_council": profile.bar_council,
            "enrolment_number": profile.enrolment_number,
            "enrolment_year": profile.enrolment_year,
            "office_address": profile.office_address,
            "fee_note": profile.fee_note,
            "practice": {"name": tenant.name, "kind": tenant.kind} if tenant else None,
            "reviews": [
                {
                    "rating": r.rating,
                    "comment": r.comment,
                    "author": (name.split()[0] if name else "Client"),
                    "created_at": r.created_at,
                }
                for r, name in reviews
            ],
        }
    )
    if viewer is not None and viewer.is_client:
        engagement = await db.scalar(
            select(Engagement)
            .where(Engagement.client_id == viewer.id, Engagement.lawyer_id == user.id)
            .order_by(Engagement.created_at.desc())
            .limit(1)
        )
        data["engagement"] = (
            {"id": engagement.id, "status": engagement.status} if engagement is not None else None
        )
        data["can_review"] = engagement is not None and engagement.status in {"active", "closed"}
    return data


async def own_profile(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    profile = await db.get(LawyerProfile, user_id)
    user = await db.get(User, user_id)
    if profile is None or user is None:
        raise not_found("Profile")
    data = card(profile, user, online=True)
    data.update(
        {
            "bio": profile.bio,
            "bar_council": profile.bar_council,
            "enrolment_number": profile.enrolment_number,
            "enrolment_year": profile.enrolment_year,
            "office_address": profile.office_address,
            "fee_note": profile.fee_note,
            "practice_area_keys": profile.practice_areas,
            "language_codes": profile.languages,
        }
    )
    return data


async def update_profile(db: AsyncSession, user_id: uuid.UUID, data: ProfileUpdate) -> LawyerProfile:
    profile = await db.get(LawyerProfile, user_id)
    if profile is None:
        raise not_found("Profile")
    changes = data.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is None and field not in {"consultation_fee", "fee_note", "office_address", "city", "enrolment_year"}:
            continue
        setattr(profile, field, value)
    if "state" in changes and changes["state"]:
        user = await db.get(User, user_id)
        if user is not None:
            user.state, user.district = profile.state, profile.district
    return profile


async def add_review(db: AsyncSession, client_id: uuid.UUID, slug: str, rating: int, comment: str) -> dict[str, Any]:
    profile, lawyer = await get_profile_row(db, slug)
    engaged = await db.scalar(
        select(func.count())
        .select_from(Engagement)
        .where(
            Engagement.client_id == client_id,
            Engagement.lawyer_id == lawyer.id,
            Engagement.status.in_(["active", "closed"]),
        )
    )
    if not engaged:
        raise forbidden("You can review a lawyer after they have taken up your matter.")
    review = await db.scalar(
        select(LawyerReview).where(LawyerReview.lawyer_id == lawyer.id, LawyerReview.client_id == client_id)
    )
    if review is None:
        review = LawyerReview(lawyer_id=lawyer.id, client_id=client_id, rating=rating, comment=comment.strip())
        db.add(review)
    else:
        review.rating, review.comment = rating, comment.strip()
    await db.flush()
    avg, count = (
        await db.execute(
            select(func.avg(LawyerReview.rating), func.count()).where(LawyerReview.lawyer_id == lawyer.id)
        )
    ).one()
    profile.rating_avg = float(avg or 0)
    profile.rating_count = int(count or 0)
    return {"rating": profile.rating_avg, "rating_count": profile.rating_count}


async def practice_payload(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, Any]:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise not_found("Practice")
    members = (
        await db.execute(
            select(TenantMember, User, LawyerProfile.slug)
            .join(User, User.id == TenantMember.user_id)
            .outerjoin(LawyerProfile, LawyerProfile.user_id == User.id)
            .where(TenantMember.tenant_id == tenant_id)
            .order_by(TenantMember.created_at)
        )
    ).all()
    return {
        "id": tenant.id,
        "name": tenant.name,
        "slug": tenant.slug,
        "kind": tenant.kind,
        "state": tenant.state,
        "district": tenant.district,
        "address": tenant.address,
        "phone": tenant.phone,
        "email": tenant.email,
        "members": [
            {
                "id": u.id,
                "name": display_name(u.full_name, u.role),
                "initials": initials(u.full_name),
                "email": u.email,
                "role": m.role,
                "profile_slug": slug,
            }
            for m, u, slug in members
        ],
    }


async def update_practice(db: AsyncSession, tenant_id: uuid.UUID, changes: dict[str, Any], member_role: str | None) -> None:
    if member_role != "owner":
        raise forbidden("Only the practice owner can change these details.")
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise not_found("Practice")
    for field in ("name", "address", "phone", "email"):
        if field in changes and changes[field] is not None:
            setattr(tenant, field, changes[field].strip() if isinstance(changes[field], str) else changes[field])


def require_practice_area(value: str | None) -> None:
    from app.modules.india.catalog import PRACTICE_AREA_KEYS

    if value and value not in PRACTICE_AREA_KEYS:
        raise AppError(400, "bad_request", "Unknown practice area.")
