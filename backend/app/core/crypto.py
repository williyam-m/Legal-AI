"""Authenticated encryption at rest (AES-256-GCM) for database fields and stored files.

* Keys are derived with HKDF-SHA256 from ``ENCRYPTION_KEY`` (separate keys for fields and files).
* Every ciphertext carries a short key id, so ``ENCRYPTION_PREVIOUS_KEYS`` can still be read after a
  key rotation; ``python -m app.core.encrypt_data`` re-encrypts everything with the current key.
* Values written before encryption was enabled (no prefix / no file header) are returned unchanged,
  so existing data keeps working until it is re-encrypted.

Field token:  ``enc1:<kid>:<base64url(nonce || ciphertext+tag)>``
File layout:  ``LAIENC1\\0`` | kid (4 bytes) | nonce (12 bytes) | ciphertext+tag
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
from functools import lru_cache
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings

log = logging.getLogger(__name__)

FIELD_PREFIX = "enc1:"
FILE_MAGIC = b"LAIENC1\0"
_NONCE = 12
_KID = 4


class DecryptionError(Exception):
    """Ciphertext could not be decrypted (unknown key or tampered data)."""


class _Key:
    __slots__ = ("aead", "kid")

    def __init__(self, secret: str, purpose: str) -> None:
        raw = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=f"legal-ai/{purpose}/v1".encode()).derive(
            secret.encode()
        )
        self.aead = AESGCM(raw)
        self.kid = hashlib.sha256(raw).digest()[:_KID]


@lru_cache(maxsize=4)
def _keys(purpose: str) -> tuple[_Key, dict[bytes, _Key]]:
    """(current key, every readable key by id) for a purpose."""
    secrets = [settings.encryption_key, *settings.encryption_previous_key_list]
    keys = [_Key(s, purpose) for s in secrets]
    return keys[0], {k.kid: k for k in reversed(keys)}


def current_kid(purpose: str = "field") -> str:
    return _keys(purpose)[0].kid.hex()


# ---------------------------------------------------------------- fields
def is_encrypted(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(FIELD_PREFIX)


def encrypt_text(value: str) -> str:
    key, _ = _keys("field")
    nonce = os.urandom(_NONCE)
    blob = base64.urlsafe_b64encode(nonce + key.aead.encrypt(nonce, value.encode(), None)).decode().rstrip("=")
    return f"{FIELD_PREFIX}{key.kid.hex()}:{blob}"


def decrypt_text(value: str) -> str:
    """Plaintext of a field token; values that are not tokens (legacy plaintext) are returned as-is."""
    if not is_encrypted(value):
        return value
    try:
        kid_hex, blob = value[len(FIELD_PREFIX):].split(":", 1)
        key = _keys("field")[1].get(bytes.fromhex(kid_hex))
        if key is None:
            raise DecryptionError("unknown encryption key")
        data = base64.urlsafe_b64decode(blob + "=" * (-len(blob) % 4))
        return key.aead.decrypt(data[:_NONCE], data[_NONCE:], None).decode()
    except (ValueError, InvalidTag) as exc:
        raise DecryptionError("ciphertext is corrupt") from exc


def needs_reencrypt(value: str | None) -> bool:
    """True for plaintext or a token made with an older key."""
    if not value:
        return False
    return not value.startswith(f"{FIELD_PREFIX}{current_kid()}:")


def encrypt_json(value: Any) -> str:
    return encrypt_text(json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str))


def decrypt_json(value: str) -> Any:
    return json.loads(decrypt_text(value))


# ---------------------------------------------------------------- blind search index
# Encrypted text can't be searched in SQL, so case memory is indexed by keyed hashes of its words:
# the database can match a query word without ever holding the word itself.
_WORD_RE = re.compile(r"[^\W_]{2,}", re.UNICODE)


@lru_cache(maxsize=1)
def _search_key() -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"legal-ai/search/v1").derive(
        settings.encryption_key.encode()
    )


def _term(word: str) -> str:
    return "h" + hmac.new(_search_key(), word.encode(), hashlib.sha256).hexdigest()[:16]


def search_words(text: str, limit: int | None = None) -> list[str]:
    words = list(dict.fromkeys(w.lower() for w in _WORD_RE.findall(text or "")))
    return words[:limit] if limit else words


def blind_terms(text: str) -> str:
    """Space-separated keyed hashes of the distinct words in `text` (for a 'simple' tsvector)."""
    return " ".join(_term(w) for w in search_words(text))


def blind_query(text: str, limit: int = 12) -> str | None:
    """OR-query over the keyed hashes of the words in `text` (for to_tsquery('simple', ...))."""
    words = search_words(text, limit)
    return " | ".join(_term(w) for w in words) if words else None


# ---------------------------------------------------------------- files
def file_is_encrypted(head: bytes) -> bool:
    return head.startswith(FILE_MAGIC)


def file_needs_reencrypt(head: bytes) -> bool:
    return not head.startswith(FILE_MAGIC + _keys("file")[0].kid)


def encrypt_bytes(data: bytes) -> bytes:
    key, _ = _keys("file")
    nonce = os.urandom(_NONCE)
    return FILE_MAGIC + key.kid + nonce + key.aead.encrypt(nonce, data, None)


def decrypt_bytes(data: bytes) -> bytes:
    """Plaintext of a stored file; files written before encryption are returned unchanged."""
    if not file_is_encrypted(data):
        return data
    start = len(FILE_MAGIC)
    kid, nonce = data[start:start + _KID], data[start + _KID:start + _KID + _NONCE]
    key = _keys("file")[1].get(kid)
    if key is None:
        raise DecryptionError("unknown encryption key")
    try:
        return key.aead.decrypt(nonce, data[start + _KID + _NONCE:], None)
    except InvalidTag as exc:
        raise DecryptionError("file is corrupt") from exc
