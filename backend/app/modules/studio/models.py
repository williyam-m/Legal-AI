"""Legal work products: drafts (with versions and templates), review playbooks and document analyses."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class CaseProof(Base):
    __tablename__ = "case_proof"
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int]
    items: Mapped[list] = mapped_column(EncryptedJSON)
    editor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    edited_at: Mapped[datetime]


class LibraryTopic(UUIDPk, CreatedAt, Base):
    __tablename__ = "library_topics"
    __table_args__ = (Index("ix_library_topics_account", "tenant_id", "user_id"),)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    query: Mapped[str] = mapped_column(EncryptedText)


class Authority(UUIDPk, CreatedAt, Base):
    """Published legal texts only. Confidential matter records belong in documents."""

    __tablename__ = "authorities"
    __table_args__ = (
        UniqueConstraint("tenant_id", "lookup_key"),
        Index("ix_authorities_tenant_kind", "tenant_id", "kind", "as_of"),
        Index("ix_authorities_text", text(
            "to_tsvector('simple'::regconfig, (((title::text || ' '::text) || citation::text) || ' '::text) || body)"
        ), postgresql_using="gin"),
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(16))
    citation: Mapped[str] = mapped_column(String(180))
    lookup_key: Mapped[str] = mapped_column(String(400))
    title: Mapped[str] = mapped_column(String(250))
    jurisdiction: Mapped[str] = mapped_column(String(100))
    source_url: Mapped[str] = mapped_column(String(1500))
    as_of: Mapped[date]
    status: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(Text)


class DraftTemplate(UUIDPk, CreatedAt, Base):
    """A practice's own precedent / template. Built-in templates live in code (`templates.py`)."""

    __tablename__ = "draft_templates"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(48), default="custom")
    description: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text)
    fields: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Draft(UUIDPk, CreatedAt, Base):
    __tablename__ = "drafts"
    __table_args__ = (
        Index("ix_drafts_tenant_updated", "tenant_id", "updated_at"),
        Index("ix_drafts_case", "case_id"),
        Index("ix_drafts_client", "client_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(32), default="other")  # template category or freeform kind
    template_key: Mapped[str | None] = mapped_column(String(64))
    template_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("draft_templates.id", ondelete="SET NULL"))
    instructions: Mapped[str] = mapped_column(EncryptedText, default="")
    answers: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, default=dict)
    body: Mapped[str] = mapped_column(EncryptedText, default="")
    language: Mapped[str] = mapped_column(String(8), default="en")
    # generating | draft | client_review | changes_requested | approved | final | failed
    status: Mapped[str] = mapped_column(String(24), default="draft")
    version: Mapped[int] = mapped_column(Integer, default=1)
    client_comment: Mapped[str | None] = mapped_column(EncryptedText)
    signature_requested: Mapped[bool] = mapped_column(default=False, server_default="false")
    shared_at: Mapped[datetime | None]
    responded_at: Mapped[datetime | None]
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class DraftSignature(UUIDPk, CreatedAt, Base):
    __tablename__ = "draft_signatures"
    __table_args__ = (UniqueConstraint("draft_id", "version"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    draft_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drafts.id", ondelete="SET NULL"))
    version: Mapped[int]
    signer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    record: Mapped[dict] = mapped_column(EncryptedJSON)


class DraftVersion(UUIDPk, CreatedAt, Base):
    __tablename__ = "draft_versions"
    __table_args__ = (UniqueConstraint("draft_id", "version"),)

    draft_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(EncryptedText)
    note: Mapped[str] = mapped_column(String(240), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Playbook(UUIDPk, CreatedAt, Base):
    """A practice's standard positions, used to review agreements clause by clause."""

    __tablename__ = "playbooks"

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    doc_kind: Mapped[str] = mapped_column(String(48), default="agreement")
    rules: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Analysis(UUIDPk, CreatedAt, Base):
    """A background analysis of documents or drafts: playbook review, version comparison or translation."""

    __tablename__ = "analyses"
    __table_args__ = (Index("ix_analyses_tenant_created", "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # review | compare | translate
    title: Mapped[str] = mapped_column(String(240))
    status: Mapped[str] = mapped_column(String(16), default="processing")  # processing | ready | failed
    inputs: Mapped[list[Any]] = mapped_column(EncryptedJSON, default=list)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(EncryptedJSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None]
