"""Practice docket and read-only matching against a supplied cause list."""
import re
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select

from app.core.config import settings
from app.core.deps import DB, LawyerUser
from app.core.timeutil import IST
from app.modules.cases.models import Case, CourtRecord, Hearing

router = APIRouter(prefix="/docket", tags=["court docket"])
_CNR = re.compile(r"(?<![A-Z0-9])[A-Z]{4}(?:[ \t-]?[0-9]){12}(?![A-Z0-9])", re.I | re.ASCII)


class Listing(BaseModel):
    day: date = Field(ge=date(1900, 1, 1), le=date(9999, 12, 30))
    text: str = Field(default="", max_length=250_000)


def find_numbers(text):
    result = {}
    for number, line in enumerate(text.splitlines(), 1):
        for m in _CNR.finditer(line):
            cnr = re.sub(r"[ \t-]", "", m[0].upper())
            result.setdefault(cnr, []).append({"line": number, "excerpt": line[max(0, m.start()-90):m.end()+160]})
    return result


@router.post("")
async def docket(body: Listing, principal: LawyerUser, db: DB):
    start = datetime.combine(body.day, time.min, IST)
    end = start + timedelta(days=1)
    scope = Case.tenant_id == principal.tenant_id
    hits = find_numbers(body.text)
    pending = select(func.count()).select_from(CourtRecord).where(
        CourtRecord.case_id == Case.id, CourtRecord.decision.is_(None)).correlate(Case).scalar_subquery()
    stmt = select(Case.id, Case.title, Case.case_number, Case.cnr_number, Case.court_name, Case.watch_cnr,
                  Case.feed_checked, Case.feed_failed, pending.label("pending")).where(
        scope, Case.status != "closed").order_by(Case.title, Case.id)
    matters = {}
    for row in (await db.execute(stmt)).mappings():
        data = dict(row)
        watch = data.pop("watch_cnr")
        matters[row.id] = {**data, "watching": bool(watch and watch == row.cnr_number),
                           "matches": hits.get(row.cnr_number, []), "hearings": []}
    hearings = await db.execute(select(Hearing.case_id, Hearing.starts_at, Hearing.court_name,
        Hearing.court_hall, Hearing.judge, Hearing.purpose).join(Case, and_(
            Hearing.case_id == Case.id, Hearing.tenant_id == Case.tenant_id)).where(
                scope, Hearing.status == "scheduled", Hearing.starts_at >= start, Hearing.starts_at < end
            ).order_by(Hearing.starts_at, Hearing.id))
    for hearing in hearings.mappings():
        if hearing.case_id in matters:
            matters[hearing.case_id]["hearings"].append(dict(hearing))
    matched = {m["cnr_number"] for m in matters.values() if m["matches"]}
    return {"day": body.day, "items": list(matters.values()), "configured": bool(settings.court_feed_url),
            "recognized": len(hits), "matched": len(matched)}
