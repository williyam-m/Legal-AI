"""Manual dispatch register. Carrier events and proofs are supplied by the practice."""
import uuid
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import bad_request, not_found
from app.core.timeutil import now_utc
from app.modules.cases import service
from app.modules.cases.contracts import case_file, check_revision
from app.modules.cases.models import Case
from app.modules.cases.operations_models import Dispatch
from app.modules.documents.models import Document
from app.modules.documents.service import doc_url
from app.modules.notifications.service import notify

router = APIRouter(prefix="/dispatches", tags=["dispatches"])


class Shipment(BaseModel):
    model_config = {"str_strip_whitespace": True, "extra": "forbid"}
    case_id: uuid.UUID
    document_id: uuid.UUID
    recipient: str = Field(min_length=2, max_length=180)
    carrier: str = Field(min_length=2, max_length=100)
    tracking: str = Field(min_length=2, max_length=100)


class Scan(BaseModel):
    model_config = {"str_strip_whitespace": True, "extra": "forbid"}
    revision: int = Field(ge=1)
    status: Literal["transit", "failed", "delivered", "returned", "cancelled"]
    note: str = Field(min_length=2, max_length=1000)
    proof_id: uuid.UUID | None = None


def entry(principal, status, note, proof=None):
    return {"by": principal.user.full_name, "at": now_utc().isoformat(),
            "note": note, "status": status, "proof": proof}


@router.get("")
async def dispatches(principal: LawyerUser, db: DB, case_id: uuid.UUID | None = None):
    stmt = select(Dispatch, Case.title).join(Case, Case.id == Dispatch.case_id).where(
        Case.tenant_id == principal.tenant_id)
    if case_id:
        stmt = stmt.where(Case.id == case_id)
    rows = await db.execute(stmt.order_by(Dispatch.updated_at.desc()))
    items = [{"id": row.id, "case_title": title, "status": row.status, "revision": row.revision,
              **row.record} for row, title in rows if row.record]
    # Resolve attachment links in one scoped lookup, without transferring extracted text or notes.
    if not items:
        return []
    references = {uuid.UUID(item["document"]["id"]) for item in items}
    references.update(uuid.UUID(h["proof"]["id"]) for item in items for h in item["history"] if h.get("proof"))
    files = await db.execute(select(Document.id, Document.case_id, Document.sha256).where(
        Document.tenant_id == principal.tenant_id, Document.id.in_(references)))
    links = {(str(f.case_id), str(f.id), f.sha256): doc_url(f) for f in files}

    def attach(cid, ref):
        return {**ref, "url": links.get((cid, ref["id"], ref["sha256"]))}

    for item in items:
        cid = item["case_id"]
        item["document"] = attach(cid, item["document"])
        item["history"] = [{**h, "proof": attach(cid, h["proof"])} if h.get("proof") else h for h in item["history"]]
    return items


@router.post("", status_code=201)
async def log_shipment(body: Shipment, principal: LawyerUser, db: DB):
    case = await service.get_case_for(db, principal, body.case_id)
    doc = await case_file(db, case, body.document_id)
    row = Dispatch(case_id=case.id, revision=1, status="sent", updated_at=now_utc(),
                   record={**body.model_dump(mode="json"), "document": doc,
                           "history": [entry(principal, "sent", "")]})
    db.add(row)
    await commit(db)
    return {"id": row.id}


@router.post("/{dispatch_id}")
async def update(dispatch_id: uuid.UUID, body: Scan, principal: LawyerUser, db: DB):
    result = (await db.execute(select(Dispatch, Case).join(Case, Case.id == Dispatch.case_id).where(
        Dispatch.id == dispatch_id, Case.tenant_id == principal.tenant_id).with_for_update())).first()
    if not result:
        raise not_found("Dispatch")
    row, case = result
    check_revision(row, body.revision)
    if row.status in ("delivered", "returned", "cancelled"):
        raise bad_request("This shipment is closed.")
    proof = await case_file(db, case, body.proof_id) if body.proof_id else None
    history = [*row.record["history"], entry(principal, body.status, body.note, proof)]
    row.status, row.updated_at, row.revision = body.status, now_utc(), row.revision + 1
    row.record = {**row.record, "history": history}
    if body.status in ("failed", "returned"):
        await notify(db, case.lead_lawyer_id, kind="dispatch.failed", title="Delivery needs attention",
                     body=row.record["tracking"], tenant_id=case.tenant_id, priority="high",
                     link=f"/lawyer/dispatches?case={case.id}")
    await commit(db)
    return {"id": row.id}
