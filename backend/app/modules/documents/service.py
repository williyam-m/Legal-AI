"""Documents: secure upload, text extraction (OCR), legal information extraction and sharing."""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import date
from typing import Any

import anyio
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.core.config import settings
from app.core.errors import bad_request, forbidden, not_found
from app.core.jobs import enqueue_after_commit
from app.core.realtime import publish_after_commit
from app.core.text import clip, display_name, mask_aadhaar
from app.core.timeutil import fmt_date, now_ist, now_utc
from app.modules.auth.models import User
from app.modules.cases.models import Case, CaseTask
from app.modules.chat.models import Conversation
from app.modules.documents import analysis, extraction
from app.modules.documents.models import Document
from app.modules.engagements.models import Engagement
from app.modules.memory import service as memory
from app.modules.notifications.service import notify

log = logging.getLogger(__name__)

MAX_BYTES = settings.max_upload_mb * 1024 * 1024
FAILED_MESSAGE = "We couldn't read this file. You can still open it, or upload a clearer copy."


def doc_url(doc: Document, download: bool = False) -> str:
    url = f"/api/media/documents/{doc.id}?t={storage.sign('document', doc.id)}"
    return url + ("&download=1" if download else "")


def serialize(
    doc: Document, *, uploader_name: str | None = None, case_title: str | None = None, for_lawyer: bool = True
) -> dict[str, Any]:
    extracted = doc.extracted or {}
    fields = dict(extracted.get("fields") or {})
    if not for_lawyer:
        fields.pop("action_items", None)
    return {
        "id": doc.id,
        "case_id": doc.case_id,
        "case_title": case_title,
        "client_id": doc.client_id,
        "uploaded_by": doc.uploaded_by,
        "uploader_role": doc.uploader_role,
        "uploader_name": uploader_name,
        "name": doc.title or doc.original_name,
        "original_name": doc.original_name,
        "mime_type": doc.mime_type,
        "size_bytes": doc.size_bytes,
        "visibility": doc.visibility,
        "status": doc.status,
        "doc_type": doc.doc_type,
        "doc_type_label": analysis.DOC_TYPES.get(doc.doc_type or "", None),
        "summary": doc.summary,
        **({"labels": (doc.workspace or {}).get("labels", []),
            "note_count": len((doc.workspace or {}).get("notes", []))} if for_lawyer else {}),
        "page_count": doc.page_count,
        "ocr_used": doc.ocr_used,
        "fields": fields,
        "error": doc.error,
        "created_at": doc.created_at,
        "processed_at": doc.processed_at,
        "url": doc_url(doc),
        "download_url": doc_url(doc, download=True),
    }


# ---------------------------------------------------------------- access
async def get_document_for(db: AsyncSession, principal: Any, document_id: uuid.UUID) -> Document:
    doc = await db.get(Document, document_id)
    if doc is None:
        raise not_found("Document")
    if principal.is_lawyer:
        if doc.tenant_id != principal.tenant_id:
            raise not_found("Document")
        return doc
    if doc.visibility != "client":
        raise not_found("Document")
    if doc.client_id == principal.id:
        return doc
    if doc.case_id:
        owner = await db.scalar(select(Case.client_id).where(Case.id == doc.case_id))
        if owner == principal.id:
            return doc
    raise not_found("Document")


async def list_documents(
    db: AsyncSession,
    principal: Any,
    *,
    case_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    stmt = (
        select(Document, User.full_name, User.role, Case.title)
        .outerjoin(User, User.id == Document.uploaded_by)
        .outerjoin(Case, Case.id == Document.case_id)
    )
    if principal.is_lawyer:
        stmt = stmt.where(Document.tenant_id == principal.tenant_id)
        if client_id:
            stmt = stmt.where(Document.client_id == client_id)
    else:
        stmt = stmt.where(
            Document.visibility == "client",
            or_(Document.client_id == principal.id, Case.client_id == principal.id),
        )
    if case_id:
        stmt = stmt.where(Document.case_id == case_id)
    rows = (await db.execute(stmt.order_by(Document.created_at.desc()).limit(limit))).all()
    return [
        serialize(
            d, uploader_name=display_name(name, role) if name else None, case_title=title,
            for_lawyer=principal.is_lawyer,
        )
        for d, name, role, title in rows
    ]


# ---------------------------------------------------------------- upload
async def _resolve_target(
    db: AsyncSession,
    principal: Any,
    *,
    case_id: uuid.UUID | None,
    client_id: uuid.UUID | None,
    conversation_id: uuid.UUID | None,
    lawyer_id: uuid.UUID | None,
) -> tuple[uuid.UUID, Case | None, uuid.UUID | None, uuid.UUID | None, Conversation | None]:
    """Returns (tenant_id, case, client_id, lawyer_id, conversation)."""
    from app.modules.cases.service import get_case_for

    conv = None
    if conversation_id:
        from app.modules.chat.service import get_conversation_for

        conv = await get_conversation_for(db, principal, conversation_id)
        if case_id is None and conv.case_id:
            case_id = conv.case_id
    if case_id:
        case = await get_case_for(db, principal, case_id)
        if conv and (conv.tenant_id != case.tenant_id or conv.client_id != case.client_id
                     or (conv.case_id and conv.case_id != case.id)):
            raise bad_request("Choose a conversation for this case.")
        return case.tenant_id, case, case.client_id, case.lead_lawyer_id, conv
    if conv is not None:
        return conv.tenant_id, None, conv.client_id, conv.lawyer_id, conv
    if principal.is_lawyer:
        if client_id is None:
            raise bad_request("Choose a client or case for this document.")
        from app.modules.engagements.service import require_client_of_tenant

        await require_client_of_tenant(db, principal.tenant_id, client_id)
        return principal.tenant_id, None, client_id, principal.id, None
    if lawyer_id is None:
        raise bad_request("Choose the lawyer or case to share this document with.")
    engagement = await db.scalar(
        select(Engagement).where(
            Engagement.client_id == principal.id, Engagement.lawyer_id == lawyer_id,
            Engagement.status.in_(("requested", "active")),
        ).limit(1)
    )
    if engagement is None:
        raise forbidden("You can share documents with lawyers you're working with.")
    return engagement.tenant_id, None, principal.id, lawyer_id, None


async def upload(
    db: AsyncSession,
    principal: Any,
    *,
    data: bytes,
    filename: str,
    case_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
    lawyer_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    visibility: str = "client",
    title: str | None = None,
) -> Document:
    if not data:
        raise bad_request("The file is empty.")
    if len(data) > MAX_BYTES:
        raise bad_request(f"Files can be up to {settings.max_upload_mb} MB.")
    try:
        kind, mime, ext = extraction.detect(data, filename)
    except extraction.Unreadable as exc:
        raise bad_request(str(exc)) from None

    task = None
    if task_id:
        task = await db.get(CaseTask, task_id, with_for_update=True)
        if task is None or (not principal.is_lawyer and (task.client_id != principal.id or task.assignee != "client")):
            raise not_found("Request")
        if principal.is_lawyer and task.tenant_id != principal.tenant_id:
            raise not_found("Request")
        if task.expected_type and task.document_id:
            raise bad_request("This upload is already awaiting review.")
        if task.status != "open" or task.kind != "document":
            raise bad_request("Choose an open document request.")
        if (case_id and case_id != task.case_id) or (client_id and client_id != task.client_id):
            raise bad_request("Choose the matching case and client for this request.")
        case_id = case_id or task.case_id
        client_id = client_id or task.client_id
        if case_id is None and conversation_id is None and not principal.is_lawyer:
            lawyer_id = lawyer_id or await db.scalar(
                select(Engagement.lawyer_id).where(
                    Engagement.tenant_id == task.tenant_id, Engagement.client_id == principal.id,
                    Engagement.status == "active",
                ).order_by(Engagement.created_at.desc()).limit(1)
            )

    tenant_id, case, client_id, owner_lawyer_id, conv = await _resolve_target(
        db, principal, case_id=case_id, client_id=client_id, conversation_id=conversation_id, lawyer_id=lawyer_id
    )
    if task and (task.tenant_id != tenant_id or task.client_id != client_id
                 or task.case_id != (case.id if case else None)):
        raise bad_request("Choose the matching case and client for this request.")
    if conv and visibility == "internal":
        raise bad_request("Internal documents cannot be posted to a conversation.")
    if not principal.is_lawyer:
        visibility = "client"  # anything a client shares is visible to them
    original = clip((filename or f"document{ext}").replace("/", "_").replace("\\", "_"), 255)
    path = storage.save_bytes(data, folder="documents", ext=ext)
    doc = Document(
        tenant_id=tenant_id, case_id=case.id if case else None, client_id=client_id,
        uploaded_by=principal.id, uploader_role="lawyer" if principal.is_lawyer else "client",
        original_name=original, stored_path=path, mime_type=mime, size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(), visibility=visibility, status="processing",
        title=clip(title.strip(), 255) if title and title.strip() else None, extracted={},
    )
    db.add(doc)
    await db.flush()
    name = doc.title or doc.original_name

    if task is not None:
        task.document_id = doc.id
        await db.flush()
        if task.expected_type:
            from app.modules.assistant import planner

            await planner.cancel_for_ref(db, "task", task.id)
            reviewer = case.lead_lawyer_id if case else task.created_by
            if reviewer:
                await notify(db, reviewer, kind="task.updated", title=f"Review upload: {task.title}",
                             link="/lawyer/tasks?view=review", tenant_id=task.tenant_id)
            publish_after_commit(db, {reviewer, task.created_by, task.client_id}, "task.updated", {"id": str(task.id)})
        elif task.status == "open" and task.assignee == "client" and not principal.is_lawyer:
            from app.modules.cases.schemas import TaskUpdate
            from app.modules.cases.service import update_task

            await update_task(db, principal, task.id, TaskUpdate(status="done"))

    if conv is not None:
        from app.modules.chat.service import post_message

        await post_message(
            db, conv, sender=principal.user, sender_type="lawyer" if principal.is_lawyer else "client",
            kind="document", body=f"Shared a document: {name}", document_id=doc.id,
            meta={"document_name": name},
        )
    if case is not None:
        from app.modules.cases.service import add_event

        await add_event(
            db, case, "document_added", f"Document added: {name}",
            visibility="client" if visibility == "client" else "internal",
            actor_type="lawyer" if principal.is_lawyer else "client", actor_id=principal.id,
            ref_type="document", ref_id=doc.id,
        )
    if principal.is_lawyer:
        if visibility == "client" and client_id and conv is None:
            await notify(
                db, client_id, kind="document.shared", title=f"New document from your lawyer: {name}",
                link=f"/client/cases/{case.id}" if case else "/client/documents", tenant_id=tenant_id,
            )
    elif owner_lawyer_id:
        await notify(
            db, owner_lawyer_id, kind="document.uploaded",
            title=f"{principal.user.full_name} shared a document: {name}",
            link=f"/lawyer/cases/{case.id}" if case else f"/lawyer/clients/{principal.id}", tenant_id=tenant_id,
        )
    enqueue_after_commit(db, "process_document", str(doc.id))
    return doc


# ---------------------------------------------------------------- processing
async def process(db: AsyncSession, document_id: uuid.UUID) -> Document | None:
    doc = await db.get(Document, document_id)
    if doc is None:
        return None
    doc.status, doc.error = "processing", None
    kind = extraction.kind_from_mime(doc.mime_type)
    try:
        data = storage.read_bytes(doc.stored_path)
        result = await anyio.to_thread.run_sync(extraction.extract, data, kind)
    except extraction.Unreadable as exc:
        doc.status, doc.error, doc.processed_at = "failed", str(exc), now_utc()
        await _after_processing(db, doc)
        return doc
    except Exception:
        log.exception("document extraction failed")
        doc.status, doc.error, doc.processed_at = "failed", FAILED_MESSAGE, now_utc()
        await _after_processing(db, doc)
        return doc

    text = mask_aadhaar(result.text).strip()
    info = await analysis.analyze(text, doc.original_name, kind)
    doc.text_content = text or None
    doc.page_count = result.pages
    doc.ocr_used = result.ocr_used
    doc.doc_type = info["doc_type"]
    if not doc.title and info.get("title"):
        doc.title = clip(info["title"], 255)
    doc.summary = info["summary"]
    doc.extracted = {"fields": info["fields"], "by": info["by"]}
    doc.status, doc.processed_at = "ready", now_utc()
    await db.flush()
    await memory.index_source(db, "document", doc.id)
    await _after_processing(db, doc)
    await _suggest_next_date(db, doc, info["fields"])
    return doc


async def _after_processing(db: AsyncSession, doc: Document) -> None:
    targets: set[Any] = {doc.uploaded_by}
    if doc.case_id:
        case = await db.get(Case, doc.case_id)
        if case is not None:
            targets.add(case.lead_lawyer_id)
            if doc.visibility == "client":
                targets.add(case.client_id)
            memory.schedule_brief(db, case.id)
    elif doc.visibility == "client" and doc.client_id:
        targets.add(doc.client_id)
    publish_after_commit(db, targets, "document.updated", {"id": str(doc.id), "status": doc.status, "case_id": doc.case_id})


async def _suggest_next_date(db: AsyncSession, doc: Document, fields: dict[str, Any]) -> None:
    if not doc.case_id:
        return
    today = now_ist().date()
    upcoming = sorted(d for d in (date.fromisoformat(x) for x in fields.get("next_dates") or []) if d >= today)
    if not upcoming:
        return
    case = await db.get(Case, doc.case_id)
    if case is None:
        return
    await notify(
        db, case.lead_lawyer_id, kind="document.next_date",
        title=f"Next date found: {fmt_date(upcoming[0])}",
        body=f"In \"{doc.title or doc.original_name}\" for {case.title}. Add it as a hearing?",
        link=f"/lawyer/cases/{case.id}?hearing={upcoming[0].isoformat()}&document={doc.id}", tenant_id=case.tenant_id,
    )


# ---------------------------------------------------------------- changes
async def update(db: AsyncSession, principal: Any, doc: Document, changes: dict[str, Any]) -> Document:
    if not principal.is_lawyer and doc.uploaded_by != principal.id:
        raise forbidden("Only your lawyer can change this document.")
    if "title" in changes and changes["title"] is not None:
        doc.title = clip(changes["title"].strip(), 255) or None
    if principal.is_lawyer:
        if changes.get("visibility") in ("client", "internal"):
            doc.visibility = changes["visibility"]
        if changes.get("doc_type") in analysis.DOC_TYPES:
            doc.doc_type = changes["doc_type"]
        if "case_id" in changes and changes["case_id"] != doc.case_id:
            if changes["case_id"] is None:
                doc.case_id = None
            else:
                case = await db.get(Case, changes["case_id"])
                if case is None or case.tenant_id != principal.tenant_id:
                    raise not_found("Case")
                if doc.client_id and doc.client_id != case.client_id:
                    raise bad_request("Choose a case for the same client.")
                doc.case_id, doc.client_id = case.id, case.client_id
    await db.flush()
    memory.index_after_commit(db, "document", doc.id)
    return doc


async def delete(db: AsyncSession, principal: Any, doc: Document) -> None:
    if not principal.is_lawyer and doc.uploaded_by != principal.id:
        raise forbidden("Only your lawyer can remove this document.")
    requests = (await db.scalars(select(CaseTask).where(
        CaseTask.document_id == doc.id, CaseTask.tenant_id == doc.tenant_id,
        CaseTask.expected_type.is_not(None), CaseTask.status == "open",
    ).with_for_update())).all()
    for task in requests:
        from app.modules.assistant import planner

        task.document_id = None
        case = await db.get(Case, task.case_id) if task.case_id else None
        lead = case.lead_lawyer_id if case else task.created_by
        if lead:
            await planner.plan_task(db, task, lead)
            await notify(db, lead, kind="task.updated", title=f"Upload withdrawn · {task.title}",
                         link="/lawyer/tasks", tenant_id=task.tenant_id)
        publish_after_commit(db, {task.client_id, task.created_by, lead}, "task.updated", {"id": str(task.id)})
    await memory.delete_source(db, "document", doc.id)
    path = doc.stored_path
    await db.delete(doc)
    await db.flush()

    from app.core.database import after_commit

    async def _remove_file() -> None:
        storage.delete(path)

    after_commit(db, _remove_file)
