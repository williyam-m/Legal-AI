"""Practice-only contract decisions, repeatable work and dispatch history."""
import uuid
from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON


class Contract(UUIDPk, CreatedAt, Base):
    __tablename__ = "contracts"
    __table_args__ = (Index("ix_contracts_case", "case_id"), Index("ix_contracts_notice", "notice_on", "stage"))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    stage: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int]
    details: Mapped[dict] = mapped_column(EncryptedJSON)
    history: Mapped[list] = mapped_column(EncryptedJSON)
    notice_on: Mapped[date | None]
    notified_at: Mapped[datetime | None]
    updated_at: Mapped[datetime]


class PracticeTemplate(UUIDPk, CreatedAt, Base):
    __tablename__ = "practice_templates"
    __table_args__ = (Index("ix_practice_templates_scope", "tenant_id", "kind"),)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))
    content: Mapped[dict] = mapped_column(EncryptedJSON)


class WorkflowRun(UUIDPk, CreatedAt, Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (UniqueConstraint("case_id", "request_id"), Index("ix_runs_contract", "contract_id"))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contracts.id", ondelete="CASCADE"))
    request_id: Mapped[uuid.UUID]
    record: Mapped[dict] = mapped_column(EncryptedJSON)


class Dispatch(UUIDPk, CreatedAt, Base):
    __tablename__ = "dispatches"
    __table_args__ = (Index("ix_dispatches_case", "case_id"),)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(16))
    revision: Mapped[int]
    record: Mapped[dict] = mapped_column(EncryptedJSON)
    updated_at: Mapped[datetime]
