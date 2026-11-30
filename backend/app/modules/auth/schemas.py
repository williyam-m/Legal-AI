"""Request bodies for sign-up, sign-in and account settings."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.security import is_strong_password
from app.modules.india.catalog import LANGUAGES, PRACTICE_AREA_KEYS
from app.modules.india.locations import canonical_district, canonical_state

_PHONE_RE = re.compile(r"^(?:\+?91|0)?([6-9]\d{9})$")
PASSWORD_RULE = "Password must be at least 8 characters and include a letter and a number"


def normalize_phone(value: str | None) -> str | None:
    if value is None:
        return None
    compact = re.sub(r"[\s\-().]", "", value)
    if not compact:
        return None
    match = _PHONE_RE.match(compact)
    if not match:
        raise ValueError("Enter a valid 10-digit Indian mobile number")
    return "+91" + match.group(1)


def resolve_location(state: str | None, district: str | None) -> tuple[str, str]:
    canonical = canonical_state(state)
    if not canonical:
        raise ValueError("Choose a valid state")
    resolved = canonical_district(canonical, district)
    if not resolved:
        raise ValueError("Choose a valid district")
    return canonical, resolved


def check_languages(values: list[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        if value not in LANGUAGES:
            raise ValueError(f"Unsupported language: {value}")
        if value not in out:
            out.append(value)
    return out


def check_practice_areas(values: list[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        if value not in PRACTICE_AREA_KEYS:
            raise ValueError(f"Unknown practice area: {value}")
        if value not in out:
            out.append(value)
    return out


def clean_name(value: str) -> str:
    value = " ".join(value.split())
    if len(value) < 2:
        raise ValueError("Enter your full name")
    return value


class RegisterRequest(BaseModel):
    role: Literal["client", "lawyer"]
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    phone: str | None = None
    password: str = Field(max_length=128)
    state: str = "Tamil Nadu"
    district: str = "Chennai"
    preferred_language: str = "en"
    # lawyers only
    practice_areas: list[str] = Field(default_factory=list, max_length=8)
    languages: list[str] = Field(default_factory=list, max_length=8)
    bar_council: str | None = Field(default=None, max_length=120)
    enrolment_number: str | None = Field(default=None, max_length=40)
    enrolment_year: int | None = Field(default=None, ge=1950, le=2100)
    firm_name: str | None = Field(default=None, max_length=160)
    headline: str | None = Field(default=None, max_length=160)
    consultation_fee: int | None = Field(default=None, ge=0, le=1_000_000)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return clean_name(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not is_strong_password(v):
            raise ValueError(PASSWORD_RULE)
        return v

    @field_validator("preferred_language")
    @classmethod
    def _language(cls, v: str) -> str:
        return check_languages([v])[0]

    @field_validator("languages")
    @classmethod
    def _languages(cls, v: list[str]) -> list[str]:
        return check_languages(v)

    @field_validator("practice_areas")
    @classmethod
    def _areas(cls, v: list[str]) -> list[str]:
        return check_practice_areas(v)

    @model_validator(mode="after")
    def _check(self) -> "RegisterRequest":
        self.state, self.district = resolve_location(self.state, self.district)
        if self.role == "lawyer":
            if not self.practice_areas:
                raise ValueError("Choose at least one practice area")
            if not self.phone:
                raise ValueError("Add a mobile number so clients can reach you")
        return self


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class UpdateMeRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = None
    preferred_language: str | None = None
    state: str | None = None
    district: str | None = None

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return clean_name(v) if v is not None else None

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v)

    @field_validator("preferred_language")
    @classmethod
    def _language(cls, v: str | None) -> str | None:
        return check_languages([v])[0] if v else None

    @model_validator(mode="after")
    def _location(self) -> "UpdateMeRequest":
        if self.state is not None or self.district is not None:
            self.state, self.district = resolve_location(self.state, self.district)
        return self


class AcceptInviteRequest(BaseModel):
    token: str = Field(min_length=10, max_length=2000)
    password: str = Field(max_length=128)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not is_strong_password(v):
            raise ValueError(PASSWORD_RULE)
        return v


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not is_strong_password(v):
            raise ValueError(PASSWORD_RULE)
        return v
