"""Time helpers. Everything is stored in UTC and presented in Indian Standard Time."""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.core.config import settings

IST = ZoneInfo(settings.timezone)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_ist() -> datetime:
    return datetime.now(IST)


def to_ist(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def ensure_aware(dt: datetime | None) -> datetime | None:
    """Naive datetimes coming from users are interpreted as Indian Standard Time."""
    if dt is None:
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt


def fmt_date(dt: datetime | date) -> str:
    """e.g. 'Thu, 4 Dec 2026'"""
    if isinstance(dt, datetime):
        dt = to_ist(dt)
    return f"{dt:%a}, {dt.day} {dt:%b %Y}"


def fmt_time(dt: datetime) -> str:
    """e.g. '10:30 AM'"""
    local = to_ist(dt)
    return local.strftime("%I:%M %p").lstrip("0")


def fmt_datetime(dt: datetime) -> str:
    return f"{fmt_date(dt)}, {fmt_time(dt)}"


def humanize_delta(target: datetime, base: datetime | None = None) -> str:
    base = base or now_utc()
    seconds = int((target - base).total_seconds())
    if seconds < 0:
        return "already passed"
    hours, minutes = divmod(seconds // 60, 60)
    days, hours = divmod(hours, 24)
    if days >= 1:
        return f"in {days} day{'s' if days > 1 else ''}"
    if hours >= 1:
        return f"in {hours} hour{'s' if hours > 1 else ''}"
    return f"in {max(minutes, 1)} minute{'s' if minutes != 1 else ''}"
