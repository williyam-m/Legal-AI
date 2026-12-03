"""Encrypt existing data at rest, or re-encrypt it after a key rotation.

    python -m app.core.encrypt_data          # run automatically on every API start (idempotent)

* Every column typed EncryptedText / EncryptedJSON is rewritten if it holds plaintext or a token
  made with an older key (old keys come from ENCRYPTION_PREVIOUS_KEYS).
* Case-memory rows get their blind keyword index (re)built.
* Uploaded files (documents, voice notes) are encrypted in place.
"""
from __future__ import annotations

import asyncio
import json
import logging

from sqlalchemy import Table, text

import app.models  # noqa: F401  (registers every table)
from app.core import crypto, storage
from app.core.database import Base, SessionLocal, engine
from app.core.encrypted import EncryptedJSON, EncryptedText
from app.core.logging import setup_logging

log = logging.getLogger("encrypt_data")
BATCH = 500


def _encrypted_columns(table: Table) -> list[tuple[str, bool]]:
    return [(c.name, isinstance(c.type, EncryptedJSON)) for c in table.columns
            if isinstance(c.type, (EncryptedText, EncryptedJSON))]


def _reencrypt(raw: str, is_json: bool) -> str:
    if is_json:
        value = crypto.decrypt_json(raw) if crypto.is_encrypted(raw) else json.loads(raw)
        return crypto.encrypt_json(value)
    return crypto.encrypt_text(crypto.decrypt_text(raw))


async def encrypt_fields() -> int:
    prefix = f"{crypto.FIELD_PREFIX}{crypto.current_kid()}:%"
    changed = 0
    for table in Base.metadata.sorted_tables:
        columns = _encrypted_columns(table)
        if not columns:
            continue
        pk = [c.name for c in table.primary_key.columns]
        for name, is_json in columns:
            while True:
                async with SessionLocal() as db:
                    rows = (await db.execute(text(
                        f'SELECT {", ".join(pk)}, "{name}" FROM {table.name} '
                        f'WHERE "{name}" IS NOT NULL AND "{name}" <> \'\' AND "{name}" NOT LIKE :prefix LIMIT {BATCH}'
                    ), {"prefix": prefix})).all()
                    if not rows:
                        break
                    for row in rows:
                        try:
                            new = _reencrypt(row[-1], is_json)
                        except (crypto.DecryptionError, ValueError):
                            log.error("cannot re-encrypt %s.%s (unknown key or corrupt); skipping run", table.name, name)
                            return changed
                        where = " AND ".join(f"{k} = :pk{i}" for i, k in enumerate(pk))
                        await db.execute(text(f'UPDATE {table.name} SET "{name}" = :v WHERE {where}'),
                                         {"v": new, **{f"pk{i}": row[i] for i in range(len(pk))}})
                    await db.commit()
                    changed += len(rows)
    return changed


async def build_memory_index() -> int:
    done = 0
    while True:
        async with SessionLocal() as db:
            rows = (await db.execute(text(f"SELECT id, title, content FROM memory_items WHERE tsv IS NULL LIMIT {BATCH}"))).all()
            if not rows:
                return done
            for rid, title, content in rows:
                plain = f"{crypto.decrypt_text(title or '')} {crypto.decrypt_text(content or '')}"
                await db.execute(text("UPDATE memory_items SET tsv = to_tsvector('simple', :t) WHERE id = :id"),
                                 {"t": crypto.blind_terms(plain), "id": rid})
            await db.commit()
            done += len(rows)


async def encrypt_files() -> int:
    changed = 0
    async with SessionLocal() as db:
        paths = (await db.execute(text(
            "SELECT stored_path FROM documents UNION ALL SELECT audio_path FROM messages WHERE audio_path IS NOT NULL"
        ))).scalars().all()
    for path in paths:
        try:
            changed += await asyncio.to_thread(storage.reencrypt, path)
        except (ValueError, OSError, crypto.DecryptionError) as exc:
            log.warning("could not encrypt a stored file: %s", exc)
    return changed


async def main() -> None:
    setup_logging()
    fields = await encrypt_fields()
    index = await build_memory_index()
    files = await encrypt_files()
    await engine.dispose()
    log.info("encryption at rest: %d field(s), %d memory index row(s), %d file(s) updated", fields, index, files)


if __name__ == "__main__":
    asyncio.run(main())
