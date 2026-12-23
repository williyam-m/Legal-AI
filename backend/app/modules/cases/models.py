from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class Case(UUIDPk, CreatedAt, Base):
    __tablename__ = "cases"
    __table_args__ = (
        Index("ix_cases_tenant_status", "tenant_id", "status"),
        Index("ix_cases_watch", "feed_checked", postgresql_where=text("watch_cnr IS NOT NULL")),
        Index("ix_cases_client", "client_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    lead_lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    engagement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("engagements.id", ondelete="SET NULL"))

    title: Mapped[str] = mapped_column(String(200))
    case_number: Mapped[str | None] = mapped_column(String(80))
    watch_cnr: Mapped[str | None] = mapped_column(String(16))
    feed_checked: Mapped[datetime | None]
    feed_failed: Mapped[bool] = mapped_column(server_default="false")
    cnr_number: Mapped[str | None] = mapped_column(String(16))
    practice_area: Mapped[str] = mapped_column(String(48))
    case_type: Mapped[str] = mapped_column(String(48))
    track: Mapped[str] = mapped_column(String(24))  # process template key
    stage: Mapped[str] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|on_hold|closed
    priority: Mapped[str] = mapped_column(String(16), default="normal")  # normal|high

    court_type: Mapped[str | None] = mapped_column(String(48))
    court_name: Mapped[str | None] = mapped_column(String(200))
    court_state: Mapped[str | None] = mapped_column(String(64))
    court_district: Mapped[str | None] = mapped_column(String(64))
    judge: Mapped[str | None] = mapped_column(String(120))

    client_role: Mapped[str | None] = mapped_column(String(32))
    opposing_party: Mapped[str | None] = mapped_column(String(200))
    opposing_counsel: Mapped[str | None] = mapped_column(String(160))
    acts_sections: Mapped[list[str]] = mapped_column(ARRAY(String(120)), default=list)
    filing_date: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str] = mapped_column(EncryptedText, default="")
    outcome: Mapped[str | None] = mapped_column(EncryptedText)
    closed_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Hearing(UUIDPk, CreatedAt, Base):
    __tablename__ = "hearings"
    __table_args__ = (Index("ix_hearings_tenant_starts", "tenant_id", "starts_at"),)
    revision: Mapped[int] = mapped_column(server_default="1")
    __mapper_args__ = {"version_id_col": revision, "eager_defaults": True}

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime | None]
    court_name: Mapped[str | None] = mapped_column(String(200))
    court_hall: Mapped[str | None] = mapped_column(String(60))
    judge: Mapped[str | None] = mapped_column(String(120))
    purpose: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16), default="scheduled")  # scheduled|completed|adjourned|cancelled
    outcome_notes: Mapped[str | None] = mapped_column(EncryptedText)
    client_must_attend: Mapped[bool] = mapped_column(default=True)


class CaseTask(UUIDPk, CreatedAt, Base):
    __tablename__ = "case_tasks"
    revision: Mapped[int] = mapped_column(server_default="1")
    __mapper_args__ = {"version_id_col": revision, "eager_defaults": True}
    __table_args__ = (
        CheckConstraint("owner_id IS NULL OR assignee = 'lawyer'", name="task_owner"),
        CheckConstraint("expected_type IS NULL OR (assignee = 'client' AND kind = 'document')", name="task_review"),
        Index("ix_case_tasks_member", "tenant_id", "owner_id", "status"),
        Index("ix_case_tasks_hearing", "hearing_id", "status", postgresql_where=text("hearing_id IS NOT NULL")),
        Index("ix_case_tasks_tenant_due", "tenant_id", "due_at"),
        Index("ix_case_tasks_client_status_due", "client_id", "assignee", "status", "due_at"),
        Index("ix_case_tasks_tenant_status_due", "tenant_id", "status", "due_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    hearing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("hearings.id", ondelete="SET NULL"))
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(EncryptedText, default="")
    kind: Mapped[str] = mapped_column(String(16), default="other")  # document|filing|payment|callback|other
    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expected_type: Mapped[str | None] = mapped_column(String(48))
    assignee: Mapped[str] = mapped_column(String(16), default="lawyer")  # lawyer|client
    due_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|done|cancelled
    priority: Mapped[str] = mapped_column(String(16), default="normal")
    completed_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by_assistant: Mapped[bool] = mapped_column(default=False)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))

    @hybrid_property
    def awaiting_review(self) -> bool:
        return self.status == "open" and self.expected_type is not None and self.document_id is not None

    @awaiting_review.inplace.expression
    @classmethod
    def _review_expression(cls):
        return (cls.status == "open") & cls.expected_type.is_not(None) & cls.document_id.is_not(None)


class CaseNote(UUIDPk, CreatedAt, Base):
    __tablename__ = "case_notes"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body: Mapped[str] = mapped_column(EncryptedText)
    visibility: Mapped[str] = mapped_column(String(16), default="internal")  # internal|client
    source: Mapped[str] = mapped_column(String(16), default="typed")  # typed|voice


class CaseEvent(UUIDPk, CreatedAt, Base):
    """Timeline entry: the chronological memory of a case."""

    __tablename__ = "case_events"
    __table_args__ = (Index("ix_case_events_case_created", "case_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(240))
    detail: Mapped[str] = mapped_column(EncryptedText, default="")
    visibility: Mapped[str] = mapped_column(String(16), default="client")  # internal|client
    actor_type: Mapped[str] = mapped_column(String(16), default="system")  # lawyer|client|assistant|system
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    ref_type: Mapped[str | None] = mapped_column(String(24))
    ref_id: Mapped[uuid.UUID | None]


class CourtRecord(UUIDPk, CreatedAt, Base):
    __tablename__ = "court_records"
    __table_args__ = (UniqueConstraint("case_id", "fingerprint"),)

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(EncryptedJSON)
    origin: Mapped[str] = mapped_column(String(16))
    decision: Mapped[str | None] = mapped_column(String(16))
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
