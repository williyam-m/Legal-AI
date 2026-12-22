"""Private working notes for a hearing, tied to verifiable passages in the case file."""
from __future__ import annotations

import asyncio
import re
import uuid
from collections import Counter
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import AppError, bad_request, not_found
from app.core.ratelimit import hit
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.cases.models import Case
from app.modules.documents.models import Document
from app.modules.studio import service
from app.modules.studio.models import CaseProof
from app.modules.studio.textops import build_report_docx

router = APIRouter(prefix="/cases/{case_id}/proof", tags=["hearing preparation"])


class Input(BaseModel):
    model_config = {"str_strip_whitespace": True, "extra": "forbid"}

    @field_validator("*", mode="after", check_fields=False)
    @classmethod
    def clean(cls, v):
        if isinstance(v, str) and any(ord(c) < 32 and c not in "\n\r\t" for c in v):
            raise ValueError("Remove control characters from this note.")
        return v


class Support(Input):
    document_id: uuid.UUID
    quote: str = Field(min_length=8, max_length=1000)
    position: Literal["supports", "challenges"]


class Issue(Input):
    issue: str = Field(min_length=3, max_length=300)
    witness: str = Field(default="", max_length=150)
    questions: str = Field(default="", max_length=2000)
    next_step: str = Field(default="", max_length=800)
    evidence: list[Support] = Field(default_factory=list, max_length=10)


class Plan(Input):
    revision: int = Field(ge=0)
    items: list[Issue] = Field(max_length=50)


class Find(Input):
    document_id: uuid.UUID
    phrase: str = Field(min_length=2, max_length=150)


def normalized(text):
    return " ".join((text or "").split())


async def documents(db, case, ids):
    stmt = select(Document).options(load_only(Document.id, Document.text_content, Document.title,
                                             Document.original_name)).where(
        Document.case_id == case.id, Document.tenant_id == case.tenant_id, Document.id.in_(ids),
        Document.status == "ready")
    return {d.id: d for d in await db.scalars(stmt)} if ids else {}


def matches(text, phrase):
    source = normalized(text)
    results = []
    for match in re.finditer(re.escape(normalized(phrase)), source, re.IGNORECASE):
        results.append(source[max(0, match.start() - 120):match.end() + 160])
        if len(results) == 10:
            break
    return results


@router.post("/find")
async def find(case_id: uuid.UUID, body: Find, principal: LawyerUser, db: DB):
    await hit(f"proof-find:{principal.id}", 80, 300)
    case = await service.get_case(db, principal, case_id)
    doc = (await documents(db, case, [body.document_id])).get(body.document_id)
    if not doc:
        raise not_found("Ready case file")
    if not doc.text_content:
        raise bad_request("No extracted text. Check the original or reprocess this file.")
    return await asyncio.to_thread(matches, doc.text_content, body.phrase)


async def check(db, case, rows):
    ids = {r.document_id for item in rows for r in item.evidence}
    if len(ids) > 20 or sum(len(i.evidence) for i in rows) > 100:
        raise bad_request("Use up to 20 case files and 100 passages in a hearing plan.")
    files = await documents(db, case, ids)

    def annotate():
        sources = {key: normalized(d.text_content) for key, d in files.items()}
        checked = []
        for item in rows:
            data = item.model_dump(mode="json")
            for ref, value in zip(item.evidence, data["evidence"]):
                doc = files.get(ref.document_id)
                quote = normalized(ref.quote)
                value["verified"] = bool(doc and len(quote) >= 8 and quote in sources[ref.document_id])
                value["name"] = (doc.title or doc.original_name) if doc else "File unavailable"
            checked.append(data)
        return checked

    return await asyncio.to_thread(annotate)


def report(case, revision, items):
    sections = [(case.title, [f"Private hearing plan · Revision {revision}",
                              "Positions and questions are working notes. Check each passage against the original."])]
    for index, item in enumerate(items, 1):
        lines = []
        if item["witness"]:
            lines.append(f"Witness · {item['witness']}")
        for ref in item["evidence"]:
            state = "Text matched" if ref["verified"] else "Recheck source"
            lines.extend([f"{ref['position'].title()} · {ref['name']} · {state}", ref["quote"]])
        if not any(r["verified"] and r["position"] == "supports" for r in item["evidence"]):
            lines.append("No supporting passage confirmed in the current files.")
        if item["questions"]:
            lines.append("Witness questions")
            lines.extend(item["questions"].splitlines())
        if item["next_step"]:
            lines.append("Next step · " + item["next_step"])
        sections.append((f"{index}. {item['issue']}", lines))
    return Response(build_report_docx("Order of proof", sections),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": 'attachment; filename="hearing-plan.docx"',
                             "Cache-Control": "private, no-store"})


@router.get("")
async def view(case_id: uuid.UUID, principal: LawyerUser, db: DB, download: bool = False):
    case = await service.get_case(db, principal, case_id)
    row = await db.get(CaseProof, case_id)
    if row and row.items is None:
        raise bad_request("Unable to read the hearing plan. Contact the practice administrator.")
    items = await check(db, case, [Issue.model_validate(r) for r in row.items]) if row else []
    revision = row.revision if row else 0
    if download:
        return report(case, revision, items)
    editor = await db.get(User, row.editor_id) if row and row.editor_id else None
    return {"revision": revision, "items": items, "edited_at": row.edited_at if row else None,
            "editor": editor.full_name if editor else None}


@router.post("")
async def save(case_id: uuid.UUID, body: Plan, principal: LawyerUser, db: DB):
    await hit(f"proof-edit:{principal.id}", 40, 300)
    case = await db.scalar(select(Case).where(Case.id == case_id, Case.tenant_id == principal.tenant_id)
                           .with_for_update())
    if not case:
        raise not_found("Case")
    row = await db.get(CaseProof, case_id)
    if row and row.items is None:
        raise bad_request("Unable to read the existing plan.")
    if body.revision != (row.revision if row else 0):
        raise AppError(409, "plan_changed", "This plan changed. Keep a copy of your notes and reload to review it.")
    items = await check(db, case, body.items)
    # A removed file must not prevent editing unrelated notes. Keep previously
    # recorded passages marked for review and require exact matches for new ones.
    def anchor(ref):
        return ref["document_id"], ref["position"], ref["quote"]

    known = Counter(anchor(r) for i in (row.items if row else []) for r in i["evidence"])
    unmatched = Counter(anchor(r) for i in items for r in i["evidence"] if not r["verified"])
    if unmatched - known:
        raise bad_request("A new passage could not be confirmed in its file. Recheck or remove it before saving.")
    if not row:
        row = CaseProof(case_id=case_id)
        db.add(row)
    row.revision = body.revision + 1
    row.items = [r.model_dump(mode="json") for r in body.items]
    row.editor_id, row.edited_at = principal.id, now_utc()
    await commit(db)
    return {"revision": row.revision, "items": items, "editor": principal.user.full_name, "edited_at": row.edited_at}
