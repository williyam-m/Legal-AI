"""Calendar integrations.

* Private subscription feed (iCalendar). Works with Google Calendar "From URL", Apple and Outlook
  without any credentials, so hearings and appointments appear in the user's own calendar.
* Two-way Google Calendar sync (OAuth). Events are pushed to the user's primary Google calendar;
  busy times from Google are pulled in so the assistant never books over them.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError, bad_request
from app.core.security import decrypt, encrypt, new_opaque_token, sha256_hex, sign_payload, verify_payload
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.calendar.models import CalendarConnection, CalendarEvent
from app.modules.calendar.service import CLIENT_KINDS, connection

log = logging.getLogger(__name__)

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"
GOOGLE_API = "https://www.googleapis.com/calendar/v3"
SCOPES = "openid email https://www.googleapis.com/auth/calendar.events"
APP_MARK = "legalai"


# ---------------------------------------------------------------- subscription feed
def feed_url(raw: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/api/calendar/feed/{raw}.ics"


async def ensure_feed(db: AsyncSession, user_id: uuid.UUID, *, rotate: bool = False) -> str:
    conn = await connection(db, user_id, create=True)
    raw = decrypt(conn.feed_token_enc) if conn.feed_token_enc else None
    if raw is None or rotate:
        raw = new_opaque_token(24)
        conn.feed_token_hash = sha256_hex(raw)
        conn.feed_token_enc = encrypt(raw)
        await db.flush()
    return feed_url(raw)


def _ics_escape(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line: str) -> str:
    out, data = [], line.encode()
    while len(data) > 74:
        cut = 74
        while cut > 0 and (data[cut] & 0xC0) == 0x80:  # never split a UTF-8 sequence
            cut -= 1
        out.append(data[:cut].decode())
        data = b" " + data[cut:]
    out.append(data.decode())
    return "\r\n".join(out)


def _stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


async def render_feed(db: AsyncSession, raw: str) -> str | None:
    conn = await db.scalar(select(CalendarConnection).where(CalendarConnection.feed_token_hash == sha256_hex(raw)))
    if conn is None:
        return None
    user = await db.get(User, conn.user_id)
    if user is None or not user.can_sign_in:
        return None
    since = now_utc() - timedelta(days=60)
    stmt = select(CalendarEvent).where(CalendarEvent.starts_at >= since, CalendarEvent.source != "google")
    if user.role in ("lawyer", "staff"):
        stmt = stmt.where(CalendarEvent.owner_id == user.id)
    else:
        stmt = stmt.where(
            CalendarEvent.client_id == user.id, CalendarEvent.share_with_client.is_(True),
            CalendarEvent.kind.in_(CLIENT_KINDS),
        )
    events = (await db.scalars(stmt.order_by(CalendarEvent.starts_at).limit(2000))).all()
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:-//{settings.app_name}//Calendar//EN", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", f"X-WR-CALNAME:{settings.app_name}", "X-WR-TIMEZONE:Asia/Kolkata",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H",
    ]
    now = _stamp(now_utc())
    for ev in events:
        title = ev.title
        if user.role == "client" and ev.kind == "appointment":
            title = "Appointment with your lawyer"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{ev.id}@{APP_MARK}",
            f"DTSTAMP:{now}",
            f"DTSTART:{_stamp(ev.starts_at)}",
            f"DTEND:{_stamp(ev.ends_at)}",
            f"SUMMARY:{_ics_escape(title)}",
            f"STATUS:{'CANCELLED' if ev.status == 'cancelled' else ('TENTATIVE' if ev.status == 'tentative' else 'CONFIRMED')}",
        ]
        if ev.description:
            lines.append(f"DESCRIPTION:{_ics_escape(ev.description)}")
        if ev.location:
            lines.append(f"LOCATION:{_ics_escape(ev.location)}")
        if ev.kind in ("hearing", "appointment") and ev.status != "cancelled":
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(title)}", "TRIGGER:-PT1H", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


# ---------------------------------------------------------------- google: oauth
def _require_google() -> None:
    if not settings.google_enabled:
        raise AppError(400, "google_not_configured", "Google Calendar sync isn't set up on this server yet.")


def google_auth_url(user_id: uuid.UUID) -> str:
    _require_google()
    state = sign_payload({"uid": str(user_id)}, purpose="gcal", minutes=10)
    params = {
        "client_id": settings.google_client_id, "redirect_uri": settings.google_redirect_uri,
        "response_type": "code", "scope": SCOPES, "access_type": "offline", "prompt": "consent",
        "include_granted_scopes": "true", "state": state,
    }
    return f"{GOOGLE_AUTH}?{urlencode(params)}"


def user_from_state(state: str) -> uuid.UUID:
    try:
        return uuid.UUID(verify_payload(state, purpose="gcal")["uid"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise bad_request("This sign-in link has expired. Please try connecting again.") from None


async def complete_oauth(db: AsyncSession, user_id: uuid.UUID, code: str) -> None:
    _require_google()
    async with httpx.AsyncClient(timeout=20) as http:
        resp = await http.post(GOOGLE_TOKEN, data={
            "code": code, "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri, "grant_type": "authorization_code",
        })
        if resp.status_code != 200:
            raise bad_request("Google didn't accept the connection. Please try again.")
        tokens = resp.json()
        info = await http.get(GOOGLE_USERINFO, headers={"Authorization": f"Bearer {tokens['access_token']}"})
    conn = await connection(db, user_id, create=True)
    if tokens.get("refresh_token"):
        conn.google_refresh_token_enc = encrypt(tokens["refresh_token"])
    conn.google_access_token_enc = encrypt(tokens["access_token"])
    conn.google_access_expires_at = now_utc() + timedelta(seconds=int(tokens.get("expires_in", 3600)) - 60)
    conn.google_email = info.json().get("email") if info.status_code == 200 else None
    conn.google_calendar_id = "primary"
    conn.google_connected_at = now_utc()
    conn.google_sync_token = None
    conn.google_last_error = None
    await db.flush()


async def disconnect(db: AsyncSession, user_id: uuid.UUID) -> None:
    conn = await connection(db, user_id)
    if conn is None:
        return
    refresh = decrypt(conn.google_refresh_token_enc) if conn.google_refresh_token_enc else None
    if refresh:
        try:
            async with httpx.AsyncClient(timeout=10) as http:
                await http.post("https://oauth2.googleapis.com/revoke", data={"token": refresh})
        except httpx.HTTPError:
            pass
    for field in ("google_email", "google_refresh_token_enc", "google_access_token_enc", "google_access_expires_at",
                  "google_calendar_id", "google_sync_token", "google_connected_at", "google_last_sync_at",
                  "google_last_error"):
        setattr(conn, field, None)
    await db.execute(delete(CalendarEvent).where(CalendarEvent.owner_id == user_id, CalendarEvent.source == "google"))
    await db.execute(
        CalendarEvent.__table__.update()
        .where(CalendarEvent.owner_id == user_id)
        .values(google_event_id=None, google_synced_at=None)
    )


async def _access_token(db: AsyncSession, conn: CalendarConnection) -> str | None:
    if not conn.google_refresh_token_enc:
        return None
    if conn.google_access_token_enc and conn.google_access_expires_at and conn.google_access_expires_at > now_utc():
        token = decrypt(conn.google_access_token_enc)
        if token:
            return token
    refresh = decrypt(conn.google_refresh_token_enc)
    if not refresh:
        return None
    async with httpx.AsyncClient(timeout=20) as http:
        resp = await http.post(GOOGLE_TOKEN, data={
            "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "refresh_token": refresh, "grant_type": "refresh_token",
        })
    if resp.status_code != 200:
        conn.google_last_error = "Google access was revoked. Please reconnect."
        return None
    data = resp.json()
    conn.google_access_token_enc = encrypt(data["access_token"])
    conn.google_access_expires_at = now_utc() + timedelta(seconds=int(data.get("expires_in", 3600)) - 60)
    return data["access_token"]


def status_payload(conn: CalendarConnection | None) -> dict[str, Any]:
    return {
        "available": settings.google_enabled,
        "connected": bool(conn and conn.google_refresh_token_enc),
        "email": conn.google_email if conn else None,
        "last_sync_at": conn.google_last_sync_at if conn else None,
        "error": conn.google_last_error if conn else None,
    }


# ---------------------------------------------------------------- google: push & pull
def _google_body(ev: CalendarEvent) -> dict[str, Any]:
    body: dict[str, Any] = {
        "summary": ev.title,
        "description": (ev.description or "") + f"\n\nManaged by {settings.app_name}",
        "start": {"dateTime": ev.starts_at.isoformat(), "timeZone": "Asia/Kolkata"},
        "end": {"dateTime": ev.ends_at.isoformat(), "timeZone": "Asia/Kolkata"},
        "status": "cancelled" if ev.status == "cancelled" else ("tentative" if ev.status == "tentative" else "confirmed"),
        "extendedProperties": {"private": {APP_MARK: str(ev.id)}},
        "reminders": {"useDefault": True},
    }
    if ev.location:
        body["location"] = ev.location
    return body


async def push_event(db: AsyncSession, event_id: uuid.UUID) -> None:
    if not settings.google_enabled:
        return
    ev = await db.get(CalendarEvent, event_id)
    if ev is None or ev.source == "google":
        return
    conn = await connection(db, ev.owner_id)
    if conn is None:
        return
    token = await _access_token(db, conn)
    if not token:
        return
    cal = conn.google_calendar_id or "primary"
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=20, headers=headers) as http:
        if ev.google_event_id:
            resp = await http.put(f"{GOOGLE_API}/calendars/{cal}/events/{ev.google_event_id}", json=_google_body(ev))
            if resp.status_code in (404, 410):
                ev.google_event_id = None
        if not ev.google_event_id and ev.status != "cancelled":
            resp = await http.post(f"{GOOGLE_API}/calendars/{cal}/events", json=_google_body(ev))
            if resp.status_code in (200, 201):
                ev.google_event_id = resp.json().get("id")
    if resp.status_code >= 400 and resp.status_code not in (404, 410):
        conn.google_last_error = "Some events couldn't be copied to Google Calendar."
        log.warning("google push failed: %s", resp.status_code)
    else:
        ev.google_synced_at = now_utc()


async def delete_remote(db: AsyncSession, owner_id: uuid.UUID, google_event_id: str) -> None:
    if not settings.google_enabled:
        return
    conn = await connection(db, owner_id)
    if conn is None:
        return
    token = await _access_token(db, conn)
    if not token:
        return
    cal = conn.google_calendar_id or "primary"
    async with httpx.AsyncClient(timeout=20, headers={"Authorization": f"Bearer {token}"}) as http:
        await http.delete(f"{GOOGLE_API}/calendars/{cal}/events/{google_event_id}")


async def pull_busy(db: AsyncSession, user_id: uuid.UUID) -> int:
    """Import the user's own Google events (next 60 days) as private busy blocks."""
    conn = await connection(db, user_id)
    if conn is None or not settings.google_enabled:
        return 0
    token = await _access_token(db, conn)
    if not token:
        return 0
    cal = conn.google_calendar_id or "primary"
    now = now_utc()
    params = {
        "timeMin": now.isoformat(), "timeMax": (now + timedelta(days=60)).isoformat(),
        "singleEvents": "true", "orderBy": "startTime", "maxResults": "250",
    }
    async with httpx.AsyncClient(timeout=30, headers={"Authorization": f"Bearer {token}"}) as http:
        resp = await http.get(f"{GOOGLE_API}/calendars/{cal}/events", params=params)
    if resp.status_code != 200:
        conn.google_last_error = "Couldn't read your Google Calendar."
        return 0
    user = await db.get(User, user_id)
    from app.modules.tenants.models import TenantMember

    tenant_id = await db.scalar(select(TenantMember.tenant_id).where(TenantMember.user_id == user_id).limit(1))
    if tenant_id is None or user is None:
        return 0
    seen: set[str] = set()
    existing = {
        e.google_event_id: e
        for e in (await db.scalars(select(CalendarEvent).where(
            CalendarEvent.owner_id == user_id, CalendarEvent.source == "google"
        ))).all()
    }
    count = 0
    for item in resp.json().get("items", []):
        if (item.get("extendedProperties", {}).get("private", {}) or {}).get(APP_MARK):
            continue  # one of ours
        if item.get("status") == "cancelled" or item.get("transparency") == "transparent":
            continue
        start, end = item.get("start", {}), item.get("end", {})
        all_day = "date" in start
        try:
            if all_day:
                s = datetime.fromisoformat(start["date"]).replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
                e = datetime.fromisoformat(end["date"]).replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
            else:
                s = datetime.fromisoformat(start["dateTime"].replace("Z", "+00:00"))
                e = datetime.fromisoformat(end["dateTime"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            continue
        gid = item["id"]
        seen.add(gid)
        ev = existing.get(gid)
        if ev is None:
            ev = CalendarEvent(
                tenant_id=tenant_id, owner_id=user_id, kind="busy", source="google", share_with_client=False,
                google_event_id=gid, title="", starts_at=s, ends_at=e,
            )
            db.add(ev)
        ev.title = (item.get("summary") or "Busy (Google Calendar)")[:200]
        ev.starts_at, ev.ends_at, ev.all_day = s, e, all_day
        ev.status = "confirmed"
        ev.google_synced_at = now
        count += 1
    for gid, ev in existing.items():
        if gid not in seen and ev.starts_at >= now:
            await db.delete(ev)
    conn.google_last_sync_at = now
    conn.google_last_error = None
    return count
