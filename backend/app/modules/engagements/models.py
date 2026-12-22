from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class Engagement(UUIDPk, CreatedAt, Base):
    """Client <-> lawyer relationship. Starts as a consultation request."""

    __tablename__ = "engagements"
    __table_args__ = (
        Index("ix_engagements_lawyer_status", "lawyer_id", "status"),
        Index("ix_engagements_client_status", "client_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16), default="requested")  # requested|active|declined|closed
    practice_area: Mapped[str | None] = mapped_column(String(48))
    subject: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(EncryptedText, default="")
    intake: Mapped[dict | None] = mapped_column(EncryptedJSON)
    preferred_contact: Mapped[str] = mapped_column(String(16), default="chat")  # chat|call|in_person
    decline_reason: Mapped[str | None] = mapped_column(EncryptedText)
    responded_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
