from __future__ import annotations

import uuid
from typing import Literal
from urllib.parse import quote

import anyio
from fastapi import APIRouter, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core import storage
from app.core.database import commit
from app.core.deps import DB, CurrentUser, LawyerUser
from app.core.errors import not_found
from app.core.jobs import enqueue_after_commit
from app.core.ratelimit import rate_limit
from app.modules.documents import organize, service
from app.modules.documents.models import Document

router = APIRouter(tags=["documents"])
router.include_router(organize.router)


class DocumentUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    visibility: Literal["client", "internal"] | None = None
    doc_type: str | None = Field(default=None, max_length=48)
    case_id: uuid.UUID | None = None


@router.get("/documents")
async def list_documents(
    principal: CurrentUser, db: DB, case_id: uuid.UUID | None = None, client_id: uuid.UUID | None = None
) -> list[dict]:
    return await service.list_documents(db, principal, case_id=case_id, client_id=client_id)


@router.post("/documents", status_code=201, dependencies=[rate_limit("upload", 40, 600)])
async def upload(
    principal: CurrentUser,
    db: DB,
    file: UploadFile = File(...),
    case_id: uuid.UUID | None = Form(default=None),
    client_id: uuid.UUID | None = Form(default=None),
    conversation_id: uuid.UUID | None = Form(default=None),
    lawyer_id: uuid.UUID | None = Form(default=None),
    task_id: uuid.UUID | None = Form(default=None),
    visibility: Literal["client", "internal"] = Form(default="client"),
    title: str | None = Form(default=None, max_length=255),
) -> dict:
    data = await file.read(service.MAX_BYTES + 1)
    doc = await service.upload(
        db, principal, data=data, filename=file.filename or "document", case_id=case_id, client_id=client_id,
        conversation_id=conversation_id, lawyer_id=lawyer_id, task_id=task_id, visibility=visibility, title=title,
    )
    await commit(db)
    return service.serialize(doc, uploader_name=principal.user.full_name, for_lawyer=principal.is_lawyer)


@router.get("/documents/{document_id}")
async def get_document(document_id: uuid.UUID, principal: CurrentUser, db: DB, full_text: bool = False) -> dict:
    doc = await service.get_document_for(db, principal, document_id)
    data = service.serialize(doc, for_lawyer=principal.is_lawyer)
    if principal.is_lawyer:
        text = doc.text_content or ""
        data["text_preview"] = text if full_text else text[:6000]
        data["notes"] = (doc.workspace or {}).get("notes", [])
    return data


@router.patch("/documents/{document_id}")
async def update_document(document_id: uuid.UUID, body: DocumentUpdate, principal: CurrentUser, db: DB) -> dict:
    doc = await service.get_document_for(db, principal, document_id)
    await service.update(db, principal, doc, body.model_dump(exclude_unset=True))
    await commit(db)
    return service.serialize(doc, for_lawyer=principal.is_lawyer)


@router.post("/documents/{document_id}/reprocess")
async def reprocess(document_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    doc = await service.get_document_for(db, principal, document_id)
    doc.status = "processing"
    enqueue_after_commit(db, "process_document", str(doc.id))
    await commit(db)
    return service.serialize(doc)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: uuid.UUID, principal: CurrentUser, db: DB) -> Response:
    doc = await service.get_document_for(db, principal, document_id)
    await service.delete(db, principal, doc)
    await commit(db)
    return Response(status_code=204)


@router.get("/media/documents/{document_id}")
async def document_file(
    document_id: uuid.UUID, db: DB, t: str = Query(max_length=2000), download: bool = False
) -> Response:
    if not storage.verify("document", document_id, t):
        raise not_found("Document")
    doc = await db.get(Document, document_id)
    if doc is None:
        raise not_found("Document")
    try:
        data = await anyio.to_thread.run_sync(storage.read_bytes, doc.stored_path)
    except FileNotFoundError:
        raise not_found("Document") from None
    disposition = "attachment" if download else "inline"
    return Response(
        data,
        media_type=doc.mime_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(doc.original_name)}",
            "Cache-Control": "private, max-age=600",
            "Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox",
        },
    )
