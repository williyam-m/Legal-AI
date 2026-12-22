"""Encryption at rest: field tokens, files, key rotation, tamper detection and the blind search index.

    python -m pytest tests/test_crypto.py      (inside the backend container: `entrypoint.sh test tests/test_crypto.py`)
"""
from __future__ import annotations

import hashlib

import pytest

from app.core import crypto
from app.core.config import settings
from app.core.encrypted import EncryptedJSON, EncryptedText


def _reset_keys() -> None:
    crypto._keys.cache_clear()
    crypto._search_key.cache_clear()


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", "unit-test-key-current")
    monkeypatch.setattr(settings, "encryption_previous_keys", "")
    _reset_keys()
    yield
    _reset_keys()


def test_text_round_trip_and_random_nonce():
    a, b = crypto.encrypt_text("Hearing on 4 Dec · வணக்கம்"), crypto.encrypt_text("Hearing on 4 Dec · வணக்கம்")
    assert a != b and a.startswith(crypto.FIELD_PREFIX)
    assert "Hearing" not in a
    assert crypto.decrypt_text(a) == "Hearing on 4 Dec · வணக்கம்"


def test_plaintext_passes_through():
    assert crypto.decrypt_text("written before encryption") == "written before encryption"
    assert crypto.decrypt_bytes(b"%PDF-1.7 plain") == b"%PDF-1.7 plain"


def test_tampering_is_detected():
    token = crypto.encrypt_text("secret")
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_text(token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB"))
    blob = bytearray(crypto.encrypt_bytes(b"file body"))
    blob[-1] ^= 1
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_bytes(bytes(blob))


def test_files_round_trip():
    data = bytes(range(256)) * 10
    enc = crypto.encrypt_bytes(data)
    assert crypto.file_is_encrypted(enc) and data not in enc
    assert crypto.decrypt_bytes(enc) == data
    assert not crypto.file_needs_reencrypt(enc)


def test_key_rotation(monkeypatch):
    old = crypto.encrypt_text("before rotation")
    old_file = crypto.encrypt_bytes(b"old file")
    monkeypatch.setattr(settings, "encryption_key", "unit-test-key-next")
    monkeypatch.setattr(settings, "encryption_previous_keys", "unit-test-key-current")
    _reset_keys()
    assert crypto.decrypt_text(old) == "before rotation"
    assert crypto.decrypt_bytes(old_file) == b"old file"
    assert crypto.needs_reencrypt(old) and crypto.file_needs_reencrypt(old_file)
    assert not crypto.needs_reencrypt(crypto.encrypt_text("after"))
    monkeypatch.setattr(settings, "encryption_previous_keys", "")
    _reset_keys()
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt_text(old)


def test_column_types():
    text, js = EncryptedText(), EncryptedJSON()
    stored = text.process_bind_param("client note", None)
    assert stored != "client note" and text.process_result_value(stored, None) == "client note"
    assert text.process_bind_param("", None) == "" and text.process_bind_param(None, None) is None
    doc = [{"role": "client", "text": "When is my hearing?"}]
    stored = js.process_bind_param(doc, None)
    assert "hearing" not in stored and js.process_result_value(stored, None) == doc
    assert js.process_result_value('{"legacy": true}', None) == {"legacy": True}


def test_blind_index_matches_words_without_revealing_them():
    terms = crypto.blind_terms("Next hearing at Saidapet court")
    assert "saidapet" not in terms.lower()
    query = crypto.blind_query("SAIDAPET")
    assert query and query in terms.split()
    assert crypto.blind_query("") is None


def test_file_migration_preserves_bytes_and_is_idempotent(monkeypatch, tmp_path):
    from app.core import storage

    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    original = b"Document" * 1024
    path = tmp_path / "test.pdf"
    path.write_bytes(original)
    assert storage.reencrypt(path.name)
    assert storage.read_bytes(path.name) == original
    assert not storage.reencrypt(path.name)
    monkeypatch.setattr(settings, "encryption_key", "unit-test-key-next")
    _reset_keys()
    before = path.read_bytes()
    with pytest.raises(crypto.DecryptionError):
        storage.reencrypt(path.name)
    assert path.read_bytes() == before
    monkeypatch.setattr(settings, "encryption_previous_keys", "unit-test-key-current")
    _reset_keys()
    assert storage.reencrypt(path.name)
    assert storage.read_bytes(path.name) == original
    assert not storage.reencrypt(path.name)


def test_restore_verifies_contents_without_mutating_or_disclosing_paths(monkeypatch, tmp_path):
    from app.core import storage
    from scripts.verify_restore import InvalidRestore, check_file

    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    content = b"synthetic document"
    path = storage.save_bytes(content, folder="documents", ext=".txt")
    before = storage.absolute(path).read_bytes()
    check_file(path, len(content), hashlib.sha256(content).hexdigest())
    with pytest.raises(InvalidRestore, match="checksum"):
        check_file(path, len(content), hashlib.sha256(b"different").hexdigest())
    assert before == storage.absolute(path).read_bytes()
    with pytest.raises(InvalidRestore) as missing:
        check_file("private-matter-name.txt")
    assert "private-matter-name" not in str(missing.value)
