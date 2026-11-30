"""Chat model access through LangChain (any OpenAI-compatible endpoint; local Ollama by default).

Every call degrades gracefully: if the model is unreachable the caller gets `None` and uses a
deterministic fallback, and further calls are skipped for a short cool-down period.
"""
from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator, Sequence
from functools import lru_cache
from typing import Any

from langchain_openai import ChatOpenAI

from app.core.config import settings

log = logging.getLogger(__name__)

Message = tuple[str, str]  # (role, content) where role in system|human|ai

_down_until = 0.0
_COOLDOWN_SECONDS = 20.0
_THINK_RE = re.compile(r"<think>.*?</think>", re.S)


def available() -> bool:
    return settings.llm_enabled and time.monotonic() >= _down_until


def _mark_down(exc: Exception) -> None:
    global _down_until
    _down_until = time.monotonic() + _COOLDOWN_SECONDS
    log.warning("language model unavailable (%s): %s", type(exc).__name__, str(exc)[:200])


def mark_up() -> None:
    global _down_until
    _down_until = 0.0


@lru_cache(maxsize=16)
def chat_model(temperature: float = 0.3, max_tokens: int | None = None) -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.llm_model,
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        temperature=temperature,
        max_tokens=max_tokens or settings.llm_max_tokens,
        timeout=settings.llm_timeout_seconds,
        max_retries=1,
    )


def clean(text: str | None) -> str:
    return _THINK_RE.sub("", text or "").strip()


async def complete(
    messages: Sequence[Message],
    *,
    temperature: float = 0.3,
    max_tokens: int | None = None,
    json_mode: bool = False,
) -> str | None:
    if not available():
        return None
    kwargs: dict[str, Any] = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    try:
        result = await chat_model(temperature, max_tokens).ainvoke(list(messages), **kwargs)
    except Exception as exc:
        _mark_down(exc)
        return None
    return clean(result.content if isinstance(result.content, str) else str(result.content))


def parse_json(text: str | None) -> dict[str, Any] | None:
    if not text:
        return None
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            value = json.loads(match.group(0))
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None


async def complete_json(
    messages: Sequence[Message], *, temperature: float = 0.1, max_tokens: int | None = None
) -> dict[str, Any] | None:
    return parse_json(
        await complete(messages, temperature=temperature, max_tokens=max_tokens, json_mode=True)
    )


async def stream(
    messages: Sequence[Message], *, temperature: float = 0.3, max_tokens: int | None = None
) -> AsyncIterator[str]:
    """Yield text deltas. Yields nothing if the model is unavailable."""
    if not available():
        return
    in_think = False
    try:
        async for chunk in chat_model(temperature, max_tokens).astream(list(messages)):
            piece = chunk.content if isinstance(chunk.content, str) else ""
            if not piece:
                continue
            # hide reasoning blocks from models that emit them
            if "<think>" in piece:
                in_think = True
                piece = piece.split("<think>", 1)[0]
            if in_think:
                if "</think>" in piece:
                    in_think = False
                    piece = piece.split("</think>", 1)[1]
                else:
                    continue
            if piece:
                yield piece
    except Exception as exc:
        _mark_down(exc)
