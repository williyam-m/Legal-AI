"""Internal approvals bind to an exact case file or saved draft version."""
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import defer

from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import AppError, bad_request, forbidden, not_found
from app.core.timeutil import now_ist, now_utc
from app.modules.cases import service
from app.modules.cases.models import Case
from app.modules.cases.operations_models import Contract
from app.modules.documents.models import Document
from app.modules.notifications.service import notify
from app.modules.studio.models import Draft, DraftSignature

router = APIRouter(prefix="/contracts", tags=["contracts"])


class Terms(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    title: str = Field(min_length=2, max_length=180)
    counterparty: str = Field(min_length=2, max_length=200)
    value: str = Field(default="", max_length=80)
    renewal: date | None = Field(default=None, ge=date(1901, 1, 1))
    notice_days: int = Field(default=30, ge=0, le=730)
    source_type: Literal["document", "draft"]
    source_id: uuid.UUID
    version: int | None = Field(default=None, ge=1)


class Decision(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    revision: int = Field(ge=1)
    action: Literal["review", "submit", "approve", "return", "file", "archive"]
    note: str = Field(default="", max_length=2000)
    reviewers: list[uuid.UUID] = Field(default_factory=list, max_length=12)
    terms: Terms | None = None
    executed_copy: uuid.UUID | None = None
    confirmed: bool = False


def check_revision(row, revision):
    if revision != row.revision:
        raise AppError(409, "stale", "This record has changed. Refresh it and review the latest version.")


async def case_file(db, case, file_id):
    doc = (await db.execute(select(Document.id, Document.original_name, Document.sha256).where(
        Document.id == file_id, Document.tenant_id == case.tenant_id,
        Document.case_id == case.id, Document.status == "ready").with_for_update())).first()
    if not doc:
        raise not_found("Ready case file")
    return {"id": str(doc.id), "name": doc.original_name, "sha256": doc.sha256}


async def resolve(db, case, terms):
    if terms.source_type == "document":
        doc = await case_file(db, case, terms.source_id)
        return {**terms.model_dump(mode="json"), "source_name": doc["name"], "sha256": doc["sha256"], "version": None}
    draft = await db.scalar(select(Draft).where(Draft.id == terms.source_id, Draft.case_id == case.id,
        Draft.tenant_id == case.tenant_id).with_for_update().execution_options(populate_existing=True))
    if not draft or draft.status in ("generating", "failed") or not draft.body.strip():
        raise not_found("Ready case draft")
    if draft.version != terms.version:
        raise AppError(409, "changed", "The draft has changed. Start review again on the current version.")
    return {**terms.model_dump(mode="json"), "source_name": draft.title}


def payload(row, title, full=False):
    return {"id": row.id, "case_id": row.case_id, "case_title": title, "stage": row.stage,
            "revision": row.revision, "notice_on": row.notice_on, "updated_at": row.updated_at,
            **row.details, **({"history": row.history} if full else {})}


async def load(db, principal, contract_id, lock=False):
    stmt = select(Contract, Case).join(Case, Contract.case_id == Case.id).where(
        Case.tenant_id == principal.tenant_id, Contract.id == contract_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    result = (await db.execute(stmt)).first()
    if not result or not result[0].details or not result[0].history:
        raise not_found("Contract")
    return result


async def record(db, principal, case, row, action, note="", targets=()):
    row.updated_at = now_utc()
    row.revision += 1
    event = {"by": principal.user.full_name, "user_id": str(principal.id), "at": row.updated_at.isoformat(),
             "action": action, "note": note, "stage": row.stage}
    if action in ("intake", "review", "submit"):
        event["snapshot"] = row.details
    row.history = [*row.history, event]
    db.add(row)
    await db.flush()
    await service.add_event(db, case, "contract", "Contract · " + row.stage, detail=row.details["title"],
                            visibility="internal", actor_type="lawyer", actor_id=principal.id,
                            ref_type="contract", ref_id=row.id)
    for uid in set(targets) - {principal.id}:
        await notify(db, uid, tenant_id=case.tenant_id, kind="contract.updated",
                     title="Contract · " + row.stage, body=row.details["title"],
                     link=f"/lawyer/contracts/{row.id}")
    await commit(db)
    return payload(row, case.title, True)


@router.get("")
async def contracts(principal: LawyerUser, db: DB, case_id: uuid.UUID | None = None):
    stmt = select(Contract, Case.title).options(defer(Contract.history)).join(Case, Case.id == Contract.case_id).where(
        Case.tenant_id == principal.tenant_id)
    if case_id:
        stmt = stmt.where(Case.id == case_id)
    rows = await db.execute(stmt.order_by(Contract.updated_at.desc()))
    return [payload(row, title) for row, title in rows if row.details]


@router.post("/case/{case_id}", status_code=201)
async def register(case_id: uuid.UUID, body: Terms, principal: LawyerUser, db: DB):
    case = await service.get_case_for(db, principal, case_id)
    terms = await resolve(db, case, body)
    row = Contract(case_id=case.id, stage="intake", revision=0, details=terms, history=[],
                   notice_on=body.renewal - timedelta(days=body.notice_days) if body.renewal else None)
    return await record(db, principal, case, row, "intake")


@router.get("/{contract_id}")
async def detail(contract_id: uuid.UUID, principal: LawyerUser, db: DB):
    row, case = await load(db, principal, contract_id)
    return payload(row, case.title, True)


@router.post("/{contract_id}/decisions")
async def decide(contract_id: uuid.UUID, body: Decision, principal: LawyerUser, db: DB):
    row, case = await load(db, principal, contract_id, lock=True)
    check_revision(row, body.revision)
    action, data = body.action, row.details
    if row.stage not in {
        "review": {"intake", "review", "approval", "signature"}, "submit": {"review"},
        "approve": {"approval"}, "return": {"approval", "signature"},
        "file": {"signature"}, "archive": {"intake", "review", "approval", "signature", "executed"},
    }[action]:
        raise bad_request("This action is unavailable at the current stage.")
    targets = [case.lead_lawyer_id]
    if action == "archive":
        if not body.note:
            raise bad_request("Add a reason for archiving.")
        row.stage = "archived"
    elif action == "return":
        if not body.note:
            raise bad_request("Describe the changes needed.")
        row.stage = "review"
        row.details = {**data, "reviewers": [], "approved": []}
    elif action == "review":
        if not body.terms:
            raise bad_request("Confirm the terms and source to review.")
        row.stage = "review"
        row.details = await resolve(db, case, body.terms)
        row.notice_on = body.terms.renewal - timedelta(days=body.terms.notice_days) if body.terms.renewal else None
    else:
        # Re-read under lock. Editing a draft invalidates the whole approval round.
        terms = Terms.model_validate({k: data[k] for k in Terms.model_fields})
        current = await resolve(db, case, terms)
        if data.get("sha256") != current.get("sha256"):
            raise bad_request("The source file changed. Start review again.")
        if action == "submit":
            if not body.reviewers or len(set(body.reviewers)) != len(body.reviewers):
                raise bad_request("Select one or more different approvers.")
            for uid in body.reviewers:
                await service.validate_owner(db, case.tenant_id, "lawyer", uid)
            row.details = {**data, "reviewers": list(map(str, body.reviewers)), "approved": []}
            targets.extend(body.reviewers)
            row.stage = "approval"
        elif action == "approve":
            if str(principal.id) not in data["reviewers"] or str(principal.id) in data["approved"]:
                raise forbidden("Only a pending approver may approve this version.")
            approved = [*data["approved"], str(principal.id)]
            row.details = {**data, "approved": approved}
            if set(approved) == set(data["reviewers"]):
                row.stage = "signature"
        elif action == "file":
            if not body.confirmed:
                raise bad_request("Confirm the execution record before filing.")
            if body.executed_copy:
                evidence = await case_file(db, case, body.executed_copy)
            else:
                receipt = await db.scalar(select(DraftSignature.id).where(
                    DraftSignature.tenant_id == case.tenant_id, DraftSignature.draft_id == terms.source_id,
                    DraftSignature.version == terms.version, DraftSignature.signer_id == case.client_id
                )) if terms.source_type == "draft" else None
                if not receipt:
                    raise bad_request("Select the executed copy or obtain the client's signature for this version.")
                evidence = {"receipt": str(receipt)}
            row.stage = "executed"
            row.details = {**data, "evidence": evidence}
    return await record(db, principal, case, row, action, body.note, targets)


async def renewal_alerts(db):
    rows = await db.execute(select(Contract, Case).join(Case, Contract.case_id == Case.id).where(
        Contract.stage == "executed", Contract.notice_on <= now_ist().date(), Contract.notified_at.is_(None)
    ).order_by(Contract.notice_on).limit(200).with_for_update(of=Contract, skip_locked=True))
    for row, case in rows:
        await notify(db, case.lead_lawyer_id, kind="contract.notice", title="Review contract renewal",
                     body=f"{row.details['title']} · Renewal {row.details['renewal']}",
                     tenant_id=case.tenant_id, link=f"/lawyer/contracts/{row.id}", priority="high")
        row.notified_at = now_utc()
