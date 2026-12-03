from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class Call(UUIDPk, CreatedAt, Base):
    __tablename__ = "calls"
    __table_args__ = (Index("ix_calls_tenant_created", "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    caller_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    direction: Mapped[str] = mapped_column(String(24))  # client_to_lawyer|lawyer_to_client|assistant_outbound
    handled_by: Mapped[str] = mapped_column(String(16), default="human")  # human|assistant
    media: Mapped[str] = mapped_column(String(8), default="audio", server_default="audio")  # audio|video
    status: Mapped[str] = mapped_column(String(16), default="ringing")
    # ringing|active|ended|missed|declined|no_answer|failed
    answered_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    end_reason: Mapped[str | None] = mapped_column(String(32))
    transcript: Mapped[list[Any]] = mapped_column(EncryptedJSON, default=list)
    summary: Mapped[str | None] = mapped_column(EncryptedText)
    outreach_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("outreach.id", ondelete="SET NULL"))
    meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
