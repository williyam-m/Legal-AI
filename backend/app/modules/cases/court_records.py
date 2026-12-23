"""Import by CNR from a court data adapter or a practice-supplied JSON file."""
import asyncio
import hashlib
import json
import uuid
from datetime import date, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field, HttpUrl, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.core.database import commit, session_scope
from app.core.deps import DB, LawyerUser
from app.core.errors import AppError, bad_request, not_found
from app.core.ratelimit import hit
from app.core.realtime import publish_after_commit
from app.core.timeutil import now_utc, to_ist
from app.modules.cases import service
from app.modules.cases.models import Case, CourtRecord, Hearing
from app.modules.cases.schemas import HearingCreate
from app.modules.notifications.service import notify

router = APIRouter(prefix="/cases/{case_id}/court-records", tags=["court records"])


class Entry(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}
    reference: str = Field(min_length=1, max_length=160)
    issued: date
    summary: str = Field(min_length=2, max_length=3000)
    source_url: HttpUrl
    next_hearing: date | None = None

    @field_validator("source_url")
    @classmethod
    def safe_link(cls, v):
        if v.scheme != "https" or v.username or v.password:
            raise ValueError("Use HTTPS links without embedded credentials.")
        return v


class CourtBatch(BaseModel):
    model_config = {"extra": "forbid"}
    cnr: str = Field(pattern=r"^[A-Z]{4}\d{12}$")
    records: list[Entry] = Field(max_length=100)


class Decision(BaseModel):
    action: Literal["record", "dismiss", "schedule"]
    hearing: HearingCreate | None = None


async def fetch_feed(cnr: str) -> CourtBatch:
    if not settings.court_feed_url:
        raise bad_request("No court feed configured.")
    try:
        url = httpx.URL(settings.court_feed_url)
        if url.scheme != "https" or not url.host or url.userinfo:
            raise bad_request("The court feed requires an HTTPS endpoint.")
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if settings.court_feed_token:
            headers["Authorization"] = "Bearer " + settings.court_feed_token
        async with asyncio.timeout(15), httpx.AsyncClient(timeout=10, follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", url.copy_set_param("cnr", cnr), headers=headers) as res:
                res.raise_for_status()
                payload = bytearray()
                async for chunk in res.aiter_raw():
                    if len(payload) + len(chunk) > 1_000_000:
                        raise bad_request("The court feed response is too large.")
                    payload.extend(chunk)
        return CourtBatch.model_validate_json(bytes(payload))
    except (httpx.HTTPError, httpx.InvalidURL, TimeoutError, ValidationError, UnicodeError):
        raise bad_request("Unable to read the configured court feed. Check the provider and response format.") from None


async def _locked_case(db, principal, case_id):
    case = await db.scalar(select(Case).where(Case.id == case_id, Case.tenant_id == principal.tenant_id)
                           .with_for_update().execution_options(populate_existing=True))
    if not case:
        raise not_found("Case")
    return case


async def ingest(db, principal, case_id, batch, origin):
    case = await _locked_case(db, principal, case_id)
    result = await store_entries(db, case, principal.id, batch, origin)
    await commit(db)
    return result


async def store_entries(db, case, actor_id, batch, origin):
    if not case.cnr_number or batch.cnr != case.cnr_number:
        raise bad_request("The CNR does not match this case. Check the record before importing.")
    rows = []
    for entry in batch.records:
        data = {"cnr": batch.cnr, **entry.model_dump(mode="json")}
        fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        rows.append({"case_id": case.id, "fingerprint": fingerprint, "data": data, "origin": origin})
    if not rows:
        return {"added": 0, "duplicates": 0}
    new = (await db.scalars(insert(CourtRecord).values(rows).on_conflict_do_nothing(
        index_elements=["case_id", "fingerprint"]).returning(CourtRecord.id))).all()
    if new:
        await notify(db, case.lead_lawyer_id, kind="court.updated", title=f"Review court records · {case.title}",
                     body=f"{len(new)} new entries", link=f"/lawyer/cases/{case.id}?tab=hearings",
                     tenant_id=case.tenant_id)
        publish_after_commit(db, {actor_id, case.lead_lawyer_id}, "court.updated", {"case_id": str(case.id)})
    return {"added": len(new), "duplicates": len(rows)-len(new)}


@router.post("/import")
async def upload(case_id: uuid.UUID, body: CourtBatch, principal: LawyerUser, db: DB):
    await hit(f"court-import:{principal.id}", 20, 300)
    return await ingest(db, principal, case_id, body, "file")


@router.post("/sync")
async def sync(case_id: uuid.UUID, principal: LawyerUser, db: DB):
    await hit(f"court-sync:{principal.id}", 10, 300)
    case = await service.get_case_for(db, principal, case_id)
    if not case.cnr_number:
        raise bad_request("Enter a CNR in the case details first.")
    cnr = case.cnr_number
    await commit(db)
    return await ingest(db, principal, case_id, await fetch_feed(cnr), "feed")


@router.get("")
async def records(case_id: uuid.UUID, principal: LawyerUser, db: DB, offset: int = Query(0, ge=0, le=1000000)):
    case = await service.get_case_for(db, principal, case_id)
    rows = (await db.scalars(select(CourtRecord).where(CourtRecord.case_id == case_id)
                             .order_by(CourtRecord.decision.is_not(None), CourtRecord.created_at.desc(), CourtRecord.id)
                             .limit(21).offset(offset))).all()
    return {"items": [{**r.data, "id": r.id, "origin": r.origin, "decision": r.decision, "decided_at": r.decided_at}
                      for r in rows[:20] if r.data], "more": len(rows) > 20, "configured": bool(settings.court_feed_url),
            "watching": bool(case.watch_cnr and case.watch_cnr == case.cnr_number),
            "checked": case.feed_checked, "failed": case.feed_failed}


@router.post("/{record_id}/review")
async def decide(case_id: uuid.UUID, record_id: uuid.UUID, body: Decision, principal: LawyerUser, db: DB):
    case = await _locked_case(db, principal, case_id)
    row = await db.scalar(select(CourtRecord).where(
        CourtRecord.id == record_id, CourtRecord.case_id == case.id).with_for_update())
    if not row or not row.data:
        raise not_found("Court record")
    if row.decision:
        raise bad_request("This entry has already been reviewed.")
    data = row.data
    if body.action != "dismiss" and data["cnr"] != case.cnr_number:
        raise bad_request("The case CNR changed. Check the original.")
    if body.action == "schedule":
        hearing = body.hearing
        if not hearing or to_ist(hearing.starts_at).date().isoformat() != data["next_hearing"]:
            raise bad_request("Confirm the recorded date and enter a hearing time.")
        if await db.scalar(select(Hearing.id).where(
                Hearing.case_id == case.id, Hearing.starts_at == hearing.starts_at, Hearing.status == "scheduled")):
            raise bad_request("There is already a hearing at this time.")
        await service.add_hearing(db, principal, case, hearing)
    row.decision, row.decided_at, row.decided_by = body.action, now_utc(), principal.id
    await service.add_event(db, case, "court_record", f"Court record · {data['reference']} · {body.action}",
                            detail=data["summary"] if body.action != "dismiss" else "",
                            visibility="internal", actor_type="lawyer", actor_id=principal.id,
                            ref_type="court_record", ref_id=row.id)
    publish_after_commit(db, {principal.id, case.lead_lawyer_id}, "court.updated", {"case_id": str(case.id)})
    await commit(db)
    return {"decision": row.decision}


class Watch(BaseModel):
    cnr: str | None = Field(default=None, pattern=r"^[A-Z]{4}\d{12}$")


@router.post("/watch")
async def watch(case_id: uuid.UUID, body: Watch, principal: LawyerUser, db: DB):
    case = await _locked_case(db, principal, case_id)
    if body.cnr and (body.cnr != case.cnr_number or not settings.court_feed_url or case.status == "closed"):
        raise bad_request("Check the current CNR, case status and court provider.")
    if body.cnr != case.watch_cnr:
        case.watch_cnr, case.feed_checked, case.feed_failed = body.cnr, None, False
    await commit(db)
    return {"watching": bool(case.watch_cnr)}


async def check_feed(case_id, cnr, last_checked):
    # Do not hold a connection during provider I/O. Recheck consent before storing a response.
    try:
        batch = await fetch_feed(cnr)
    except AppError:
        batch = None
    async with session_scope() as db:
        case = await db.scalar(select(Case).where(
            Case.id == case_id, Case.status != "closed", Case.watch_cnr == cnr,
            Case.cnr_number == cnr, Case.feed_checked == last_checked,
        ).with_for_update())
        if case is None:
            return
        failed = batch is None or batch.cnr != cnr
        if not failed:
            await store_entries(db, case, case.lead_lawyer_id, batch, "feed")
        elif not case.feed_failed:
            await notify(db, case.lead_lawyer_id, kind="court.failed", title="Court feed needs attention",
                         body=case.title, link=f"/lawyer/cases/{case.id}?tab=hearings", tenant_id=case.tenant_id)
        case.feed_checked, case.feed_failed = now_utc(), failed


async def sweep():
    if not settings.court_feed_url:
        return
    # One worker sweep per five minutes, oldest attempts first. A full batch fits the job timeout.
    for _ in range(20):
        async with session_scope() as db:
            row = (await db.execute(select(Case.id, Case.watch_cnr, Case.feed_checked).where(
                Case.watch_cnr.is_not(None), Case.watch_cnr == Case.cnr_number, Case.status != "closed",
                (Case.feed_checked.is_(None)) | (Case.feed_checked < now_utc() - timedelta(hours=24))
            ).order_by(Case.feed_checked.asc().nulls_first(), Case.id).limit(1))).first()
        if not row:
            break
        await check_feed(*row)
