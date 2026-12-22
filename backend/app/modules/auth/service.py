"""Accounts, sign-in and sessions (short-lived access token + rotating refresh token)."""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import jwt
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    hash_password,
    new_opaque_token,
    password_needs_rehash,
    sha256_hex,
    sign_payload,
    verify_password,
    verify_payload,
)
from app.core.text import display_name, initials
from app.core.timeutil import now_utc
from app.modules.auth.models import RefreshToken, User
from app.modules.auth.schemas import RegisterRequest, UpdateMeRequest
from app.modules.lawyers.models import LawyerProfile
from app.modules.tenants.models import Tenant, TenantMember

REFRESH_COOKIE = "legalai_rt"
_REUSE_GRACE_SECONDS = 20  # two tabs refreshing at the same moment is not an attack
_DUMMY_HASH = hash_password("timing-equaliser-not-a-real-password-1")


def invalid_session() -> AppError:
    return AppError(401, "unauthorized", "Your session has expired. Please sign in again.")


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(select(User).where(User.email == email.strip().lower()))


async def register(db: AsyncSession, data: RegisterRequest) -> User:
    email = data.email.strip().lower()
    taken = AppError(409, "email_taken", "An account with this email already exists. Try signing in instead.")
    if await get_user_by_email(db, email):
        raise taken
    user = User(
        email=email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
        role=data.role,
        preferred_language=data.preferred_language,
        state=data.state,
        district=data.district,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise taken from None
    if data.role == "lawyer":
        from app.modules.lawyers.service import create_practice

        await create_practice(db, user, data)
    return user


async def authenticate(db: AsyncSession, email: str, password: str) -> User:
    user = await get_user_by_email(db, email)
    wrong = AppError(401, "invalid_credentials", "Incorrect email or password.")
    if user is None:
        verify_password(_DUMMY_HASH, password)  # equalise response time
        raise wrong
    if not verify_password(user.password_hash, password):
        raise wrong
    if not user.can_sign_in:
        raise AppError(403, "account_disabled", "This account has been disabled. Please contact support.")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_seen_at = now_utc()
    return user


async def tenant_for(db: AsyncSession, user: User) -> uuid.UUID | None:
    if user.role not in ("lawyer", "staff"):
        return None
    return await db.scalar(
        select(TenantMember.tenant_id)
        .where(TenantMember.user_id == user.id)
        .order_by(TenantMember.created_at)
        .limit(1)
    )


async def issue_tokens(
    db: AsyncSession, user: User, *, family_id: uuid.UUID | None = None, user_agent: str | None = None
) -> tuple[str, str]:
    access = create_access_token(user_id=user.id, role=user.role, tenant_id=await tenant_for(db, user))
    raw = new_opaque_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=sha256_hex(raw),
            family_id=family_id or uuid.uuid4(),
            expires_at=now_utc() + timedelta(days=settings.refresh_token_days),
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    await db.flush()
    return access, raw


async def rotate_refresh(db: AsyncSession, raw: str | None, user_agent: str | None) -> tuple[User, str, str]:
    if not raw:
        raise invalid_session()
    token = await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw)).with_for_update()
    )
    if token is None:
        raise invalid_session()
    now = now_utc()
    if token.revoked_at is not None:
        if (now - token.revoked_at).total_seconds() > _REUSE_GRACE_SECONDS:
            # A rotated token was replayed: assume it leaked and end every session in the family.
            await db.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now)
            )
            await db.commit()
            raise invalid_session()
    elif token.expires_at <= now:
        raise invalid_session()
    else:
        token.revoked_at = now
    user = await db.get(User, token.user_id)
    if user is None or not user.can_sign_in:
        raise invalid_session()
    user.last_seen_at = now
    access, new_raw = await issue_tokens(db, user, family_id=token.family_id, user_agent=user_agent)
    return user, access, new_raw


async def revoke_refresh(db: AsyncSession, raw: str | None) -> None:
    if not raw:
        return
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == sha256_hex(raw), RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now_utc())
    )


async def revoke_all(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now_utc())
    )


async def user_payload(db: AsyncSession, user: User) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": user.id,
        "email": user.email,
        "phone": user.phone,
        "full_name": user.full_name,
        "display_name": display_name(user.full_name, user.role),
        "initials": initials(user.full_name),
        "role": user.role,
        "preferred_language": user.preferred_language,
        "state": user.state,
        "district": user.district,
        "is_demo": user.is_demo,
        "created_at": user.created_at,
    }
    if user.role == "lawyer":
        row = (
            await db.execute(
                select(Tenant, LawyerProfile)
                .join(LawyerProfile, LawyerProfile.tenant_id == Tenant.id)
                .where(LawyerProfile.user_id == user.id)
            )
        ).first()
        if row:
            tenant, profile = row
            data["practice"] = {"id": tenant.id, "name": tenant.name, "slug": tenant.slug, "kind": tenant.kind}
            data["profile"] = {
                "slug": profile.slug,
                "availability": profile.availability,
                "verified": profile.verified,
                "accepting_clients": profile.accepting_clients,
            }
    if user.role in ("lawyer", "staff"):
        row = (
            await db.execute(
                select(Tenant, TenantMember.role)
                .join(TenantMember, TenantMember.tenant_id == Tenant.id)
                .where(TenantMember.user_id == user.id)
                .order_by(TenantMember.created_at)
                .limit(1)
            )
        ).first()
        if row:
            tenant, member_role = row
            data["practice"] = {"id": tenant.id, "name": tenant.name, "slug": tenant.slug, "kind": tenant.kind}
            data["member_role"] = member_role
    return data


async def update_me(db: AsyncSession, user: User, data: UpdateMeRequest) -> User:
    changes = data.model_dump(exclude_unset=True)
    for field in ("full_name", "phone", "preferred_language", "state", "district"):
        if field in changes and (changes[field] is not None or field == "phone"):
            setattr(user, field, changes[field])
    if user.role == "lawyer" and changes.get("state"):
        profile = await db.get(LawyerProfile, user.id)
        if profile is not None:
            profile.state, profile.district = user.state, user.district
    return user


# ---------------------------------------------------------------- invitations
INVITE_PURPOSE = "invite"
INVITE_MINUTES = 7 * 24 * 60


def invite_token(user: User) -> str:
    # Bound to the current password hash: the link stops working once a password is set.
    return sign_payload(
        {"uid": str(user.id), "ph": sha256_hex(user.password_hash)[:16]},
        purpose=INVITE_PURPOSE,
        minutes=INVITE_MINUTES,
    )


async def _invited_user(db: AsyncSession, token: str) -> User:
    expired = AppError(400, "invalid_invite", "This invitation link is invalid or has expired.")
    try:
        payload = verify_payload(token, purpose=INVITE_PURPOSE)
        user = await db.get(User, uuid.UUID(payload["uid"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise expired from None
    if user is None or not user.can_sign_in or sha256_hex(user.password_hash)[:16] != payload.get("ph"):
        raise expired
    return user


async def invite_details(db: AsyncSession, token: str) -> dict[str, Any]:
    user = await _invited_user(db, token)
    return {"full_name": user.full_name, "email": user.email}


async def accept_invite(db: AsyncSession, token: str, password: str) -> User:
    user = await _invited_user(db, token)
    user.password_hash = hash_password(password)
    user.must_change_password = False
    user.last_seen_at = now_utc()
    return user


async def change_password(db: AsyncSession, user: User, current: str, new: str) -> None:
    if not verify_password(user.password_hash, current):
        raise AppError(400, "wrong_password", "Your current password is incorrect.")
    user.password_hash = hash_password(new)
    user.must_change_password = False
    await revoke_all(db, user.id)
