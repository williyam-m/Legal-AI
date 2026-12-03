from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedText


class CalendarEvent(UUIDPk, CreatedAt, Base):
    __tablename__ = "calendar_events"
    __table_args__ = (
        Index("ix_calendar_events_owner_starts", "owner_id", "starts_at"),
        Index("ix_calendar_events_client_starts", "client_id", "starts_at"),
        Index("ix_calendar_events_hearing", "hearing_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))  # lawyer
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    hearing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hearings.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # hearing|appointment|meeting|deadline|reminder|personal|busy
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(EncryptedText, default="")
    location: Mapped[str | None] = mapped_column(String(255))
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="confirmed")  # confirmed|tentative|cancelled
    source: Mapped[str] = mapped_column(String(16), default="manual")  # manual|assistant|hearing|client|google
    meeting_mode: Mapped[str | None] = mapped_column(String(16))  # in_person|call|video
    share_with_client: Mapped[bool] = mapped_column(Boolean, default=True)
    google_event_id: Mapped[str | None] = mapped_column(String(255), index=True)
    google_synced_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class CalendarConnection(Base):
    """Per-user calendar integrations: Google OAuth tokens + private subscription feed."""

    __tablename__ = "calendar_connections"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    feed_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    feed_token_enc: Mapped[str | None] = mapped_column(Text)
    google_email: Mapped[str | None] = mapped_column(String(254))
    google_refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    google_access_token_enc: Mapped[str | None] = mapped_column(Text)
    google_access_expires_at: Mapped[datetime | None]
    google_calendar_id: Mapped[str | None] = mapped_column(String(255))
    google_sync_token: Mapped[str | None] = mapped_column(Text)
    google_connected_at: Mapped[datetime | None]
    google_last_sync_at: Mapped[datetime | None]
    google_last_error: Mapped[str | None] = mapped_column(Text)
