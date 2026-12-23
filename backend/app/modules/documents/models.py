from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class Document(UUIDPk, CreatedAt, Base):
    __tablename__ = "documents"
    __table_args__ = (Index("ix_documents_tenant_case", "tenant_id", "case_id"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    uploader_role: Mapped[str] = mapped_column(String(16))  # lawyer|client|system
    original_name: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(500))
    mime_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    visibility: Mapped[str] = mapped_column(String(16), default="client")  # client|internal
    status: Mapped[str] = mapped_column(String(16), default="uploaded")  # uploaded|processing|ready|failed
    doc_type: Mapped[str | None] = mapped_column(String(48))
    title: Mapped[str | None] = mapped_column(String(255))
    summary: Mapped[str | None] = mapped_column(EncryptedText)
    extracted: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, default=dict)
    text_content: Mapped[str | None] = mapped_column(EncryptedText)
    page_count: Mapped[int | None] = mapped_column(Integer)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    workspace: Mapped[dict | None] = mapped_column(EncryptedJSON)
    processed_at: Mapped[datetime | None]
