"""Legal knowledge base: plain-language guides, hybrid retrieval and grounded answers (RAG)."""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import embeddings, llm
from app.ai.chunking import split_markdown_sections
from app.core.text import clip, like_escape
from app.modules.india.catalog import LAW_TRANSITIONS, LANGUAGES
from app.modules.knowledge.content import ARTICLES, CATEGORIES
from app.modules.knowledge.models import KnowledgeArticle, KnowledgeChunk

log = logging.getLogger(__name__)

_WORD_RE = re.compile(r"[A-Za-z0-9]{2,}")
_RRF_K = 60
_SECTION_RE = re.compile(r"\b(IPC|CrPC|Cr\.P\.C|Evidence Act)\s*(?:section\s*)?(\d{1,3}[A-Z]?)", re.I)

DISCLAIMER = "This is general legal information, not advice for your specific case. Please consult your lawyer."

ANSWER_PROMPT = (
    "You are a careful legal information assistant for people in India. Answer the question using ONLY the "
    "reference notes provided. Explain simply, in short paragraphs or bullet points, in {language}. "
    "Mention the relevant law or section when the notes contain it. Use the new criminal laws (BNS, BNSS, BSA) "
    "for events after 1 July 2024 and note older IPC/CrPC numbers where helpful. If the notes do not answer the "
    "question, say you are not sure and suggest speaking to a lawyer. Never invent sections, case names, numbers "
    "or deadlines. Do not give advice that depends on facts you don't have. Keep it under {words} words. "
    "In an emergency, tell the person to call 112."
)


# ---------------------------------------------------------------- seeding
def _hash(article: dict[str, Any]) -> str:
    raw = "|".join([article["title"], article["summary"], article["body"], ",".join(article["tags"])])
    return hashlib.sha256(raw.encode()).hexdigest()


async def seed(db: AsyncSession) -> dict[str, int]:
    """Insert or refresh the built-in guides. Unchanged guides are skipped."""
    created = updated = 0
    existing = {a.slug: a for a in (await db.scalars(select(KnowledgeArticle))).all()}
    for spec in ARTICLES:
        digest = _hash(spec)
        article = existing.get(spec["slug"])
        if article is not None and article.content_hash == digest:
            continue
        body = spec["body"].strip()
        words = len(body.split())
        if article is None:
            article = KnowledgeArticle(slug=spec["slug"], body_md=body)
            db.add(article)
            created += 1
        else:
            updated += 1
        article.title = spec["title"]
        article.category = spec["category"]
        article.summary = spec["summary"]
        article.body_md = body
        article.tags = spec["tags"]
        article.practice_areas = spec["practice_areas"]
        article.reading_minutes = max(2, round(words / 200))
        article.content_hash = digest
        await db.flush()
        await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.article_id == article.id))
        sections = split_markdown_sections(body)
        vectors = await embeddings.embed([f"{spec['title']} - {h}\n{c}" for h, c in sections])
        for i, (heading, content) in enumerate(sections):
            db.add(KnowledgeChunk(
                article_id=article.id, chunk_index=i, heading=clip(f"{spec['title']} - {heading}" if heading else spec["title"], 240),
                content=content, embedding=vectors[i] if vectors else None,
            ))
        await db.flush()
    return {"created": created, "updated": updated, "total": len(ARTICLES)}


async def backfill_embeddings(db: AsyncSession, batch: int = 64) -> int:
    if not embeddings.available():
        return 0
    chunks = (await db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.embedding.is_(None)).limit(batch))).all()
    if not chunks:
        return 0
    vectors = await embeddings.embed([f"{c.heading}\n{c.content}" for c in chunks])
    if not vectors:
        return 0
    for c, v in zip(chunks, vectors):
        c.embedding = v
    return len(chunks)


# ---------------------------------------------------------------- browsing
def article_card(a: KnowledgeArticle) -> dict[str, Any]:
    return {
        "slug": a.slug, "title": a.title, "category": a.category, "category_label": CATEGORIES.get(a.category, a.category),
        "summary": a.summary, "tags": a.tags, "practice_areas": a.practice_areas, "reading_minutes": a.reading_minutes,
    }


async def list_articles(
    db: AsyncSession, *, category: str | None = None, practice_area: str | None = None, q: str | None = None
) -> dict[str, Any]:
    stmt = select(KnowledgeArticle)
    if category:
        stmt = stmt.where(KnowledgeArticle.category == category)
    if practice_area:
        stmt = stmt.where(KnowledgeArticle.practice_areas.contains([practice_area]))
    if q:
        pattern = f"%{like_escape(q)}%"
        stmt = stmt.where(or_(
            KnowledgeArticle.title.ilike(pattern), KnowledgeArticle.summary.ilike(pattern),
            func.array_to_string(KnowledgeArticle.tags, " ").ilike(pattern), KnowledgeArticle.body_md.ilike(pattern),
        ))
    rows = (await db.scalars(stmt.order_by(KnowledgeArticle.category, KnowledgeArticle.title))).all()
    return {
        "categories": [{"key": k, "label": v} for k, v in CATEGORIES.items()],
        "items": [article_card(a) for a in rows],
    }


async def get_article(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    a = await db.scalar(select(KnowledgeArticle).where(KnowledgeArticle.slug == slug))
    if a is None:
        return None
    related = (await db.scalars(
        select(KnowledgeArticle).where(KnowledgeArticle.category == a.category, KnowledgeArticle.id != a.id)
        .order_by(KnowledgeArticle.title).limit(4)
    )).all()
    return {**article_card(a), "body": a.body_md, "updated_at": a.updated_at, "related": [article_card(r) for r in related]}


# ---------------------------------------------------------------- retrieval
def _keywords(query: str) -> str | None:
    words = list(dict.fromkeys(w.lower() for w in _WORD_RE.findall(query or "")))[:12]
    return " | ".join(words) if words else None


def law_hints(query: str) -> list[dict[str, str]]:
    """Old IPC/CrPC/Evidence Act section numbers mentioned in the query -> new law equivalents."""
    hits = []
    for act, number in _SECTION_RE.findall(query or ""):
        act_key = {"crpc": "CrPC", "cr.p.c": "CrPC", "ipc": "IPC"}.get(act.lower().replace(" ", ""), "Evidence Act")
        needle = f"{act_key} {number.upper()}"
        for row in LAW_TRANSITIONS:
            olds = [o.strip() for o in row["old"].replace("/", " / ").split("/")]
            if any(o.strip() == needle or o.strip().endswith(" " + number.upper()) and o.startswith(act_key) for o in olds):
                if row not in hits:
                    hits.append(row)
    return hits[:4]


async def search(db: AsyncSession, query: str, limit: int = 5) -> list[dict[str, Any]]:
    scores: dict[uuid.UUID, float] = {}
    found: dict[uuid.UUID, tuple[KnowledgeChunk, KnowledgeArticle]] = {}

    def _fuse(rows) -> None:
        for rank, (chunk, article) in enumerate(rows):
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (_RRF_K + rank)
            found[chunk.id] = (chunk, article)

    base = select(KnowledgeChunk, KnowledgeArticle).join(KnowledgeArticle, KnowledgeArticle.id == KnowledgeChunk.article_id)
    vector = await embeddings.embed_one(query) if (query or "").strip() else None
    if vector is not None:
        _fuse((await db.execute(
            base.where(KnowledgeChunk.embedding.is_not(None))
            .order_by(KnowledgeChunk.embedding.cosine_distance(vector)).limit(limit * 3)
        )).all())
    kw = _keywords(query)
    if kw:
        tsq = func.to_tsquery("english", kw)
        _fuse((await db.execute(
            base.where(KnowledgeChunk.tsv.bool_op("@@")(tsq))
            .order_by(func.ts_rank(KnowledgeChunk.tsv, tsq).desc()).limit(limit * 3)
        )).all())
    ranked = sorted(found.values(), key=lambda pair: scores[pair[0].id], reverse=True)[:limit]
    return [
        {
            "chunk_id": c.id, "heading": c.heading, "content": c.content, "slug": a.slug, "title": a.title,
            "category": a.category, "score": round(scores[c.id], 5),
        }
        for c, a in ranked
    ]


def sources_payload(hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    out, seen = [], set()
    for h in hits:
        if h["slug"] in seen:
            continue
        seen.add(h["slug"])
        out.append({"slug": h["slug"], "title": h["title"]})
    return out[:4]


def render_notes(hits: list[dict[str, Any]], hints: list[dict[str, str]], limit_chars: int = 5000) -> str:
    parts, used = [], 0
    for h in hints:
        parts.append(f"[Law change] {h['old']} is now {h['new']} ({h['topic']}).")
    for h in hits:
        piece = f"[{h['heading']}]\n{h['content']}"
        if used + len(piece) > limit_chars:
            break
        parts.append(piece)
        used += len(piece)
    return "\n\n".join(parts)


def fallback_answer(hits: list[dict[str, Any]], hints: list[dict[str, str]]) -> str:
    if not hits and not hints:
        return (
            "I couldn't find a guide that answers this. Please speak to a lawyer - you can find one near you in the "
            "directory. In an emergency, call 112. Free legal aid is available on 15100."
        )
    lines = []
    for h in hints:
        lines.append(f"{h['old']} is now {h['new']} ({h['topic']}).")
    if hits:
        top = hits[0]
        lines.append(clip(re.sub(r"\*\*", "", top["content"]), 700))
    return "\n\n".join(lines)


async def answer_stream(
    db: AsyncSession,
    question: str,
    *,
    language: str = "en",
    extra_context: str = "",
    max_words: int = 220,
    history: list[tuple[str, str]] | None = None,
) -> tuple[list[dict[str, str]], AsyncIterator[str]]:
    """Returns (sources, text stream). Falls back to an extractive answer if the model is unavailable."""
    hits = await search(db, question, limit=5)
    hints = law_hints(question)
    notes = render_notes(hits, hints)
    if extra_context:
        notes = f"{extra_context}\n\n{notes}"
    lang_name = LANGUAGES.get(language, "English")
    messages: list[tuple[str, str]] = [("system", ANSWER_PROMPT.format(language=lang_name, words=max_words))]
    for role, said in (history or [])[-6:]:
        messages.append(("human" if role == "user" else "ai", clip(said, 800)))
    messages.append(("human", f"Reference notes:\n{notes or '(none)'}\n\nQuestion: {question}"))

    async def _gen() -> AsyncIterator[str]:
        produced = False
        async for piece in llm.stream(messages, temperature=0.2, max_tokens=max(200, int(max_words * 2.4))):
            produced = True
            yield piece
        if not produced:
            yield fallback_answer(hits, hints)

    return sources_payload(hits), _gen()


async def answer(
    db: AsyncSession, question: str, *, language: str = "en", extra_context: str = "", max_words: int = 220
) -> dict[str, Any]:
    sources, gen = await answer_stream(
        db, question, language=language, extra_context=extra_context, max_words=max_words
    )
    text = "".join([piece async for piece in gen]).strip()
    return {"answer": text, "sources": sources, "disclaimer": DISCLAIMER}
