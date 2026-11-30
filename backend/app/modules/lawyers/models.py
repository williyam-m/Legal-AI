from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, CreatedAt, UUIDPk


class LawyerProfile(CreatedAt, Base):
    __tablename__ = "lawyer_profiles"
    __table_args__ = (
        Index("ix_lawyer_profiles_location", "state", "district"),
        Index("ix_lawyer_profiles_practice_areas", "practice_areas", postgresql_using="gin"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    headline: Mapped[str] = mapped_column(String(160), default="")
    bio: Mapped[str] = mapped_column(Text, default="")
    bar_council: Mapped[str | None] = mapped_column(String(120))
    enrolment_number: Mapped[str | None] = mapped_column(String(40))
    enrolment_year: Mapped[int | None] = mapped_column(Integer)
    practice_areas: Mapped[list[str]] = mapped_column(ARRAY(String(48)), default=list)
    courts: Mapped[list[str]] = mapped_column(ARRAY(String(160)), default=list)
    languages: Mapped[list[str]] = mapped_column(ARRAY(String(8)), default=list)
    state: Mapped[str] = mapped_column(String(64))
    district: Mapped[str] = mapped_column(String(64))
    city: Mapped[str | None] = mapped_column(String(64))
    office_address: Mapped[str | None] = mapped_column(Text)
    consultation_fee: Mapped[int | None] = mapped_column(Integer)
    fee_note: Mapped[str | None] = mapped_column(String(200))
    rating_avg: Mapped[float] = mapped_column(Float, default=0.0)
    rating_count: Mapped[int] = mapped_column(Integer, default=0)
    cases_handled: Mapped[int] = mapped_column(Integer, default=0)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    accepting_clients: Mapped[bool] = mapped_column(Boolean, default=True)
    availability: Mapped[str] = mapped_column(String(16), default="available")  # available|busy|away
    photo_url: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class LawyerReview(UUIDPk, CreatedAt, Base):
    __tablename__ = "lawyer_reviews"
    __table_args__ = (UniqueConstraint("lawyer_id", "client_id"),)

    lawyer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    rating: Mapped[int] = mapped_column(SmallInteger)
    comment: Mapped[str] = mapped_column(Text, default="")
