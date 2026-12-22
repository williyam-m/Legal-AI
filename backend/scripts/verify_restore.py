"""Read-only check of a restored database and uploads. Outputs aggregate counts only."""
import asyncio
import hashlib
import json
import sys
from pathlib import Path

from sqlalchemy import Text, func, or_, select, text, type_coerce
from sqlalchemy.exc import SQLAlchemyError

import app.models  # register all mapped tables
from app.core import crypto, storage
from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.encrypted import EncryptedJSON, EncryptedText
from app.modules.cases.models import CaseTask, Hearing
from app.modules.chat.models import Message
from app.modules.documents.models import Document


class InvalidRestore(Exception):
    """Only use static messages and schema names. Never include paths, content or credentials."""


def check_file(path: str, size: int | None = None, digest: str | None = None) -> None:
    try:
        raw = storage.absolute(path).read_bytes()
        if not crypto.file_is_encrypted(raw):
            raise InvalidRestore("Unencrypted upload found.")
        data = crypto.decrypt_bytes(raw)
    except (OSError, ValueError, crypto.DecryptionError):
        raise InvalidRestore("Missing, unreadable or damaged upload. Check the upload volume and keys.") from None
    if size is not None and (len(data) != size or hashlib.sha256(data).hexdigest() != digest):
        raise InvalidRestore("Document size or checksum mismatch.")


async def verify(db) -> dict:
    await db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    if not Path(settings.upload_dir).is_dir():
        raise InvalidRestore("Upload directory unavailable.")
    counts, fields = {}, 0
    for table in Base.metadata.sorted_tables:
        counts[table.name] = await db.scalar(select(func.count()).select_from(table))
        columns = [c for c in table.c if isinstance(c.type, (EncryptedText, EncryptedJSON))]
        if not columns:
            continue
        # Bypass ORM fallbacks that turn decryption errors into empty values.
        query = select(*(type_coerce(c, Text) for c in columns)).execution_options(yield_per=100)
        async for row in await db.stream(query):
            for column, value in zip(columns, row):
                if value is None or (value == "" and isinstance(column.type, EncryptedText)):
                    continue
                try:
                    if not crypto.is_encrypted(value):
                        raise ValueError
                    if isinstance(column.type, EncryptedJSON):
                        crypto.decrypt_json(value)
                    else:
                        crypto.decrypt_text(value)
                except (crypto.DecryptionError, ValueError):
                    raise InvalidRestore(f"Check encryption and keys for {table.name}.{column.name}.") from None
                fields += 1

    linked = select(func.count()).select_from(CaseTask).where(CaseTask.hearing_id.is_not(None))
    invalid = linked.outerjoin(Hearing, CaseTask.hearing_id == Hearing.id).where(or_(
        Hearing.id.is_(None), Hearing.tenant_id != CaseTask.tenant_id,
        Hearing.case_id.is_distinct_from(CaseTask.case_id),
        (CaseTask.status == "open") & (Hearing.status != "scheduled"),
    ))
    if await db.scalar(invalid):
        raise InvalidRestore("Invalid hearing links found.")
    docs = select(Document.stored_path, Document.size_bytes, Document.sha256)
    async for row in await db.stream(docs.execution_options(yield_per=100)):
        check_file(*row)
    notes = 0
    audio = select(Message.audio_path).where(Message.audio_path.is_not(None))
    async for path in await db.stream_scalars(audio.execution_options(yield_per=100)):
        check_file(path)
        notes += 1
    return {"rows": counts, "encrypted_fields": fields, "hearing_links": await db.scalar(linked),
            "voice_files": notes}


async def main() -> int:
    try:
        async with SessionLocal() as db:
            report = await verify(db)
        print(json.dumps(report, sort_keys=True))
        return 0
    except InvalidRestore as exc:
        print(str(exc), file=sys.stderr)
    except (SQLAlchemyError, OSError):
        print("Cannot read the database. Check access and schema version.", file=sys.stderr)
    finally:
        await engine.dispose()
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
