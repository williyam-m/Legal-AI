from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.modules.auth.schemas import check_languages, clean_name, normalize_phone, resolve_location
from app.modules.india.catalog import PRACTICE_AREA_KEYS


def _area(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    if v not in PRACTICE_AREA_KEYS:
        raise ValueError("Choose a valid area of law")
    return v


class Intake(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    language: Literal["en", "ta", "hi"] = "en"
    opponent: str = Field(default="", max_length=160)
    has_proceedings: bool
    reference: str = Field(default="", max_length=120)
    deadline: date | None = None
    goal: str = Field(min_length=2, max_length=600)


class ConsultationRequest(BaseModel):
    intake: Intake | None = None
    lawyer_id: uuid.UUID | None = None
    lawyer_slug: str | None = Field(default=None, max_length=100)
    practice_area: str | None = None
    subject: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=4000)
    preferred_contact: Literal["chat", "call", "in_person"] = "chat"

    @field_validator("practice_area")
    @classmethod
    def _check_area(cls, v: str | None) -> str | None:
        return _area(v)

    @model_validator(mode="after")
    def _target(self) -> "ConsultationRequest":
        if not self.lawyer_id and not self.lawyer_slug:
            raise ValueError("Choose a lawyer")
        self.subject = " ".join(self.subject.split())
        self.description = self.description.strip()
        return self


class Respond(BaseModel):
    message: str | None = Field(default=None, max_length=2000)


class Decline(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class AddClient(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = None
    preferred_language: str = "en"
    state: str = "Tamil Nadu"
    district: str = "Chennai"
    practice_area: str | None = None
    subject: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=4000)

    @field_validator("practice_area")
    @classmethod
    def _check_area(cls, v: str | None) -> str | None:
        return _area(v)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, v: str) -> str:
        return check_languages([v])[0]

    @model_validator(mode="after")
    def _loc(self) -> "AddClient":
        self.state, self.district = resolve_location(self.state, self.district)
        return self
