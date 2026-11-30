from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.modules.auth.schemas import check_languages, check_practice_areas, resolve_location


class ProfileUpdate(BaseModel):
    headline: str | None = Field(default=None, max_length=160)
    bio: str | None = Field(default=None, max_length=4000)
    bar_council: str | None = Field(default=None, max_length=120)
    enrolment_number: str | None = Field(default=None, max_length=40)
    enrolment_year: int | None = Field(default=None, ge=1950, le=2100)
    practice_areas: list[str] | None = Field(default=None, max_length=8)
    courts: list[str] | None = Field(default=None, max_length=12)
    languages: list[str] | None = Field(default=None, max_length=8)
    state: str | None = None
    district: str | None = None
    city: str | None = Field(default=None, max_length=64)
    office_address: str | None = Field(default=None, max_length=500)
    consultation_fee: int | None = Field(default=None, ge=0, le=1_000_000)
    fee_note: str | None = Field(default=None, max_length=200)
    accepting_clients: bool | None = None
    availability: Literal["available", "busy", "away"] | None = None

    @field_validator("practice_areas")
    @classmethod
    def _areas(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        if not v:
            raise ValueError("Choose at least one practice area")
        return check_practice_areas(v)

    @field_validator("languages")
    @classmethod
    def _langs(cls, v: list[str] | None) -> list[str] | None:
        return check_languages(v) if v is not None else None

    @field_validator("courts")
    @classmethod
    def _courts(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return [c.strip()[:160] for c in v if c.strip()]

    @model_validator(mode="after")
    def _location(self) -> "ProfileUpdate":
        if self.state is not None or self.district is not None:
            self.state, self.district = resolve_location(self.state, self.district)
        return self


class ReviewCreate(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=1000)


class PracticeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=254)
