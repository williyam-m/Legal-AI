"""Private time entries and issued client statements."""
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class Invoice(UUIDPk, CreatedAt, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "number"),
        Index("ix_invoices_case_date", "case_id", "created_at"),
        CheckConstraint("total > 0 AND paid BETWEEN 0 AND total", name="balance"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="RESTRICT"))
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="RESTRICT"))
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    number: Mapped[str] = mapped_column(String(40))
    due: Mapped[date]
    total: Mapped[int] = mapped_column(BigInteger)
    paid: Mapped[int] = mapped_column(BigInteger, default=0)
    statement: Mapped[dict] = mapped_column(EncryptedJSON)
    voided_at: Mapped[datetime | None]
    void_reason: Mapped[str | None] = mapped_column(EncryptedText)


class FeeEntry(UUIDPk, CreatedAt, Base):
    __tablename__ = "fee_entries"
    __table_args__ = (
        Index("ix_fee_entries_case", "case_id", "invoice_id"),
        Index("ix_fee_entries_running", "author_id", unique=True, postgresql_where=text("minutes IS NULL")),
        CheckConstraint("rate > 0 AND (minutes IS NULL OR minutes BETWEEN 0 AND 1440)", name="amount"),
    )
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id", ondelete="RESTRICT"))
    worked: Mapped[date]
    narrative: Mapped[str] = mapped_column(EncryptedText)
    code: Mapped[str] = mapped_column(String(32))
    rate: Mapped[int] = mapped_column(BigInteger)
    minutes: Mapped[int | None]  # null while running, zero for fixed fees


class Payment(UUIDPk, CreatedAt, Base):
    __tablename__ = "invoice_payments"
    __table_args__ = (
        UniqueConstraint("invoice_id", "request_id"),
        CheckConstraint("amount > 0", name="positive"),
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="RESTRICT"))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    request_id: Mapped[uuid.UUID]
    amount: Mapped[int] = mapped_column(BigInteger)
    reference: Mapped[str] = mapped_column(EncryptedText)
    received: Mapped[date]
    reversed_at: Mapped[datetime | None]
    reason: Mapped[str | None] = mapped_column(EncryptedText)
