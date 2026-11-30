"""Logging setup. Never log tokens, passwords or document contents."""
from __future__ import annotations

import logging

from app.core.config import settings

_configured = False


def setup_logging() -> None:
    global _configured
    if _configured:
        return
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    for noisy in ("httpx", "httpcore", "openai", "faster_whisper", "arq.worker", "multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _configured = True
