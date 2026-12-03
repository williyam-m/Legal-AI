"""Password hashing, tokens and at-rest encryption."""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from app.core import crypto
from app.core.config import settings

_hasher = PasswordHasher()  # argon2id with library defaults
_ALGO = "HS256"
_PASSWORD_RE = re.compile(r"^(?=.*[A-Za-z])(?=.*\d).{8,128}$")


# ---------------------------------------------------------------- browser origin
_DEFAULT_PORTS = {"http": 80, "https": 443, "ws": 80, "wss": 443}


def _netloc(scheme: str, host: str) -> str | None:
    """Normalise ``host[:port]`` (lower-case, default port dropped)."""
    try:
        parts = urlsplit(f"{scheme}://{host}")
        hostname, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not hostname:
        return None
    if port is None or port == _DEFAULT_PORTS.get(scheme):
        return hostname
    return f"{hostname}:{port}"


def origin_allowed(origin: str | None, host: str | None) -> bool:
    """CSRF guard for cookie / WebSocket endpoints.

    Allowed: no ``Origin`` (non-browser clients), a configured origin, or a same-origin
    request (``Origin`` matches the ``Host`` the request was sent to). Browsers always send
    the true ``Origin``, so a foreign site can never pass the same-origin test.
    """
    if not origin:
        return True
    origin = origin.strip().rstrip("/")
    allowed = {o.rstrip("/") for o in settings.cors_origin_list} | {settings.public_base_url.rstrip("/")}
    if origin in allowed:
        return True
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not host:
        return False
    origin_loc = _netloc(parts.scheme, parts.netloc)
    return origin_loc is not None and origin_loc == _netloc(parts.scheme, host.strip())


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def is_strong_password(password: str) -> bool:
    return bool(_PASSWORD_RE.match(password or ""))


# ---------------------------------------------------------------- tokens
def create_access_token(*, user_id: uuid.UUID, role: str, tenant_id: uuid.UUID | None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "tid": str(tenant_id) if tenant_id else None,
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=_ALGO)


def decode_access_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(
        token, settings.secret_key, algorithms=[_ALGO], options={"require": ["exp", "sub", "typ"]}
    )
    if payload.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return payload


def sign_payload(data: dict[str, Any], *, purpose: str, minutes: int) -> str:
    now = datetime.now(timezone.utc)
    body = {**data, "typ": purpose, "iat": now, "exp": now + timedelta(minutes=minutes)}
    return jwt.encode(body, settings.secret_key, algorithm=_ALGO)


def verify_payload(token: str, *, purpose: str) -> dict[str, Any]:
    payload = jwt.decode(token, settings.secret_key, algorithms=[_ALGO])
    if payload.get("typ") != purpose:
        raise jwt.InvalidTokenError("wrong token purpose")
    return payload


def new_opaque_token(nbytes: int = 48) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# ---------------------------------------------------------------- encryption at rest
# New values use AES-256-GCM (core.crypto); Fernet tokens written by earlier versions stay readable.
_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.encryption_key.encode()).digest()))


def encrypt(value: str) -> str:
    return crypto.encrypt_text(value)


def decrypt(value: str) -> str | None:
    if crypto.is_encrypted(value):
        try:
            return crypto.decrypt_text(value)
        except crypto.DecryptionError:
            return None
    try:
        return _fernet.decrypt(value.encode()).decode()
    except InvalidToken:
        return None
