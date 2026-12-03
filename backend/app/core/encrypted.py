"""SQLAlchemy column types that encrypt on write and decrypt on read.

Use them like ``Text``/``JSONB``; application code sees plaintext. Empty strings and NULLs are stored
as-is so ``column != ""`` / ``IS NULL`` filters keep working. Encrypted columns cannot be searched or
sorted in SQL; full-text search over case memory uses a separately computed ``tsv`` column.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core import crypto

log = logging.getLogger(__name__)


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None or value == "":
            return value
        return crypto.encrypt_text(str(value))

    def process_result_value(self, value: str | None, dialect: Any) -> str | None:
        if not value:
            return value
        try:
            return crypto.decrypt_text(value)
        except crypto.DecryptionError:
            log.error("could not decrypt a stored value (wrong ENCRYPTION_KEY?)")
            return ""


class EncryptedJSON(TypeDecorator):
    """JSON document stored as an encrypted text token (replaces JSONB for sensitive data)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return crypto.encrypt_json(value)

    def process_result_value(self, value: str | None, dialect: Any) -> Any:
        if value is None:
            return None
        try:
            return crypto.decrypt_json(value) if crypto.is_encrypted(value) else json.loads(value)
        except (crypto.DecryptionError, ValueError):
            log.error("could not decrypt a stored JSON value (wrong ENCRYPTION_KEY?)")
            return None
