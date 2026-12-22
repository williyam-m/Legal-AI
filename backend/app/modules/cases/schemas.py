from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.timeutil import ensure_aware
from app.modules.india.catalog import CASE_TYPE_BY_KEY, CLIENT_ROLES, COURT_TYPE_KEYS, track_stages
from app.modules.india.locations import canonical_district, canonical_state

_CNR_RE = re.compile(r"^[A-Z]{4}\d{12}$")


def _cnr(v: str | None) -> str | None:
    if v is None:
        return None
    compact = re.sub(r"[\s\-]", "", v).upper()
    if not compact:
        return None
    if not _CNR_RE.match(compact):
        raise ValueError("CNR number should be 16 characters, like TNCH010012342024")
    return compact


def _court_type(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    if v not in COURT_TYPE_KEYS:
        raise ValueError("Choose a valid court")
    return v


def _client_role(v: str | None) -> str | None:
    if v in (None, ""):
        return None
    if v not in CLIENT_ROLES:
        raise ValueError("Choose a valid role for the client")
    return v


def _sections(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    return [s.strip()[:120] for s in v if s and s.strip()][:20]


class _CaseFields(BaseModel):
    case_number: str | None = Field(default=None, max_length=80)
    cnr_number: str | None = None
    court_type: str | None = None
    court_name: str | None = Field(default=None, max_length=200)
    court_state: str | None = Field(default=None, max_length=64)
    court_district: str | None = Field(default=None, max_length=64)
    judge: str | None = Field(default=None, max_length=120)
    client_role: str | None = None
    opposing_party: str | None = Field(default=None, max_length=200)
    opposing_counsel: str | None = Field(default=None, max_length=160)
    acts_sections: list[str] | None = Field(default=None, max_length=20)
    filing_date: date | None = None
    description: str | None = Field(default=None, max_length=8000)
    priority: Literal["normal", "high"] | None = None

    @field_validator("cnr_number")
    @classmethod
    def _v_cnr(cls, v: str | None) -> str | None:
        return _cnr(v)

    @field_validator("court_type")
    @classmethod
    def _v_court(cls, v: str | None) -> str | None:
        return _court_type(v)

    @field_validator("client_role")
    @classmethod
    def _v_role(cls, v: str | None) -> str | None:
        return _client_role(v)

    @field_validator("acts_sections")
    @classmethod
    def _v_sections(cls, v: list[str] | None) -> list[str] | None:
        return _sections(v)

    @model_validator(mode="after")
    def _v_court_location(self):
        if self.court_state:
            state = canonical_state(self.court_state)
            if not state:
                raise ValueError("Choose a valid state for the court")
            self.court_state = state
            if self.court_district:
                district = canonical_district(state, self.court_district)
                if not district:
                    raise ValueError("Choose a valid district for the court")
                self.court_district = district
        return self


class CaseCreate(_CaseFields):
    client_id: uuid.UUID
    engagement_id: uuid.UUID | None = None
    title: str = Field(min_length=3, max_length=200)
    case_type: str
    stage: str | None = None

    @model_validator(mode="after")
    def _v_type(self) -> "CaseCreate":
        ct = CASE_TYPE_BY_KEY.get(self.case_type)
        if ct is None:
            raise ValueError("Choose a valid case type")
        keys = [s["key"] for s in track_stages(ct["track"])]
        if self.stage is None:
            self.stage = keys[0]
        elif self.stage not in keys:
            raise ValueError("Choose a valid stage for this case type")
        self.title = " ".join(self.title.split())
        if len(self.title) < 3:
            raise ValueError("Enter a case title of at least three characters.")
        return self


class CaseUpdate(_CaseFields):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    stage: str | None = None
    status: Literal["open", "on_hold", "closed"] | None = None
    outcome: str | None = Field(default=None, max_length=4000)
    stage_note: str | None = Field(default=None, max_length=1000)


class HearingCreate(BaseModel):
    starts_at: datetime
    ends_at: datetime | None = None
    court_name: str | None = Field(default=None, max_length=200)
    court_hall: str | None = Field(default=None, max_length=60)
    judge: str | None = Field(default=None, max_length=120)
    purpose: str = Field(default="", max_length=200)
    client_must_attend: bool = True

    @model_validator(mode="after")
    def _times(self) -> "HearingCreate":
        self.starts_at = ensure_aware(self.starts_at)
        self.ends_at = ensure_aware(self.ends_at)
        if self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("End time must be after the start time")
        return self


class ReviewedTask(BaseModel):
    """One open, linked task in the practice's snapshot. No date means keep the deadline."""
    model_config = {"extra": "forbid"}

    id: uuid.UUID
    revision: int = Field(ge=1)
    due_at: datetime | None = None

    _due = field_validator("due_at")(ensure_aware)


class HearingUpdate(BaseModel):
    expected_revision: int | None = Field(default=None, ge=1)
    task_review: list[ReviewedTask] | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    court_name: str | None = Field(default=None, max_length=200)
    court_hall: str | None = Field(default=None, max_length=60)
    judge: str | None = Field(default=None, max_length=120)
    purpose: str | None = Field(default=None, max_length=200)
    client_must_attend: bool | None = None
    status: Literal["scheduled", "completed", "adjourned", "cancelled"] | None = None
    outcome_notes: str | None = Field(default=None, max_length=4000)
    next_date: datetime | None = None
    next_purpose: str | None = Field(default=None, max_length=200)

    @field_validator("starts_at", "ends_at", "next_date")
    @classmethod
    def _times(cls, value: datetime | None) -> datetime | None:
        return ensure_aware(value)

    @model_validator(mode="after")
    def _review(self) -> "HearingUpdate":
        if self.task_review is not None:
            if self.expected_revision is None:
                raise ValueError("Review the current hearing before changing deadlines.")
            if len({item.id for item in self.task_review}) != len(self.task_review):
                raise ValueError("Review each task only once.")
            if sum(item.due_at is not None for item in self.task_review) > 100:
                raise ValueError("Change up to 100 deadlines at once.")
        return self


def _task_title(value: str | None) -> str | None:
    if value is None:
        return None
    title = " ".join(value.split())
    if len(title) < 2:
        raise ValueError("Enter a task title of at least two characters.")
    return title


class TaskCreate(BaseModel):
    hearing_id: uuid.UUID | None = None
    hearing_revision: int | None = Field(default=None, ge=1)
    source_document_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    kind: Literal["document", "filing", "payment", "callback", "other"] = "other"
    owner_id: uuid.UUID | None = None
    expected_type: str | None = Field(default=None, min_length=1, max_length=48)
    assignee: Literal["lawyer", "client"] = "lawyer"
    due_at: datetime | None = None
    priority: Literal["normal", "high"] = "normal"
    client_id: uuid.UUID | None = None

    _title = field_validator("title")(_task_title)
    _due = field_validator("due_at")(ensure_aware)


class TaskUpdate(BaseModel):
    expected_revision: int | None = Field(default=None, ge=1)
    hearing_id: uuid.UUID | None = None
    hearing_revision: int | None = Field(default=None, ge=1)
    owner_id: uuid.UUID | None = None
    model_config = {"extra": "forbid"}

    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    due_at: datetime | None = None
    priority: Literal["normal", "high"] | None = None
    status: Literal["open", "done", "cancelled"] | None = None

    _title = field_validator("title")(_task_title)
    _due = field_validator("due_at")(ensure_aware)


class NoteCreate(BaseModel):
    body: str = Field(min_length=1, max_length=8000)
    visibility: Literal["internal", "client"] = "internal"
    source: Literal["typed", "voice"] = "typed"
