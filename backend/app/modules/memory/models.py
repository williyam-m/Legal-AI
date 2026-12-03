from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.core.database import Base, CreatedAt, UUIDPk
from app.core.encrypted import EncryptedJSON, EncryptedText


class MemoryItem(UUIDPk, CreatedAt, Base):
    """A retrievable unit of case memory (document chunk, message, note, event, call transcript)."""

    __tablename__ = "memory_items"
    __table_args__ = (
        Index("ix_memory_items_case", "case_id"),
        Index("ix_memory_items_client_tenant", "tenant_id", "client_id"),
        Index("ix_memory_items_source", "source_type", "source_id"),
        Index(
            "ix_memory_items_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_memory_items_tsv", "tsv", postgresql_using="gin"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    case_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    client_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source_type: Mapped[str] = mapped_column(String(24))  # case|document|conversation|note|event|call|hearing
    source_id: Mapped[uuid.UUID]
    chunk_index: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(EncryptedText, default="")
    content: Mapped[str] = mapped_column(EncryptedText)
    visibility: Mapped[str] = mapped_column(String(16), default="client")  # client|internal
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.embed_dim))
    # Blind keyword index: keyed hashes of the words (core.crypto.blind_terms), never the words themselves.
    tsv: Mapped[str | None] = mapped_column(TSVECTOR)


class CaseMemory(Base):
    """Rolling AI brief for a case, regenerated as the case evolves."""

    __tablename__ = "case_memories"

    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"))
    summary: Mapped[str] = mapped_column(EncryptedText, default="")
    client_summary: Mapped[str] = mapped_column(EncryptedText, default="")
    key_facts: Mapped[list[Any]] = mapped_column(EncryptedJSON, default=list)
    next_steps: Mapped[list[Any]] = mapped_column(EncryptedJSON, default=list)
    risks: Mapped[list[Any]] = mapped_column(EncryptedJSON, default=list)
    source_hash: Mapped[str] = mapped_column(String(64), default="")
    generated_by: Mapped[str] = mapped_column(String(16), default="assistant")  # assistant|fallback
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
