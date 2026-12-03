from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedText


class AssistantSettings(Base):
    """Per-lawyer configuration of the inbound + outbound assistant."""

    __tablename__ = "assistant_settings"

    lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class AssistantAction(UUIDPk, CreatedAt, Base):
    """Audit log of everything the assistant did on a lawyer's behalf."""

    __tablename__ = "assistant_actions"
    __table_args__ = (Index("ix_assistant_actions_lawyer_created", "lawyer_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"))
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL"))
    channel: Mapped[str] = mapped_column(String(16))  # chat|call|outbound|copilot
    action: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(EncryptedText)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Outreach(UUIDPk, CreatedAt, Base):
    """An outbound contact (reminder / update) planned or performed by the assistant."""

    __tablename__ = "outreach"
    __table_args__ = (
        Index("ix_outreach_status_scheduled", "status", "scheduled_for"),
        Index("ix_outreach_lawyer_created", "lawyer_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    # hearing_reminder|appointment_reminder|deadline_reminder|document_request|case_update|custom
    ref_type: Mapped[str | None] = mapped_column(String(24))
    ref_id: Mapped[uuid.UUID | None]
    dedupe_key: Mapped[str | None] = mapped_column(String(160), unique=True)
    channel: Mapped[str] = mapped_column(String(16))  # call|message
    scheduled_for: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(16), default="scheduled")
    # scheduled|in_progress|completed|no_answer|failed|cancelled|skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_attempt_at: Mapped[datetime | None]
    message: Mapped[str] = mapped_column(EncryptedText, default="")
    note: Mapped[str] = mapped_column(EncryptedText, default="")
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    call_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("calls.id", ondelete="SET NULL", use_alter=True))
    created_by: Mapped[str] = mapped_column(String(16), default="system")  # system|lawyer
    completed_at: Mapped[datetime | None]
