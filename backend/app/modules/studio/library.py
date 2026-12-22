"""Follow published topics, compare jurisdictions and navigate references within a practice library."""
import asyncio
import uuid

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import String, Uuid, column, func, select, values
from sqlalchemy.orm import defer

from app.core.database import commit
from app.core.deps import DB, LawyerUser
from app.core.errors import bad_request, not_found
from app.core.ratelimit import hit
from app.modules.auth.models import User
from app.modules.notifications.service import notify
from app.modules.studio import authorities as law
from app.modules.studio.models import Authority, LibraryTopic
from app.modules.studio.textops import build_report_docx
from app.modules.tenants.models import TenantMember

router = APIRouter(prefix="/library", tags=["authority library"])


class Topic(BaseModel):
    model_config = {"str_strip_whitespace": True, "extra": "forbid"}
    query: str = Field(min_length=2, max_length=150)

    @field_validator("query")
    @classmethod
    def validate_query(cls, query):
        if len(law.key(query)) < 2 or not query.isprintable():
            raise ValueError("Enter at least two searchable characters.")
        return query


class Survey(Topic):
    jurisdictions: list[str] = Field(min_length=2, max_length=5)

    @field_validator("jurisdictions")
    @classmethod
    def distinct(cls, rows):
        if len(set(v.casefold() for v in rows)) < len(rows) or any(
                not 1 <= len(v) <= 100 or not v.isprintable() for v in rows):
            raise ValueError("Enter two to five distinct jurisdiction names.")
        return rows


def own(principal):
    return select(LibraryTopic).where(
        LibraryTopic.user_id == principal.id, LibraryTopic.tenant_id == principal.tenant_id)


@router.get("/topics")
async def topics(principal: LawyerUser, db: DB):
    rows = (await db.scalars(own(principal).order_by(LibraryTopic.created_at.desc()))).all()
    return [{"id": row.id, "query": row.query} for row in rows]


@router.post("/topics", status_code=201)
async def follow(body: Topic, principal: LawyerUser, db: DB):
    await db.scalar(select(User.id).where(User.id == principal.id).with_for_update())
    saved = await topics(principal, db)
    if len(saved) >= 20:
        raise bad_request("Remove a saved topic before adding another.")
    if any(law.key(r["query"] or "") == law.key(body.query) for r in saved):
        raise bad_request("You already follow this topic.")
    row = LibraryTopic(tenant_id=principal.tenant_id, user_id=principal.id, query=body.query)
    db.add(row)
    await commit(db)
    return {"id": row.id, "query": row.query}


@router.delete("/topics/{topic_id}", status_code=204)
async def unfollow(topic_id: uuid.UUID, principal: LawyerUser, db: DB):
    topic = await db.scalar(own(principal).where(LibraryTopic.id == topic_id).with_for_update())
    if not topic:
        raise not_found("Topic")
    await db.delete(topic)
    await commit(db)


async def notify_followers(db, tenant_id, ids):
    # Recheck membership at delivery. Keep search terms out of notification text.
    topics_query = select(LibraryTopic).join(TenantMember, (
        (TenantMember.tenant_id == LibraryTopic.tenant_id) &
        (TenantMember.user_id == LibraryTopic.user_id))).where(LibraryTopic.tenant_id == tenant_id)
    saved = [(r.user_id, law.key(r.query)) for r in await db.scalars(topics_query) if r.query]
    vector = func.to_tsvector(law._CONFIG, Authority.title + law._SPACE + Authority.citation + law._SPACE + Authority.body)
    seen = set()
    for start in range(0, len(saved), 100):
        batch = values(column("user_id", Uuid), column("term", String), name="topics").data(saved[start:start + 100])
        matched = select(batch.c.user_id, Authority.id).select_from(batch).join(
            Authority, vector.bool_op("@@")(func.plainto_tsquery(law._CONFIG, batch.c.term)) |
            (Authority.lookup_key == batch.c.term)).where(Authority.tenant_id == tenant_id, Authority.id.in_(ids))
        for user_id, item_id in await db.execute(matched):
            if user_id not in seen:
                await notify(db, user_id, kind="library.match", title="New publication matching your saved topics",
                             body="Open the source and review its publication date and status.",
                             link=f"/lawyer/authorities?id={item_id}", tenant_id=tenant_id)
                seen.add(user_id)


@router.get("/{item_id}/references")
async def linked(item_id: uuid.UUID, principal: LawyerUser, db: DB):
    await hit(f"related:{principal.id}", 40, 300)
    source = await law.read_source(item_id, principal, db)
    keys = set()
    for match in law._CITATION.finditer(source["body"]):
        keys.add(law.key(match.group("custom") or match[0]))
        if len(keys) > 200:
            break
    base = select(Authority).where(Authority.tenant_id == principal.tenant_id, Authority.id != item_id)
    outgoing = (await db.scalars(base.where(Authority.lookup_key.in_(sorted(keys)[:200])).options(
        defer(Authority.body)).order_by(Authority.as_of.desc(), Authority.id).limit(26))).all() if keys else []
    # Only show mentions containing the complete reference. A mention alone says nothing about treatment.
    term = law.key(source["citation"])
    vector = func.to_tsvector(law._CONFIG, Authority.title + law._SPACE + Authority.citation + law._SPACE + Authority.body)
    candidates = base.where(vector.bool_op("@@")(func.plainto_tsquery(law._CONFIG, term))).order_by(
        Authority.as_of.desc(), Authority.id).limit(51)
    incoming, count = [], 0
    stream = await db.stream_scalars(candidates.execution_options(yield_per=3))
    try:
        async for row in stream:
            count += 1
            if count > 50 or len(incoming) > 25:
                break
            normalized = await asyncio.to_thread(law.key, row.body)
            if f" {term} " in f" {normalized} ":
                incoming.append(law.metadata(row))
    finally:
        await stream.close()
    return {"outgoing": [law.metadata(r) for r in outgoing[:25]], "incoming": incoming[:25],
            "limited": len(keys) > 200 or len(outgoing) > 25 or len(incoming) > 25 or count > 50}


@router.post("/compare")
async def compare(body: Survey, principal: LawyerUser, db: DB, download: bool = False):
    await hit(f"survey:{principal.id}", 20, 300)
    groups = []
    for area in body.jurisdictions:
        rows = await law.lookup(db, principal.tenant_id, body.query, jurisdiction=area, exact_region=True,
                                full_text=True, limit=4)
        groups.append({"region": area, "more": len(rows) > 3, "items": [
            {**law.metadata(row), "excerpt": law.passage(row.body, body.query, size=650)} for row in rows[:3]
        ]})
    if not download:
        return groups
    sections = [("Query", [body.query, "Up to three matching practice publications per jurisdiction. "
                          "Review full sources, dates and current status before relying on extracts."])]
    for group in groups:
        lines = []
        for item in group["items"]:
            lines.extend([f"{item['citation']} · {item['title']} · {item['as_of']} · {item['status']}",
                          item["excerpt"], item["source_url"]])
        sections.append((group["region"], lines or ["No matching practice publication."]))
    return Response(build_report_docx("Jurisdiction comparison", sections),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": 'attachment; filename="comparison.docx"',
                             "Cache-Control": "private, no-store"})
