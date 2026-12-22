"""Case timekeeping and receivables. Monetary values are integer paise."""
from __future__ import annotations

import math
import uuid
from datetime import date

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.core.database import commit
from app.core.deps import CurrentUser, DB, LawyerUser
from app.core.errors import bad_request, forbidden, not_found
from app.core.realtime import publish_after_commit
from app.core.timeutil import now_ist, now_utc, to_ist
from app.modules.auth.models import User
from app.modules.cases import service
from app.modules.cases.fee_models import FeeEntry, Invoice, Payment
from app.modules.notifications.service import notify
from app.modules.studio.textops import build_report_docx
from app.modules.tenants.models import Tenant

router = APIRouter(prefix="/cases/{case_id}/billing", tags=["billing"])


class Input(BaseModel):
    model_config = {"str_strip_whitespace": True, "extra": "forbid"}


class Work(Input):
    worked: date
    narrative: str = Field(min_length=3, max_length=500, pattern=r"^[^\x00-\x1f]+$")
    code: str = Field(default="", pattern=r"^[A-Za-z0-9._-]{0,32}$")
    rate: int = Field(strict=True, ge=100, le=100_000_000)
    minutes: int | None = Field(strict=True, ge=0, le=1440)


class Issue(Input):
    entries: list[uuid.UUID] = Field(min_length=1, max_length=100)
    number: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9./_-]{0,39}$")
    due: date
    total: int = Field(strict=True, gt=0)


class Receipt(Input):
    amount: int = Field(strict=True, gt=0, le=240_000_000_000)
    request_id: uuid.UUID
    received: date
    reference: str = Field(min_length=2, max_length=100, pattern=r"^[^\x00-\x1f]+$")


class Correction(Input):
    reason: str = Field(min_length=4, max_length=250, pattern=r"^[^\x00-\x1f]+$")


def can_issue(principal, case):
    return principal.is_lawyer and not principal.is_staff and (principal.is_owner or case.lead_lawyer_id == principal.id)


def line(row):
    amount = None if row.minutes is None else row.rate if not row.minutes else (row.rate * row.minutes + 30) // 60
    return {"worked": row.worked.isoformat(), "narrative": row.narrative, "code": row.code,
            "rate": row.rate, "minutes": row.minutes, "amount": amount}


def invoice_view(row):
    return {"id": row.id, "number": row.number, "due": row.due, "total": row.total, "paid": row.paid,
            "outstanding": 0 if row.voided_at else row.total - row.paid, "issued": row.created_at,
            "voided": row.voided_at, "reason": row.void_reason}


def scope(case, principal):
    query = select(Invoice).where(Invoice.case_id == case.id, Invoice.tenant_id == case.tenant_id)
    if principal.is_client:
        query = query.where(Invoice.client_id == principal.id)
    elif not can_issue(principal, case):
        query = query.where(False)
    return query


async def get_invoice(db, principal, case_id, invoice_id, *, write=False):
    case = await service.get_case_for(db, principal, case_id)
    query = scope(case, principal).where(Invoice.id == invoice_id)
    if write:
        if not can_issue(principal, case):
            raise forbidden()
        query = query.with_for_update().execution_options(populate_existing=True)
    invoice = await db.scalar(query)
    if not invoice or not invoice.statement:
        raise not_found("Invoice")
    return case, invoice


async def publish(db, case, principal, invoice, action):
    await notify(db, invoice.client_id, kind="billing.updated", title=f"{action} · {invoice.number}",
                 link=f"/client/cases/{case.id}?tab=billing", body=case.title, tenant_id=case.tenant_id)
    publish_after_commit(db, {principal.id, case.lead_lawyer_id, invoice.client_id}, "billing.updated",
                         {"case_id": str(case.id)})
    await commit(db)
    return invoice_view(invoice)


@router.get("")
async def overview(case_id: uuid.UUID, principal: CurrentUser, db: DB,
                   offset: int = Query(0, ge=0, le=1_000_000), skip: int = Query(0, ge=0, le=1_000_000)):
    case = await service.get_case_for(db, principal, case_id)
    query = scope(case, principal)
    unpaid = query.where(Invoice.voided_at.is_(None)).with_only_columns(func.sum(Invoice.total - Invoice.paid))
    invoices = (await db.scalars(query.order_by(Invoice.created_at.desc(), Invoice.id).limit(21).offset(offset))).all()
    result = {"balance": int(await db.scalar(unpaid) or 0), "invoices": [invoice_view(i) for i in invoices[:20]],
              "more": len(invoices) > 20, "can_issue": can_issue(principal, case)}
    if principal.is_lawyer:
        query = select(FeeEntry, User.full_name).join(User, User.id == FeeEntry.author_id).where(
            FeeEntry.case_id == case_id, FeeEntry.invoice_id.is_(None))
        if not result["can_issue"]:
            query = query.where(FeeEntry.author_id == principal.id)
        rows = (await db.execute(query.order_by(FeeEntry.minutes.is_not(None), FeeEntry.created_at.desc(), FeeEntry.id)
                                 .offset(skip).limit(101))).all()
        result["entries"] = [{**line(row), "id": row.id, "author": name, "mine": row.author_id == principal.id,
                              "started": row.created_at} for row, name in rows[:100]]
        result["more_entries"] = len(rows) > 100
        running = await db.scalar(select(FeeEntry.case_id).where(
            FeeEntry.author_id == principal.id, FeeEntry.minutes.is_(None)))
        if running:
            await service.get_case_for(db, principal, running)
        result["timer_case"] = running
    return result


@router.post("/entries", status_code=201)
async def enter(case_id: uuid.UUID, body: Work, principal: LawyerUser, db: DB):
    case = await service.get_case_for(db, principal, case_id)
    today = now_ist().date()
    if body.worked > today or (body.minutes is None and body.worked != today):
        raise bad_request("Use today for timers and a current or past date for completed work.")
    entry = await db.scalar(insert(FeeEntry).values(**body.model_dump(), case_id=case_id, author_id=principal.id)
                            .on_conflict_do_nothing().returning(FeeEntry.id))
    if not entry:
        raise bad_request("Stop your running timer before starting another.")
    publish_after_commit(db, {principal.id, case.lead_lawyer_id}, "billing.updated", {"case_id": str(case.id)})
    await commit(db)
    return {"id": entry}


async def pending_entry(case_id, entry_id, principal, db):
    case = await service.get_case_for(db, principal, case_id)
    entry = await db.scalar(select(FeeEntry).where(
        FeeEntry.case_id == case_id, FeeEntry.id == entry_id, FeeEntry.invoice_id.is_(None)
    ).with_for_update().execution_options(populate_existing=True))
    if not entry or (entry.author_id != principal.id and not can_issue(principal, case)):
        raise not_found("Unbilled entry")
    publish_after_commit(db, {entry.author_id, principal.id, case.lead_lawyer_id}, "billing.updated",
                         {"case_id": str(case.id)})
    return entry


@router.post("/entries/{entry_id}/stop")
async def stop(case_id: uuid.UUID, entry_id: uuid.UUID, principal: LawyerUser, db: DB):
    entry = await pending_entry(case_id, entry_id, principal, db)
    if entry.minutes is not None:
        raise bad_request("Timer has already stopped.")
    elapsed = max(1, math.ceil((now_utc() - entry.created_at).total_seconds() / 60))
    if elapsed > 1440:
        raise bad_request("This timer ran for over a day. Discard it and enter the actual time worked.")
    entry.minutes = elapsed
    await commit(db)
    return line(entry)


@router.delete("/entries/{entry_id}", status_code=204)
async def discard(case_id: uuid.UUID, entry_id: uuid.UUID, principal: LawyerUser, db: DB):
    await db.delete(await pending_entry(case_id, entry_id, principal, db))
    await commit(db)


@router.post("/invoices", status_code=201)
async def issue(case_id: uuid.UUID, body: Issue, principal: LawyerUser, db: DB):
    case = await service.get_case_for(db, principal, case_id)
    if not can_issue(principal, case):
        raise forbidden()
    if body.due < now_ist().date():
        raise bad_request("Choose a due date today or later.")
    rows = (await db.scalars(select(FeeEntry).where(
        FeeEntry.case_id == case_id, FeeEntry.invoice_id.is_(None), FeeEntry.id.in_(body.entries),
        FeeEntry.minutes.is_not(None)).order_by(FeeEntry.worked, FeeEntry.id).with_for_update()
        .execution_options(populate_existing=True))).all()
    lines = [line(r) for r in rows]
    if len(rows) != len(body.entries) or any(not item["narrative"] for item in lines):
        raise bad_request("Select distinct, completed and unbilled entries from this case.")
    if sum(item["amount"] for item in lines) != body.total:
        raise bad_request("The amount changed. Refresh the preview and try again.")
    snapshot = {"items": lines, "case_title": case.title, "practice": (await db.get(Tenant, case.tenant_id)).name,
                "client": (await db.get(User, case.client_id)).full_name}
    invoice = await db.scalar(insert(Invoice).values(
        tenant_id=case.tenant_id, case_id=case_id, author_id=principal.id, client_id=case.client_id,
        number=body.number.upper(), due=body.due, total=body.total, statement=snapshot,
    ).on_conflict_do_nothing().returning(Invoice))
    if not invoice:
        raise bad_request("Invoice number already used in this practice.")
    for row in rows:
        row.invoice_id = invoice.id
    return await publish(db, case, principal, invoice, "Invoice issued")


def money(value):
    return f"INR {value // 100:,}.{value % 100:02d}"


def export_statement(invoice, receipts):
    snapshot = invoice.statement
    lines = []
    for item in snapshot["items"]:
        basis = f"{item['minutes']} min at {money(item['rate'])}/hr" if item["minutes"] else "Fixed fee"
        lines.append(f"{item['worked']} · {item['code']} {item['narrative']} · {basis} · {money(item['amount'])}")
    payments = [f"{r.received} · {r.reference} · {money(r.amount)}" +
                (f" · Reversed · {r.reason}" if r.reversed_at else "") for r in receipts]
    due = 0 if invoice.voided_at else invoice.total - invoice.paid
    sections = [(snapshot["practice"], [snapshot["client"], snapshot["case_title"],
                 f"Issued {to_ist(invoice.created_at).date()} · Due {invoice.due}"]),
                ("Work", lines), ("Total", [money(invoice.total)])]
    if payments:
        sections.append(("Payment history", payments))
    if invoice.voided_at:
        sections.append(("Void", [invoice.void_reason]))
    sections.append(("Balance due", [money(due)]))
    return Response(build_report_docx(f"Invoice {invoice.number}", sections),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": 'attachment; filename="invoice.docx"',
                             "Cache-Control": "private, no-store"})


@router.get("/invoices/{invoice_id}")
async def detail(case_id: uuid.UUID, invoice_id: uuid.UUID, principal: CurrentUser, db: DB, download: bool = False):
    _, invoice = await get_invoice(db, principal, case_id, invoice_id)
    receipts = (await db.scalars(select(Payment).where(
        Payment.invoice_id == invoice_id).order_by(Payment.created_at, Payment.id))).all()
    if download:
        return export_statement(invoice, receipts)
    return {**invoice_view(invoice), **invoice.statement,
            "payments": [{"id": r.id, "amount": r.amount, "reference": r.reference, "received": r.received,
                          "reversed": r.reversed_at, "reason": r.reason} for r in receipts]}


@router.post("/invoices/{invoice_id}/payments")
async def receive(case_id: uuid.UUID, invoice_id: uuid.UUID, body: Receipt, principal: LawyerUser, db: DB):
    case, invoice = await get_invoice(db, principal, case_id, invoice_id, write=True)
    existing = await db.scalar(select(Payment).where(
        Payment.invoice_id == invoice.id, Payment.request_id == body.request_id))
    if existing:
        if (existing.amount, existing.received, existing.reference) != (body.amount, body.received, body.reference):
            raise bad_request("Payment request already used for a different record.")
        return invoice_view(invoice)
    if invoice.voided_at or body.amount > invoice.total - invoice.paid:
        raise bad_request("This amount exceeds the open balance. Refresh the invoice.")
    if not to_ist(invoice.created_at).date() <= body.received <= now_ist().date():
        raise bad_request("Enter a date between issue and today.")
    refs = (await db.scalars(select(Payment.reference).where(
        Payment.invoice_id == invoice_id, Payment.reversed_at.is_(None)))).all()
    if any((r or "").casefold() == body.reference.casefold() for r in refs):
        raise bad_request("This payment reference is already recorded.")
    db.add(Payment(invoice_id=invoice.id, author_id=principal.id, **body.model_dump()))
    invoice.paid += body.amount
    return await publish(db, case, principal, invoice, "Payment recorded")


@router.post("/invoices/{invoice_id}/payments/{payment_id}/reverse")
async def reverse(case_id: uuid.UUID, invoice_id: uuid.UUID, payment_id: uuid.UUID,
                  body: Correction, principal: LawyerUser, db: DB):
    case, invoice = await get_invoice(db, principal, case_id, invoice_id, write=True)
    entry = await db.scalar(select(Payment).where(Payment.invoice_id == invoice.id,
                                                 Payment.id == payment_id, Payment.reversed_at.is_(None)))
    if not entry or invoice.voided_at:
        raise bad_request("No active payment with this reference.")
    entry.reversed_at, entry.reason = now_utc(), body.reason
    invoice.paid -= entry.amount
    return await publish(db, case, principal, invoice, "Payment record reversed")


@router.post("/invoices/{invoice_id}/void")
async def void(case_id: uuid.UUID, invoice_id: uuid.UUID, body: Correction, principal: LawyerUser, db: DB):
    case, invoice = await get_invoice(db, principal, case_id, invoice_id, write=True)
    if invoice.paid or invoice.voided_at:
        raise bad_request("Only an unpaid, active invoice can be voided.")
    invoice.voided_at, invoice.void_reason = now_utc(), body.reason
    entries = (await db.scalars(select(FeeEntry).where(FeeEntry.invoice_id == invoice.id).with_for_update())).all()
    for row in entries:
        row.invoice_id = None
    return await publish(db, case, principal, invoice, "Invoice voided")
