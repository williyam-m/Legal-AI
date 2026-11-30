"""States, union territories and districts of India."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA = Path(__file__).parent / "data" / "states_districts.json"


@lru_cache
def load_locations() -> list[dict[str, Any]]:
    return json.loads(_DATA.read_text(encoding="utf-8"))["states"]


@lru_cache
def _index() -> dict[str, dict[str, Any]]:
    return {s["name"].lower(): s for s in load_locations()}


def get_state(name: str | None) -> dict[str, Any] | None:
    if not name:
        return None
    return _index().get(name.strip().lower())


def canonical_state(name: str | None) -> str | None:
    state = get_state(name)
    return state["name"] if state else None


def canonical_district(state_name: str | None, district: str | None) -> str | None:
    state = get_state(state_name)
    if not state or not district:
        return None
    wanted = district.strip().lower()
    for d in state["districts"]:
        if d.lower() == wanted:
            return d
    return None


def is_valid_location(state_name: str | None, district: str | None) -> bool:
    if not state_name:
        return False
    if not district:
        return get_state(state_name) is not None
    return canonical_district(state_name, district) is not None
