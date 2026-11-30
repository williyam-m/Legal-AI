"""Text embeddings for vector search (OpenAI-compatible endpoint; bge-m3 on Ollama by default)."""
from __future__ import annotations

import logging
import time

from openai import AsyncOpenAI

from app.core.config import settings

log = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None
_down_until = 0.0
_BATCH = 16
_MAX_CHARS = 4000


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key, timeout=60, max_retries=1)
    return _client


def available() -> bool:
    return settings.embeddings_enabled and time.monotonic() >= _down_until


async def embed(texts: list[str]) -> list[list[float]] | None:
    """Embed texts; returns None when the embedding service is unavailable."""
    global _down_until
    if not texts:
        return []
    if not available():
        return None
    vectors: list[list[float]] = []
    try:
        for i in range(0, len(texts), _BATCH):
            batch = [t[:_MAX_CHARS] or " " for t in texts[i : i + _BATCH]]
            resp = await _get_client().embeddings.create(model=settings.embed_model, input=batch)
            for item in sorted(resp.data, key=lambda d: d.index):
                vec = list(item.embedding)
                if len(vec) != settings.embed_dim:
                    raise ValueError(f"embedding size {len(vec)} != EMBED_DIM {settings.embed_dim}")
                vectors.append(vec)
    except Exception as exc:
        _down_until = time.monotonic() + 30
        log.warning("embeddings unavailable: %s", str(exc)[:200])
        return None
    return vectors


async def embed_one(text: str) -> list[float] | None:
    result = await embed([text])
    return result[0] if result else None
