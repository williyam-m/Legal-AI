"""Private labels, excerpt notes and single-matter folder exports."""
import io
import re
import uuid
import zipfile
from typing import Literal

import anyio
from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import defer

from app.core import storage
from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import bad_request, not_found
from app.core.ratelimit import rate_limit
from app.core.timeutil import now_utc
from app.modules.documents.analysis import DOC_TYPES
from app.modules.documents.models import Document

router = APIRouter(prefix="/documents", tags=["file organization"])


class Batch(BaseModel):
    documents: list[uuid.UUID] = Field(min_length=1, max_length=50)
    case_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.documents)) != len(self.documents):
            raise ValueError("Choose each document once.")
        return self


class Label(Batch):
    model_config = {"str_strip_whitespace": True}
    action: Literal["add", "remove", "classify"]
    label: str = Field(default="", max_length=60)


class Annotation(BaseModel):
    quote: str = Field(min_length=2, max_length=1200)
    note: str = Field(min_length=1, max_length=1500)


async def selected(db, principal, body, lock=False):
    stmt = select(Document).options(defer(Document.text_content)).where(
        Document.id.in_(body.documents), Document.tenant_id == principal.tenant_id,
        Document.case_id == body.case_id).order_by(Document.id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    found = {doc.id: doc for doc in await db.scalars(stmt)}
    if len(found) != len(body.documents):
        raise not_found("Document in this case")
    return [found[i] for i in body.documents]


@router.post("/labels")
async def label(body: Label, principal: LawyerUser, db: DB):
    if body.action != "classify" and not body.label:
        raise bad_request("Enter a label.")
    docs = await selected(db, principal, body, lock=True)
    for doc in docs:
        work = doc.workspace or {}
        labels = work.get("labels", [])
        name = body.label
        if body.action == "classify":
            if doc.status != "ready":
                raise bad_request("Wait until all the files have been read.")
            name = DOC_TYPES.get(doc.doc_type, "Other document")
        if body.action == "remove":
            labels = [item for item in labels if item.casefold() != name.casefold()]
        elif not any(item.casefold() == name.casefold() for item in labels):
            labels = [*labels, name]
        if len(labels) > 20:
            raise bad_request("Each document can have up to 20 labels.")
        doc.workspace = {**work, "labels": labels}
    await commit(db)
    return {"count": len(docs)}


def safe_name(name):
    # Prefix every member with its ordinal to keep identical filenames distinct.
    return re.sub(r'[^\w .()-]', "_", name).strip(". ")[:120] or "document"


def archive(docs):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as bundle:
        for i, doc in enumerate(docs, 1):
            labels = (doc.workspace or {}).get("labels")
            folder = labels[0] if labels else DOC_TYPES.get(doc.doc_type, "Unsorted")
            filename = f"{safe_name(folder)}/{i:03} {safe_name(doc.original_name)}"
            bundle.writestr(filename, storage.read_bytes(doc.stored_path))
    return output.getvalue()


@router.post("/archive", dependencies=[rate_limit("archive", 10, 300)])
async def download(body: Batch, principal: LawyerUser, db: DB):
    if not body.case_id:
        raise bad_request("Choose documents from a single case.")
    docs = await selected(db, principal, body)
    if sum(d.size_bytes for d in docs) > 40 * 1024**2:
        raise bad_request("Select up to 40 MB per archive.")
    try:
        data = await anyio.to_thread.run_sync(archive, docs)
    except FileNotFoundError:
        raise not_found("Original file") from None
    return Response(data, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="case-files.zip"', "Cache-Control": "private, no-store",
    })


@router.post("/{document_id}/notes", status_code=201)
async def annotate(document_id: uuid.UUID, body: Annotation, principal: LawyerUser, db: DB):
    doc = await db.scalar(select(Document).where(
        Document.tenant_id == principal.tenant_id, Document.id == document_id).with_for_update())
    if not doc:
        raise not_found("Document")
    if not body.note.strip() or len(body.quote.strip()) < 2 or body.quote not in (doc.text_content or ""):
        raise bad_request("Select a passage from the current extracted text and add a note.")
    work = doc.workspace or {}
    notes = work.get("notes", [])
    if len(notes) >= 100:
        raise bad_request("This file already has 100 notes.")
    item = {"id": str(uuid.uuid4()), "quote": body.quote, "note": body.note.strip(),
            "author": principal.user.full_name, "at": now_utc().isoformat()}
    doc.workspace = {**work, "notes": [*notes, item]}
    await commit(db)
    return item


@router.delete("/{document_id}/notes/{note_id}")
async def remove_note(document_id: uuid.UUID, note_id: uuid.UUID, principal: LawyerUser, db: DB):
    doc = await db.scalar(select(Document).where(
        Document.tenant_id == principal.tenant_id, Document.id == document_id).with_for_update())
    if not doc:
        raise not_found("Document")
    work = doc.workspace or {}
    doc.workspace = {**work, "notes": [n for n in work.get("notes", []) if n["id"] != str(note_id)]}
    await commit(db)
    return {"removed": True}
