"""Legal workspace: shared helpers for drafting, review, comparison, translation, chronology and research.

Everything here is practice-scoped: a lawyer only ever sees their own practice's drafts, playbooks and
analyses. Clients only see drafts their lawyer has shared with them.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import bad_request, not_found
from app.core.realtime import publish
from app.core.text import clip, display_name
from app.core.timeutil import now_ist
from app.modules.auth.models import User
from app.modules.cases.models import Case
from app.modules.documents.analysis import format_inr
from app.modules.documents.models import Document
from app.modules.india.catalog import LANGUAGES, court_type_label
from app.modules.lawyers.models import LawyerProfile
from app.modules.memory import service as memory
from app.modules.studio import templates as tpl
from app.modules.studio import textops
from app.modules.studio.models import Analysis, Draft, DraftTemplate, Playbook
from app.modules.tenants.models import Tenant

log = logging.getLogger(__name__)

MAX_SOURCE_CHARS = 120_000
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def long_date(d: date) -> str:
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def language_name(code: str | None) -> str:
    return LANGUAGES.get(code or "en", "English")


# ---------------------------------------------------------------- access
async def get_case(db: AsyncSession, principal: Any, case_id: uuid.UUID | None) -> Case | None:
    if case_id is None:
        return None
    case = await db.get(Case, case_id)
    if case is None or case.tenant_id != principal.tenant_id:
        raise not_found("Case")
    return case


async def get_draft_for(db: AsyncSession, principal: Any, draft_id: uuid.UUID, *, lock: bool = False) -> Draft:
    draft = await db.get(Draft, draft_id, with_for_update=lock)
    if draft is None:
        raise not_found("Draft")
    if principal.is_lawyer:
        if draft.tenant_id != principal.tenant_id:
            raise not_found("Draft")
        return draft
    if draft.shared_at is None or draft.client_id != principal.id:
        raise not_found("Draft")
    return draft


async def get_analysis_for(db: AsyncSession, principal: Any, analysis_id: uuid.UUID) -> Analysis:
    a = await db.get(Analysis, analysis_id)
    if a is None or a.tenant_id != principal.tenant_id:
        raise not_found("Analysis")
    return a


async def get_template_for(db: AsyncSession, principal: Any, template_id: uuid.UUID) -> DraftTemplate:
    t = await db.get(DraftTemplate, template_id)
    if t is None or t.tenant_id != principal.tenant_id:
        raise not_found("Template")
    return t


async def get_playbook_for(db: AsyncSession, principal: Any, playbook_id: uuid.UUID) -> Playbook:
    p = await db.get(Playbook, playbook_id)
    if p is None or p.tenant_id != principal.tenant_id:
        raise not_found("Playbook")
    return p


# ---------------------------------------------------------------- source texts
async def load_source(db: AsyncSession, principal: Any, spec: dict[str, Any]) -> dict[str, Any]:
    """Resolve {type: document|draft|version|text, id?, text?, name?} into {type, id, name, text}."""
    kind = spec.get("type")
    if kind == "document":
        doc = await db.get(Document, uuid.UUID(str(spec.get("id"))))
        if doc is None or doc.tenant_id != principal.tenant_id:
            raise not_found("Document")
        if doc.status != "ready" or not (doc.text_content or "").strip():
            raise bad_request(f"“{doc.title or doc.original_name}” hasn't been read yet, or has no readable text.")
        return {"type": "document", "id": str(doc.id), "name": doc.title or doc.original_name,
                "text": doc.text_content[:MAX_SOURCE_CHARS], "case_id": str(doc.case_id) if doc.case_id else None}
    if kind == "draft":
        draft = await get_draft_for(db, principal, uuid.UUID(str(spec.get("id"))))
        if not draft.body.strip():
            raise bad_request("That draft is empty.")
        return {"type": "draft", "id": str(draft.id), "name": f"{draft.title} (v{draft.version})",
                "text": draft.body[:MAX_SOURCE_CHARS], "case_id": str(draft.case_id) if draft.case_id else None}
    if kind == "version":
        from app.modules.studio.models import DraftVersion

        v = await db.get(DraftVersion, uuid.UUID(str(spec.get("id"))))
        if v is None:
            raise not_found("Version")
        draft = await get_draft_for(db, principal, v.draft_id)
        return {"type": "version", "id": str(v.id), "name": f"{draft.title} (v{v.version})",
                "text": v.body[:MAX_SOURCE_CHARS], "case_id": str(draft.case_id) if draft.case_id else None}
    if kind == "text":
        text = (spec.get("text") or "").strip()
        if len(text) < 20:
            raise bad_request("Paste a little more text to work with.")
        return {"type": "text", "id": None, "name": clip(spec.get("name") or "Pasted text", 120),
                "text": text[:MAX_SOURCE_CHARS], "case_id": None}
    raise bad_request("Choose a document, a draft or paste some text.")


# ---------------------------------------------------------------- matter facts (for drafting)
async def matter_facts(
    db: AsyncSession, principal: Any, *, case: Case | None, client: User | None
) -> dict[str, Any]:
    """Facts available to fill a draft: {values: {source_key: value}, labels: {source_key: where from},
    context: plain-text summary for the model}."""
    values: dict[str, str] = {}
    labels: dict[str, str] = {}
    today = now_ist().date()
    values["today"], labels["today"] = long_date(today), "Today"
    values["year"], labels["year"] = str(today.year), "This year"

    lawyer = principal.user
    profile = await db.get(LawyerProfile, lawyer.id)
    tenant = await db.get(Tenant, principal.tenant_id) if principal.tenant_id else None
    values["lawyer.name"], labels["lawyer.name"] = display_name(lawyer.full_name, lawyer.role), "Your profile"
    office = (profile.office_address if profile else None) or (tenant.address if tenant else None) or ""
    if office:
        values["lawyer.office"], labels["lawyer.office"] = office, "Your profile"

    if client is not None:
        values["client.name"], labels["client.name"] = client.full_name, "Client record"
        loc = ", ".join(x for x in (client.district, client.state) if x)
        if loc:
            values["client.location"], labels["client.location"] = loc, "Client record"
        if client.district:
            values["client.city"] = values["client.district"] = client.district
            labels["client.city"] = labels["client.district"] = "Client record"

    context_parts: list[str] = []
    if case is not None:
        values["case.title"], labels["case.title"] = case.title, "Case details"
        context_parts.append(memory.case_overview_text(case))
        if case.opposing_party:
            values["case.opposing_party"], labels["case.opposing_party"] = case.opposing_party, "Case details"
        if case.opposing_counsel:
            values["case.opposing_counsel"], labels["case.opposing_counsel"] = case.opposing_counsel, "Case details"
        court = case.court_name or (court_type_label(case.court_type) if case.court_type else "")
        if court:
            values["case.court"], labels["case.court"] = court.upper(), "Case details"
        if case.acts_sections:
            values["case.sections"], labels["case.sections"] = ", ".join(case.acts_sections), "Case details"
        if case.case_number:
            values["case.number"], labels["case.number"] = case.case_number, "Case details"
        docs = (await db.scalars(
            select(Document).where(Document.case_id == case.id, Document.status == "ready")
            .order_by(Document.created_at.desc()).limit(12)
        )).all()
        for d in docs:
            fields = (d.extracted or {}).get("fields") or {}
            name = d.title or d.original_name
            if fields.get("amounts") and "doc.amount" not in values:
                values["doc.amount"], labels["doc.amount"] = f"Rs. {format_inr(int(fields['amounts'][0]))[1:]}/-", name
            if fields.get("fir_numbers") and "doc.fir" not in values:
                values["doc.fir"], labels["doc.fir"] = fields["fir_numbers"][0], name
            if fields.get("police_stations") and "doc.police_station" not in values:
                values["doc.police_station"], labels["doc.police_station"] = fields["police_stations"][0], name
            if fields.get("case_numbers") and "case.number" not in values:
                values["case.number"], labels["case.number"] = fields["case_numbers"][0], name
            if d.summary:
                context_parts.append(f"Document “{name}”: {clip(d.summary, 500)}")
    elif client is not None:
        context_parts.append(f"Client: {client.full_name}" + (f", {values.get('client.location')}" if values.get("client.location") else ""))
    return {"values": values, "labels": labels, "context": clip("\n".join(context_parts), 5000)}


async def resolve_client(db: AsyncSession, principal: Any, case: Case | None, client_id: uuid.UUID | None) -> User | None:
    if case is not None:
        return await db.get(User, case.client_id)
    if client_id is not None:
        from app.modules.engagements.service import require_client_of_tenant

        return await require_client_of_tenant(db, principal.tenant_id, client_id)
    return None


# ---------------------------------------------------------------- templates
def builtin_template_payload(t: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": None, "key": t["key"], "title": t["title"], "category": t["category"],
        "category_label": tpl.TEMPLATE_CATEGORIES.get(t["category"], t["category"]),
        "description": t["description"], "builtin": True, "field_count": len(t["fields"]),
    }


def custom_template_payload(t: DraftTemplate, *, with_body: bool = False) -> dict[str, Any]:
    data = {
        "id": t.id, "key": None, "title": t.title, "category": t.category,
        "category_label": tpl.TEMPLATE_CATEGORIES.get(t.category, "Your templates"),
        "description": t.description, "builtin": False, "field_count": len(t.fields or []),
        "updated_at": t.updated_at,
    }
    if with_body:
        data["body"] = t.body
        data["fields"] = t.fields
    return data


def fields_from_body(body: str, existing: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Field definitions for a practice template: one per {{placeholder}} (known keys keep their metadata)."""
    known = {f["key"]: f for f in (existing or [])}
    builtin_meta: dict[str, dict[str, Any]] = {}
    for t in tpl.TEMPLATES:
        for f in t["fields"]:
            builtin_meta.setdefault(f["key"], f)
    facts, _ = textops.template_slots(body)
    out = []
    for key in facts:
        base = known.get(key) or builtin_meta.get(key) or {}
        out.append({
            "key": key, "label": base.get("label") or textops.label_for(key), "source": base.get("source"),
            "kind": base.get("kind", "text"), "hint": base.get("hint", ""), "default": base.get("default", ""),
            "required": base.get("required", True),
        })
    return out


async def template_spec(
    db: AsyncSession, principal: Any, *, template_key: str | None, template_id: uuid.UUID | None
) -> dict[str, Any] | None:
    if template_key:
        t = tpl.TEMPLATE_BY_KEY.get(template_key)
        if t is None:
            raise not_found("Template")
        return {"key": t["key"], "id": None, "title": t["title"], "category": t["category"], "body": t["body"],
                "fields": t["fields"], "ai": t.get("ai", {})}
    if template_id:
        t = await get_template_for(db, principal, template_id)
        _, parts = textops.template_slots(t.body)
        return {"key": None, "id": t.id, "title": t.title, "category": t.category, "body": t.body,
                "fields": t.fields or fields_from_body(t.body),
                "ai": {p: f"The {p.replace('_', ' ')} section, written from the facts and instructions." for p in parts}}
    return None


# ---------------------------------------------------------------- realtime
async def push(user_ids: list[uuid.UUID | None], event: str, data: dict[str, Any]) -> None:
    targets = [u for u in user_ids if u]
    if not targets:
        return
    try:
        await publish(targets, event, data)
    except Exception:
        log.debug("live update failed", exc_info=True)


def visible_drafts_stmt(principal: Any):
    stmt = select(Draft)
    if principal.is_lawyer:
        return stmt.where(Draft.tenant_id == principal.tenant_id)
    return stmt.where(Draft.client_id == principal.id, Draft.shared_at.is_not(None))


def text_matches(column, q: str):
    from app.core.text import like_escape

    pattern = f"%{like_escape(q)}%"
    return or_(column.ilike(pattern))
