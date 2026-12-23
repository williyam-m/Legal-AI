from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.database import commit
from app.core.deps import DB, ClientUser, CurrentUser, LawyerUser
from app.core.errors import bad_request, forbidden
from app.core.ratelimit import hit
from app.core.realtime import json_default
from app.core.text import clip
from app.modules.india.catalog import LANGUAGES
from app.modules.studio import authorities, consistency, drafting, evidence, library, proof, research, review, signatures
from app.modules.studio import service as studio
from app.modules.studio import templates as tpl
from app.modules.studio import table_export, textops, web_research
from app.modules.studio.models import Draft, DraftTemplate, Playbook

router = APIRouter(tags=["legal work"])
router.include_router(authorities.router)
router.include_router(library.router)
router.include_router(proof.router)
router.include_router(evidence.router)
router.include_router(signatures.router)
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _file(data: bytes, filename: str, mime: str) -> Response:
    return Response(data, media_type=mime, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}",
        "Cache-Control": "private, no-store",
    })


# ================================================================= research
@router.post("/research/web")
async def research_web(body: web_research.WebQuery, principal: LawyerUser, db: DB) -> StreamingResponse:
    await hit(f"research-web:{principal.id}", 15, 300)
    await hit(f"research-web-team:{principal.tenant_id}", 120, 300)
    await commit(db)  # Release the authentication transaction before waiting for external services.
    result = await web_research.search(body)

    async def events():
        yield json.dumps({"type": "sources", **result}) + "\n"
        if result["sources"]:
            summary = await web_research.summarize(body, result["sources"])
            yield json.dumps({"type": "summary", **summary}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"X-Accel-Buffering": "no", "Cache-Control": "private, no-store"})


class ResearchAsk(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    case_id: uuid.UUID | None = None
    scope: Literal["all", "law", "matter"] = "all"
    history: list[tuple[Literal["user", "assistant"], str]] = Field(default_factory=list, max_length=12)
    language: str | None = Field(default=None, max_length=8)
    jurisdiction: str | None = Field(default=None, max_length=64)


@router.post("/research/ask")
async def research_ask(body: ResearchAsk, principal: LawyerUser, db: DB) -> StreamingResponse:
    await hit(f"research:{principal.id}", 40, 300)
    language = body.language if body.language in LANGUAGES else (principal.user.preferred_language or "en")
    sources, gen = await research.ask(
        db, principal, body.question.strip(), case_id=body.case_id, scope=body.scope, history=list(body.history),
        language=language, jurisdiction=(body.jurisdiction or "").strip() or None,
    )

    async def _ndjson():
        yield json.dumps({"type": "sources", "sources": sources}, default=json_default) + "\n"
        async for piece in gen:
            yield json.dumps({"type": "delta", "text": piece}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(_ndjson(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})


# ================================================================= templates
class TemplateBody(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    category: Literal["notice", "agreement", "petition", "affidavit", "opinion", "custom"] = "custom"
    description: str = Field(default="", max_length=1000)
    body: str = Field(min_length=20, max_length=60_000)


class TemplateFromDocument(BaseModel):
    document_id: uuid.UUID
    title: str | None = Field(default=None, max_length=200)
    category: Literal["notice", "agreement", "petition", "affidavit", "opinion", "custom"] = "custom"


@router.get("/drafting/templates")
async def templates(principal: LawyerUser, db: DB) -> dict:
    custom = (await db.scalars(
        select(DraftTemplate).where(DraftTemplate.tenant_id == principal.tenant_id).order_by(DraftTemplate.title)
    )).all()
    return {
        "categories": [{"key": k, "label": v} for k, v in tpl.TEMPLATE_CATEGORIES.items()],
        "builtin": [studio.builtin_template_payload(t) for t in tpl.TEMPLATES],
        "custom": [studio.custom_template_payload(t) for t in custom],
        "freeform_kinds": [{"key": k, "label": v} for k, v in tpl.FREEFORM_KINDS.items()],
        "languages": [{"code": k, "label": v} for k, v in LANGUAGES.items()],
    }


@router.get("/drafting/templates/{key}")
async def builtin_template(key: str, principal: LawyerUser) -> dict:
    t = tpl.TEMPLATE_BY_KEY.get(key)
    if t is None:
        raise bad_request("Unknown template.")
    return {**studio.builtin_template_payload(t), "body": t["body"], "fields": t["fields"]}


@router.post("/drafting/custom-templates", status_code=201)
async def create_template(body: TemplateBody, principal: LawyerUser, db: DB) -> dict:
    t = DraftTemplate(tenant_id=principal.tenant_id, created_by=principal.id, title=body.title.strip(),
                      category=body.category, description=body.description.strip(), body=body.body,
                      fields=studio.fields_from_body(body.body))
    db.add(t)
    await commit(db)
    return studio.custom_template_payload(t, with_body=True)


@router.post("/drafting/custom-templates/from-document", status_code=201)
async def template_from_document(body: TemplateFromDocument, principal: LawyerUser, db: DB) -> dict:
    src = await studio.load_source(db, principal, {"type": "document", "id": str(body.document_id)})
    t = DraftTemplate(tenant_id=principal.tenant_id, created_by=principal.id,
                      title=clip((body.title or src["name"]).strip(), 200), category=body.category,
                      description="Created from an uploaded precedent.", body=src["text"][:60_000], fields=[])
    t.fields = studio.fields_from_body(t.body)
    db.add(t)
    await commit(db)
    return studio.custom_template_payload(t, with_body=True)


@router.get("/drafting/custom-templates/{template_id}")
async def get_template(template_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    return studio.custom_template_payload(await studio.get_template_for(db, principal, template_id), with_body=True)


@router.put("/drafting/custom-templates/{template_id}")
async def update_template(template_id: uuid.UUID, body: TemplateBody, principal: LawyerUser, db: DB) -> dict:
    t = await studio.get_template_for(db, principal, template_id)
    t.title, t.category, t.description, t.body = body.title.strip(), body.category, body.description.strip(), body.body
    t.fields = studio.fields_from_body(body.body, t.fields)
    await commit(db)
    return studio.custom_template_payload(t, with_body=True)


@router.delete("/drafting/custom-templates/{template_id}", status_code=204)
async def delete_template(template_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    t = await studio.get_template_for(db, principal, template_id)
    await db.delete(t)
    await commit(db)
    return Response(status_code=204)


# ================================================================= drafts
class DraftPrepare(BaseModel):
    template_key: str | None = Field(default=None, max_length=64)
    template_id: uuid.UUID | None = None
    kind: str | None = Field(default=None, max_length=32)
    case_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None
    instructions: str = Field(default="", max_length=6000)


class DraftCreate(DraftPrepare):
    title: str | None = Field(default=None, max_length=200)
    answers: dict[str, str] = Field(default_factory=dict, max_length=60)
    language: str = Field(default="en", max_length=8)


class DraftUpdate(BaseModel):
    body: str = Field(max_length=200_000)
    title: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=240)


class Refine(BaseModel):
    passage: str = Field(min_length=2, max_length=8000)
    instruction: str = Field(min_length=2, max_length=600)


class Share(BaseModel):
    request_signature: bool = False
    version: int | None = Field(default=None, gt=0)
    message: str | None = Field(default=None, max_length=1000)


class Respond(BaseModel):
    version: int | None = Field(default=None, gt=0)
    decision: Literal["approve", "changes"]
    comment: str | None = Field(default=None, max_length=4000)


class Finalize(BaseModel):
    save_to_documents: bool = True


class Restore(BaseModel):
    version_id: uuid.UUID


@router.post("/drafts/prepare")
async def prepare_draft(body: DraftPrepare, principal: LawyerUser, db: DB) -> dict:
    await hit(f"draft-prep:{principal.id}", 40, 300)
    return await drafting.prepare(
        db, principal, template_key=body.template_key, template_id=body.template_id, kind=body.kind,
        case_id=body.case_id, client_id=body.client_id, instructions=body.instructions,
    )


@router.post("/drafts", status_code=201)
async def create_draft(body: DraftCreate, principal: LawyerUser, db: DB) -> dict:
    await hit(f"draft:{principal.id}", 30, 600)
    draft = await drafting.create(
        db, principal, title=body.title, template_key=body.template_key, template_id=body.template_id,
        kind=body.kind, case_id=body.case_id, client_id=body.client_id, instructions=body.instructions,
        answers=body.answers, language=body.language,
    )
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.get("/drafts")
async def list_drafts(
    principal: CurrentUser, db: DB, case_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, max_length=24), q: str | None = Query(default=None, max_length=100),
) -> list[dict]:
    return await drafting.list_drafts(db, principal, case_id=case_id, status=status, q=(q or "").strip() or None)


@router.get("/drafts/{draft_id}")
async def get_draft(draft_id: uuid.UUID, principal: CurrentUser, db: DB) -> dict:
    return await drafting.detail(db, principal, await studio.get_draft_for(db, principal, draft_id))


@router.patch("/drafts/{draft_id}")
async def update_draft(draft_id: uuid.UUID, body: DraftUpdate, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    await drafting.save_body(db, principal, draft, body.body, body.note, title=body.title)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.delete("/drafts/{draft_id}", status_code=204)
async def delete_draft(draft_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    from app.modules.memory import service as memory

    await memory.delete_source(db, "draft", draft.id)
    await db.delete(draft)
    await commit(db)
    return Response(status_code=204)


@router.post("/drafts/{draft_id}/retry")
async def retry_draft(draft_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    await drafting.retry(db, principal, draft)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.post("/drafts/{draft_id}/refine")
async def refine_draft(draft_id: uuid.UUID, body: Refine, principal: LawyerUser, db: DB) -> dict:
    await hit(f"refine:{principal.id}", 40, 300)
    draft = await studio.get_draft_for(db, principal, draft_id)
    return await drafting.refine(principal, draft, body.passage, body.instruction)


@router.get("/drafts/{draft_id}/versions/{version_id}")
async def draft_version(draft_id: uuid.UUID, version_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id)
    v = await drafting.get_version(db, draft, version_id)
    return {"id": v.id, "version": v.version, "note": v.note, "body": v.body, "created_at": v.created_at}


@router.post("/drafts/{draft_id}/restore")
async def restore_draft(draft_id: uuid.UUID, body: Restore, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    await drafting.restore(db, principal, draft, body.version_id)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.post("/drafts/{draft_id}/share")
async def share_draft(draft_id: uuid.UUID, body: Share, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    await signatures.check_share(db, draft, body.version, body.request_signature)
    await drafting.share(db, principal, draft, body.message)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.post("/drafts/{draft_id}/respond")
async def respond_draft(draft_id: uuid.UUID, body: Respond, principal: ClientUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    if body.version is not None and draft.version != body.version:
        raise bad_request("The shared version has changed. Refresh and review it again.")
    if draft.signature_requested and body.decision == "approve":
        raise bad_request("This version requires a signature.")
    await drafting.respond(db, principal, draft, body.decision, body.comment)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.post("/drafts/{draft_id}/finalize")
async def finalize_draft(draft_id: uuid.UUID, body: Finalize, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    await drafting.finalize(db, principal, draft, save_to_documents=body.save_to_documents)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.post("/drafts/{draft_id}/save-document")
async def save_draft_document(draft_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    draft = await studio.get_draft_for(db, principal, draft_id, lock=True)
    await drafting.save_document(db, principal, draft)
    await commit(db)
    return await drafting.detail(db, principal, draft)


@router.get("/drafts/{draft_id}/export")
async def export_draft(draft_id: uuid.UUID, principal: CurrentUser, db: DB,
                       version_id: uuid.UUID | None = None) -> Response:
    draft = await studio.get_draft_for(db, principal, draft_id)
    body, version = draft.body, draft.version
    if version_id is not None:
        if not principal.is_lawyer:
            raise forbidden()
        v = await drafting.get_version(db, draft, version_id)
        body, version = v.body, v.version
    if not body.strip():
        raise bad_request("The draft is empty.")
    safe = re.sub(r"[^\w\- ]+", "", draft.title).strip()[:80] or "Draft"
    return _file(textops.build_docx(body, title=draft.title), f"{safe} v{version}.docx", DOCX)


# ================================================================= review: playbooks
class Rule(BaseModel):
    id: str | None = Field(default=None, max_length=48)
    topic: str = Field(min_length=2, max_length=120)
    position: str = Field(min_length=5, max_length=1500)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    risk: Literal["high", "medium", "low"] = "medium"
    required: bool = True
    preferred: str = Field(default="", max_length=3000)


class PlaybookBody(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=1000)
    doc_kind: str = Field(default="agreement", max_length=48)
    rules: list[Rule] = Field(min_length=1, max_length=review.MAX_RULES)


def _playbook_payload(p: Playbook | dict[str, Any]) -> dict[str, Any]:
    if isinstance(p, dict):
        return {"id": None, "key": p["key"], "name": p["name"], "description": p["description"],
                "doc_kind": p["doc_kind"], "rules": p["rules"], "builtin": True}
    return {"id": p.id, "key": None, "name": p.name, "description": p.description, "doc_kind": p.doc_kind,
            "rules": p.rules, "builtin": False, "updated_at": p.updated_at}


def _clean_rules(rules: list[Rule]) -> list[dict[str, Any]]:
    out = []
    for i, r in enumerate(rules):
        data = r.model_dump()
        data["id"] = data["id"] or f"r{i + 1}"
        data["keywords"] = [k.strip().lower() for k in data["keywords"] if k.strip()][:20]
        if not data["keywords"]:
            data["keywords"] = [w for w in re.findall(r"[a-z]{4,}", data["topic"].lower())][:4]
        out.append(data)
    return out


@router.get("/review/presets")
async def review_presets(principal: LawyerUser, db: DB) -> dict:
    custom = (await db.scalars(select(Playbook).where(Playbook.tenant_id == principal.tenant_id)
                               .order_by(Playbook.name))).all()
    return {
        "playbooks": [_playbook_payload(p) for p in tpl.PLAYBOOKS] + [_playbook_payload(p) for p in custom],
        "table_presets": tpl.TABLE_PRESETS,
        "languages": [{"code": k, "label": v} for k, v in LANGUAGES.items()],
        "kinds": [{"key": k, "label": v} for k, v in review.KINDS.items()],
    }


@router.post("/review/playbooks", status_code=201)
async def create_playbook(body: PlaybookBody, principal: LawyerUser, db: DB) -> dict:
    p = Playbook(tenant_id=principal.tenant_id, created_by=principal.id, name=body.name.strip(),
                 description=body.description.strip(), doc_kind=body.doc_kind, rules=_clean_rules(body.rules))
    db.add(p)
    await commit(db)
    return _playbook_payload(p)


@router.put("/review/playbooks/{playbook_id}")
async def update_playbook(playbook_id: uuid.UUID, body: PlaybookBody, principal: LawyerUser, db: DB) -> dict:
    p = await studio.get_playbook_for(db, principal, playbook_id)
    p.name, p.description, p.doc_kind, p.rules = body.name.strip(), body.description.strip(), body.doc_kind, \
        _clean_rules(body.rules)
    await commit(db)
    return _playbook_payload(p)


@router.delete("/review/playbooks/{playbook_id}", status_code=204)
async def delete_playbook(playbook_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    p = await studio.get_playbook_for(db, principal, playbook_id)
    await db.delete(p)
    await commit(db)
    return Response(status_code=204)


# ================================================================= analyses
class Source(BaseModel):
    type: Literal["document", "draft", "version", "text"]
    id: uuid.UUID | None = None
    text: str | None = Field(default=None, max_length=200_000)
    name: str | None = Field(default=None, max_length=200)


class ConsistencyRequest(BaseModel):
    sources: list[Source] = Field(min_length=1, max_length=5)


@router.post("/review/consistency")
async def consistency_check(body: ConsistencyRequest, principal: LawyerUser, db: DB, download: bool = False):
    await hit(f"agreement-check:{principal.id}", 20, 300)
    if any(s.type != "text" and not s.id for s in body.sources):
        raise bad_request("Select a source for each document.")
    sources = [await studio.load_source(db, principal, s.model_dump(mode="json")) for s in body.sources]
    await commit(db)
    report = await asyncio.to_thread(consistency.inspect, sources, studio.MAX_SOURCE_CHARS)
    if download:
        return _file(await asyncio.to_thread(consistency.export, report), "consistency-review.docx", DOCX)
    return report


@router.post("/research/check")
async def check_citations(source: Source, principal: LawyerUser, db: DB, download: bool = False):
    if source.type != "text" and not source.id:
        raise bad_request("Select a source.")
    src = await studio.load_source(db, principal, source.model_dump(mode="json"))
    rows = await authorities.check(db, principal, src["text"])
    report = authorities.citation_report(src, rows)
    if not download:
        return report
    return _file(authorities.export_report(report), "citation-review.docx", DOCX)


class AnalysisCreate(BaseModel):
    kind: Literal["review", "table", "compare", "translate", "chronology", "citations"]
    title: str | None = Field(default=None, max_length=240)
    case_id: uuid.UUID | None = None
    sources: list[Source] = Field(default_factory=list, max_length=review.MAX_TABLE_DOCS)
    playbook_key: str | None = Field(default=None, max_length=64)
    playbook_id: uuid.UUID | None = None
    columns: list[str] = Field(default_factory=list, max_length=review.MAX_TABLE_COLUMNS)
    preset: str | None = Field(default=None, max_length=32)
    target_language: str | None = Field(default=None, max_length=8)


class FindingState(BaseModel):
    state: Literal["open", "accepted", "resolved", "dismissed"]


class ApplyFinding(BaseModel):
    text: str | None = Field(default=None, max_length=6000)


class TranslationToDraft(BaseModel):
    title: str | None = Field(default=None, max_length=200)


@router.post("/analyses", status_code=201)
async def create_analysis(body: AnalysisCreate, principal: LawyerUser, db: DB) -> dict:
    await hit(f"analysis:{principal.id}", 30, 600)
    params = {k: v for k, v in {
        "playbook_key": body.playbook_key, "playbook_id": str(body.playbook_id) if body.playbook_id else None,
        "columns": body.columns, "preset": body.preset, "target_language": body.target_language,
    }.items() if v}
    a = await review.create(db, principal, kind=body.kind, title=body.title, case_id=body.case_id,
                            sources=[s.model_dump(mode="json") for s in body.sources], params=params)
    await commit(db)
    return review.serialize(a, full=True)


@router.get("/analyses")
async def list_analyses(principal: LawyerUser, db: DB, kind: str | None = Query(default=None, max_length=16),
                        case_id: uuid.UUID | None = None) -> list[dict]:
    return await review.list_analyses(db, principal, kind=kind, case_id=case_id)


@router.get("/analyses/{analysis_id}")
async def get_analysis(analysis_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    from app.modules.cases.models import Case

    title = await db.scalar(select(Case.title).where(Case.id == a.case_id)) if a.case_id else None
    return review.serialize(a, full=True, case_title=title)


@router.delete("/analyses/{analysis_id}", status_code=204)
async def delete_analysis(analysis_id: uuid.UUID, principal: LawyerUser, db: DB) -> Response:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    await db.delete(a)
    await commit(db)
    return Response(status_code=204)


@router.post("/analyses/{analysis_id}/rerun")
async def rerun_analysis(analysis_id: uuid.UUID, principal: LawyerUser, db: DB) -> dict:
    await hit(f"analysis:{principal.id}", 30, 600)
    a = await studio.get_analysis_for(db, principal, analysis_id)
    await review.rerun(db, a)
    await commit(db)
    return review.serialize(a, full=True)


@router.post("/analyses/{analysis_id}/findings/{index}")
async def set_finding(analysis_id: uuid.UUID, index: int, body: FindingState, principal: LawyerUser, db: DB) -> dict:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    finding = await review.set_finding_state(a, index, body.state)
    await commit(db)
    return finding


@router.post("/analyses/{analysis_id}/findings/{index}/apply")
async def apply_finding(analysis_id: uuid.UUID, index: int, body: ApplyFinding, principal: LawyerUser, db: DB) -> dict:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    result = await review.apply_suggestion(db, principal, a, index, body.text)
    await commit(db)
    return result


@router.post("/analyses/{analysis_id}/to-draft", status_code=201)
async def translation_to_draft(analysis_id: uuid.UUID, body: TranslationToDraft, principal: LawyerUser, db: DB) -> dict:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    if a.kind != "translate" or a.status != "ready":
        raise bad_request("Only a finished translation can be saved as a draft.")
    r = a.result or {}
    draft = Draft(
        tenant_id=principal.tenant_id, case_id=a.case_id, created_by=principal.id,
        client_id=None, title=clip(body.title or a.title, 200), kind="other",
        instructions="", answers={}, language=r.get("target_language", "en"), status="draft", version=0,
        body="\n\n".join(p["translation"] for p in r.get("pairs") or []),
    )
    if a.case_id:
        from app.modules.cases.models import Case

        draft.client_id = await db.scalar(select(Case.client_id).where(Case.id == a.case_id))
    db.add(draft)
    await db.flush()
    await drafting._new_version(db, draft, "Saved from a translation", principal.id)
    await commit(db)
    return await drafting.detail(db, principal, draft)


class WorkbookRequest(BaseModel):
    rows: list[int] = Field(min_length=1, max_length=review.MAX_TABLE_DOCS)
    completed_at: datetime


@router.post("/analyses/{analysis_id}/workbook")
async def export_workbook(analysis_id: uuid.UUID, body: WorkbookRequest, principal: LawyerUser, db: DB) -> Response:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    if a.kind != "table" or a.status != "ready" or a.completed_at != body.completed_at:
        raise bad_request("Refresh the completed table before exporting.")
    data = await asyncio.to_thread(table_export.workbook, a.result, body.rows)
    return _file(data, "table-review.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/analyses/{analysis_id}/export")
async def export_analysis(analysis_id: uuid.UUID, principal: LawyerUser, db: DB,
                          evidence: bool = False, tracked: bool = False) -> Response:
    a = await studio.get_analysis_for(db, principal, analysis_id)
    if a.status != "ready":
        raise bad_request("This isn't ready yet.")
    if tracked:
        if a.kind != "compare" or len(a.inputs or []) != 2:
            raise bad_request("Choose a version comparison.")
        original, revised = (source["text"] for source in a.inputs)
        if max(len(original), len(revised)) >= studio.MAX_SOURCE_CHARS:
            raise bad_request("A source may be truncated. Compare shorter sections for tracked changes.")
        try:
            data = await asyncio.to_thread(textops.tracked_docx, original, revised)
        except ValueError:
            raise bad_request("Check both sources for unsupported control characters.") from None
        return _file(data, "tracked-comparison.docx", DOCX)
    data, filename, mime = review.export(a, evidence=evidence)
    return _file(data, filename, mime)
