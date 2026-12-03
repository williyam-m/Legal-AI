"""Per-lawyer assistant configuration (validated; stored as JSON on AssistantSettings)."""
from __future__ import annotations

import re
from datetime import datetime, time
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.timeutil import to_ist
from app.modules.india.catalog import LANGUAGES

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def parse_hhmm(value: str) -> time:
    h, m = value.split(":")
    return time(int(h), int(m))


class _Model(BaseModel):
    model_config = {"extra": "ignore"}


class OfficeHours(_Model):
    days: list[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5])  # Mon=0 .. Sun=6
    start: str = "10:00"
    end: str = "19:00"

    @field_validator("days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        days = sorted({d for d in v if 0 <= d <= 6})
        if not days:
            raise ValueError("Choose at least one working day")
        return days

    @field_validator("start", "end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("Use the HH:MM format for times")
        return v

    def contains(self, dt: datetime) -> bool:
        local = to_ist(dt)
        if local.weekday() not in self.days:
            return False
        return parse_hhmm(self.start) <= local.time() < parse_hhmm(self.end)


class InboundChat(_Model):
    enabled: bool = True
    mode: Literal["when_away", "outside_hours", "always"] = "when_away"


class InboundCalls(_Model):
    enabled: bool = True
    # when_away: answer straight away if you are offline/away; also after the ring time if unanswered
    mode: Literal["when_away", "always"] = "when_away"
    ring_seconds: int = Field(default=25, ge=10, le=60)


class CallTranscripts(_Model):
    # Transcribe calls between people (voice and video) and save them to the case memory.
    enabled: bool = True


class Capabilities(_Model):
    share_case_updates: bool = True
    share_hearing_dates: bool = True
    schedule_appointments: bool = True
    answer_legal_questions: bool = True
    take_messages: bool = True
    request_documents: bool = True


class Appointments(_Model):
    duration_minutes: int = Field(default=30, ge=15, le=120)
    buffer_minutes: int = Field(default=10, ge=0, le=60)
    min_notice_hours: int = Field(default=3, ge=0, le=72)
    max_days_ahead: int = Field(default=21, ge=1, le=90)
    modes: list[Literal["call", "video", "in_person"]] = Field(default_factory=lambda: ["call", "in_person"])
    auto_confirm: bool = True


class ReminderRule(_Model):
    enabled: bool = True
    channel: Literal["call", "message"] = "message"
    offsets_hours: list[int] = Field(default_factory=lambda: [24])

    @field_validator("offsets_hours")
    @classmethod
    def _offsets(cls, v: list[int]) -> list[int]:
        return sorted({h for h in v if 0 <= h <= 24 * 14}, reverse=True)[:4]


class Outbound(_Model):
    enabled: bool = True
    hearing_reminders: ReminderRule = Field(
        default_factory=lambda: ReminderRule(channel="call", offsets_hours=[48, 3])
    )
    appointment_reminders: ReminderRule = Field(
        default_factory=lambda: ReminderRule(channel="message", offsets_hours=[24, 1])
    )
    deadline_reminders: ReminderRule = Field(
        default_factory=lambda: ReminderRule(channel="message", offsets_hours=[48])
    )
    document_requests: ReminderRule = Field(
        default_factory=lambda: ReminderRule(channel="message", offsets_hours=[0])
    )
    case_updates: ReminderRule = Field(default_factory=lambda: ReminderRule(channel="message", offsets_hours=[0]))
    quiet_start: str = "21:00"
    quiet_end: str = "08:00"
    max_attempts: int = Field(default=2, ge=1, le=5)
    retry_minutes: int = Field(default=30, ge=5, le=240)

    @field_validator("quiet_start", "quiet_end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("Use the HH:MM format for times")
        return v

    def in_quiet_hours(self, dt: datetime) -> bool:
        t = to_ist(dt).time()
        start, end = parse_hhmm(self.quiet_start), parse_hhmm(self.quiet_end)
        if start == end:
            return False
        if start < end:
            return start <= t < end
        return t >= start or t < end


class Persona(_Model):
    name: str = Field(default="Legal AI Assistant", min_length=2, max_length=40)
    tone: Literal["warm", "formal", "concise"] = "warm"
    languages: list[str] = Field(default_factory=lambda: ["en", "ta"])
    greeting: str = Field(default="", max_length=300)
    custom_instructions: str = Field(default="", max_length=1500)

    @field_validator("languages")
    @classmethod
    def _langs(cls, v: list[str]) -> list[str]:
        out = [x for x in dict.fromkeys(v) if x in LANGUAGES]
        return out or ["en"]


class Escalation(_Model):
    keywords: list[str] = Field(
        default_factory=lambda: ["arrest", "arrested", "police", "custody", "raid", "emergency", "urgent", "summons"]
    )
    notify_lawyer: bool = True

    @field_validator("keywords")
    @classmethod
    def _kw(cls, v: list[str]) -> list[str]:
        return [k.strip().lower() for k in v if k.strip()][:30]


class AssistantConfig(_Model):
    enabled: bool = True
    inbound_chat: InboundChat = Field(default_factory=InboundChat)
    inbound_calls: InboundCalls = Field(default_factory=InboundCalls)
    call_transcripts: CallTranscripts = Field(default_factory=CallTranscripts)
    capabilities: Capabilities = Field(default_factory=Capabilities)
    office_hours: OfficeHours = Field(default_factory=OfficeHours)
    appointments: Appointments = Field(default_factory=Appointments)
    outbound: Outbound = Field(default_factory=Outbound)
    persona: Persona = Field(default_factory=Persona)
    escalation: Escalation = Field(default_factory=Escalation)


def default_config(lawyer_name: str | None = None) -> dict[str, Any]:
    cfg = AssistantConfig()
    if lawyer_name:
        first = lawyer_name.split()[0]
        cfg.persona.name = f"{first}'s Assistant"[:40]
    return cfg.model_dump()


def load_config(raw: dict[str, Any] | None) -> AssistantConfig:
    try:
        return AssistantConfig.model_validate(raw or {})
    except Exception:
        return AssistantConfig()
