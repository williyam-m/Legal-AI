"""Request contracts, deadline preservation and production defaults (no services required)."""
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.security import origin_allowed
from app.modules.calendar.router import EventUpdate
from app.modules.cases.schemas import CaseCreate, HearingUpdate, TaskCreate, TaskUpdate
from app.modules.cases.workspace import TaskSearch


@pytest.mark.parametrize("model, payload", [
    (TaskUpdate, {"status": "done"}),
    (TaskUpdate, {"description": "bring original"}),
    (TaskUpdate, {"due_at": None}),
    (HearingUpdate, {"status": "adjourned"}),
    (EventUpdate, {"status": "confirmed"}),
])
def test_patch_keeps_omitted_fields_omitted(model, payload):
    assert model(**payload).model_dump(exclude_unset=True) == payload


def test_time_zones_and_whitespace():
    assert TaskUpdate(due_at="2027-03-05T12:15").due_at.utcoffset() == timedelta(hours=5, minutes=30)
    assert TaskUpdate(due_at="2027-03-05T12:15Z").due_at.utcoffset() == timedelta()
    assert TaskCreate(title="  Check    filing  ").title == "Check filing"
    assert HearingUpdate(starts_at="2027-03-05T12:15").model_fields_set == {"starts_at"}


@pytest.mark.parametrize("model, payload", [
    (CaseCreate, {"title": "    ", "case_type": "cheque_138", "client_id": "00000000-0000-0000-0000-000000000001"}),
    (TaskCreate, {"title": "    "}),
    (TaskUpdate, {"title": "a  "}),
    (TaskUpdate, {"assignee": "client"}),
    (TaskSearch, {"limit": 101}),
    (TaskSearch, {"page": 0}),
    (TaskSearch, {"q": "x" * 101}),
    (TaskSearch, {"view": "cancelled"}),
    (TaskSearch, {"tenant_id": "other"}),
])
def test_invalid_inputs(model, payload):
    with pytest.raises(ValidationError):
        model(**payload)


PRODUCTION = dict(app_env="production", secret_key="s" * 48, encryption_key="e" * 48,
                  cookie_secure=True, demo_mode=False, rate_limits_enabled=True,
                  public_base_url="https://legal.example", cors_origins="https://app.example")


@pytest.mark.parametrize("change", [
    {"demo_mode": True}, {"rate_limits_enabled": False}, {"cookie_secure": False},
    {"secret_key": "change-me"}, {"encryption_key": "short"}, {"encryption_key": PRODUCTION["secret_key"]},
    {"public_base_url": "http://legal.example"}, {"cors_origins": "https://*.example"},
    {"cors_origins": "https://app.example/path"}, {"cors_origins": "https://app.example:99999"},
])
def test_production_refuses_unsafe_settings(change):
    with pytest.raises(ValidationError):
        Settings(**(PRODUCTION | change))


def test_production_uses_explicit_browser_origins(monkeypatch):
    config = Settings(**PRODUCTION)
    for field in ("app_env", "public_base_url", "cors_origins"):
        monkeypatch.setattr(settings, field, getattr(config, field))
    assert origin_allowed("https://app.example", "legal.example")
    assert origin_allowed("https://legal.example", "legal.example")
    assert not origin_allowed("https://unlisted.example", "unlisted.example")
    assert not origin_allowed("http://legal.example", "legal.example")


def test_demo_accounts_are_disabled_along_with_seeding(monkeypatch):
    from app.modules.auth.models import User

    demo = User(is_active=True, is_demo=True)
    monkeypatch.setattr(settings, "demo_mode", False)
    assert not demo.can_sign_in
    assert User(is_active=True, is_demo=False).can_sign_in
    monkeypatch.setattr(settings, "demo_mode", True)
    assert demo.can_sign_in
    assert not User(is_active=False, is_demo=True).can_sign_in
