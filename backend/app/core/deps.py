"""Request dependencies: database session, the signed-in principal and role guards."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Annotated

import jwt
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import AppError, forbidden
from app.core.security import decode_access_token
from app.modules.auth.models import User
from app.modules.tenants.models import TenantMember

DB = Annotated[AsyncSession, Depends(get_db)]
PRACTICE_ROLES = ("lawyer", "staff")


@dataclass(slots=True)
class Principal:
    """The authenticated user plus their practice (tenant) when they are a lawyer."""

    user: User
    tenant_id: uuid.UUID | None = None
    member_role: str | None = None

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    @property
    def role(self) -> str:
        return self.user.role

    @property
    def is_lawyer(self) -> bool:
        """Practice side: lawyers and support staff work from the same workspace."""
        return self.user.role in PRACTICE_ROLES

    @property
    def is_staff(self) -> bool:
        return self.user.role == "staff"

    @property
    def is_owner(self) -> bool:
        return self.member_role == "owner"

    @property
    def is_client(self) -> bool:
        return self.user.role == "client"


def unauthorized(message: str = "Please sign in to continue.") -> AppError:
    return AppError(401, "unauthorized", message)


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "")
    if header[:7].lower() == "bearer ":
        return header[7:].strip() or None
    return None


async def principal_for_user_id(db: AsyncSession, user_id: uuid.UUID) -> Principal:
    user = await db.get(User, user_id)
    if user is None or not user.can_sign_in:
        raise unauthorized()
    principal = Principal(user=user)
    if user.role in PRACTICE_ROLES:
        row = (
            await db.execute(
                select(TenantMember.tenant_id, TenantMember.role)
                .where(TenantMember.user_id == user.id)
                .order_by(TenantMember.created_at)
                .limit(1)
            )
        ).first()
        if row:
            principal.tenant_id, principal.member_role = row[0], row[1]
    return principal


async def principal_from_token(db: AsyncSession, token: str) -> Principal:
    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise unauthorized("Your session has expired. Please sign in again.") from None
    return await principal_for_user_id(db, user_id)


async def get_principal(request: Request, db: DB) -> Principal:
    token = bearer_token(request)
    if not token:
        raise unauthorized()
    return await principal_from_token(db, token)


async def get_optional_principal(request: Request, db: DB) -> Principal | None:
    token = bearer_token(request)
    if not token:
        return None
    try:
        return await principal_from_token(db, token)
    except AppError:
        return None


async def require_lawyer(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_lawyer or principal.tenant_id is None:
        raise forbidden("This area is only for lawyers and their team.")
    return principal


async def require_client(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_client:
        raise forbidden("This area is only for clients.")
    return principal


CurrentUser = Annotated[Principal, Depends(get_principal)]
OptionalUser = Annotated[Principal | None, Depends(get_optional_principal)]
LawyerUser = Annotated[Principal, Depends(require_lawyer)]
ClientUser = Annotated[Principal, Depends(require_client)]
