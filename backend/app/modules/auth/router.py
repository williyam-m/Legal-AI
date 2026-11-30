from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import commit
from app.core.deps import DB, CurrentUser
from app.core.errors import AppError, forbidden
from app.core.ratelimit import (
    clear_failures,
    client_ip,
    failures_exceeded,
    hit,
    rate_limit,
    record_failure,
)
from app.modules.auth import service
from app.modules.auth.schemas import (
    AcceptInviteRequest,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    UpdateMeRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _check_origin(request: Request) -> None:
    """Cookie-authenticated endpoints only accept same-site browser requests."""
    origin = request.headers.get("origin")
    if not origin:
        return
    allowed = {o.rstrip("/") for o in settings.cors_origin_list} | {settings.public_base_url.rstrip("/")}
    if origin.rstrip("/") not in allowed:
        raise forbidden("This request was blocked.")


def _set_refresh(response: Response, raw: str) -> None:
    response.set_cookie(
        service.REFRESH_COOKIE,
        raw,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/auth",
    )


def _clear_refresh(response: Response) -> None:
    response.delete_cookie(
        service.REFRESH_COOKIE, path="/api/auth", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )


async def _session(db: DB, user, request: Request, response: Response) -> dict:
    access, raw = await service.issue_tokens(db, user, user_agent=request.headers.get("user-agent"))
    await commit(db)
    _set_refresh(response, raw)
    return {"access_token": access, "token_type": "bearer", "user": await service.user_payload(db, user)}


@router.post("/register", status_code=201, dependencies=[rate_limit("register", 10, 3600)])
async def register(body: RegisterRequest, request: Request, response: Response, db: DB) -> dict:
    _check_origin(request)
    user = await service.register(db, body)
    return await _session(db, user, request, response)


@router.post("/login", dependencies=[rate_limit("login", 60, 300)])
async def login(body: LoginRequest, request: Request, response: Response, db: DB) -> dict:
    _check_origin(request)
    key = f"login:{body.email.strip().lower()}"
    if await failures_exceeded(key, 10):
        raise AppError(429, "rate_limited", "Too many failed attempts. Please wait 15 minutes and try again.")
    try:
        user = await service.authenticate(db, body.email, body.password)
    except AppError as exc:
        if exc.code == "invalid_credentials":
            await record_failure(key, 900)
        raise
    await clear_failures(key)
    return await _session(db, user, request, response)


@router.post("/accept-invite", dependencies=[rate_limit("invite", 20, 600)])
async def accept_invite(body: AcceptInviteRequest, request: Request, response: Response, db: DB) -> dict:
    _check_origin(request)
    user = await service.accept_invite(db, body.token, body.password)
    return await _session(db, user, request, response)


@router.get("/invite/{token}")
async def invite_details(token: str, db: DB) -> dict:
    return await service.invite_details(db, token)


@router.post("/refresh", dependencies=[rate_limit("refresh", 120, 300)])
async def refresh(request: Request, response: Response, db: DB):
    _check_origin(request)
    raw = request.cookies.get(service.REFRESH_COOKIE)
    try:
        user, access, new_raw = await service.rotate_refresh(db, raw, request.headers.get("user-agent"))
    except AppError as exc:
        # The handler-built error response would not carry the cookie deletion; build it here.
        failed = JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status_code)
        _clear_refresh(failed)
        return failed
    await commit(db)
    _set_refresh(response, new_raw)
    return {"access_token": access, "token_type": "bearer", "user": await service.user_payload(db, user)}


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: DB) -> Response:
    _check_origin(request)
    await service.revoke_refresh(db, request.cookies.get(service.REFRESH_COOKIE))
    await commit(db)
    out = Response(status_code=204)
    _clear_refresh(out)
    return out


@router.get("/me")
async def me(principal: CurrentUser, db: DB) -> dict:
    return await service.user_payload(db, principal.user)


@router.patch("/me")
async def update_me(body: UpdateMeRequest, principal: CurrentUser, db: DB) -> dict:
    user = await service.update_me(db, principal.user, body)
    await commit(db)
    return await service.user_payload(db, user)


@router.post("/change-password")
async def change_password(
    body: ChangePasswordRequest, principal: CurrentUser, request: Request, response: Response, db: DB
) -> dict:
    await hit(f"change-password:{principal.id}:{client_ip(request)}", 10, 900)
    await service.change_password(db, principal.user, body.current_password, body.new_password)
    return await _session(db, principal.user, request, response)
