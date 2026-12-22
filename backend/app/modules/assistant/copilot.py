"""The AI chat bar: a streaming helper for lawyers and clients, available across the app.

Answers are grounded on (a) the legal knowledge base, (b) the open case's memory when a case is in
view (respecting what the viewer may see) and (c) for lawyers, their live agenda and open work.
"""
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

from sqlalchemy import case as sql_case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.core.errors import not_found
from app.core.text import clip, display_name
from app.core.timeutil import fmt_datetime, now_ist, now_utc
from app.modules.cases.models import Case, CaseTask, Hearing
from app.modules.cases.workspace import TaskSearch, search_tasks
from app.modules.calendar.models import CalendarEvent
from app.modules.knowledge import service as knowledge
from app.modules.india.catalog import LANGUAGES
from app.modules.memory import service as memory

LAWYER_PROMPT = (
    "You are the in-app assistant of an Indian advocate using a practice-management app. Today is {today} (India). "
    "Help with their cases, schedule and Indian law. Use the context below; it is authoritative. For law, rely on the "
    "reference notes and say when you are unsure. Prefer the new criminal laws (BNS, BNSS, BSA) and mention old "
    "IPC/CrPC numbers where useful. When asked to draft (a message, notice outline, list of documents), produce a "
    "clean draft. You are talking to the advocate themself: never suggest they consult a lawyer. Be concise and "
    "practical. Reply in {language}. Never invent dates, case numbers or facts."
)
CLIENT_PROMPT = (
    "You are a friendly legal help assistant for a person in India using an app to work with their lawyer. "
    "Today is {today} (India). Explain things simply, without jargon. Use the context below; for their own case use "
    "only the case notes, and for law use only the reference notes. You give general information, not legal advice: "
    "for decisions about their case, suggest asking their lawyer. Never invent dates or facts. In an emergency tell "
    "them to call 112; free legal aid is on 15100. Reply in {language}."
)


async def _agenda(db: AsyncSession, principal: Any) -> str:
    now = now_utc()
    end = now + timedelta(days=7)
    lines: list[str] = []
    events = (await db.scalars(
        select(CalendarEvent).where(
            CalendarEvent.owner_id == principal.id, CalendarEvent.status != "cancelled",
            CalendarEvent.starts_at >= now - timedelta(hours=1), CalendarEvent.starts_at < end,
        ).order_by(CalendarEvent.starts_at).limit(15)
    )).all()
    for e in events:
        lines.append(f"- {fmt_datetime(e.starts_at)}: {e.title}" + (f" ({e.location})" if e.location else ""))
    tasks = (await db.execute(
        select(CaseTask, Case.title).outerjoin(Case, Case.id == CaseTask.case_id).where(
            CaseTask.tenant_id == principal.tenant_id, CaseTask.status == "open", CaseTask.assignee == "lawyer",
        ).order_by(CaseTask.due_at.asc().nulls_last()).limit(12)
    )).all()
    task_lines = [
        f"- {t.title}" + (f" [{title}]" if title else "") + (f", due {fmt_datetime(t.due_at)}" if t.due_at else "")
        + (" (OVERDUE)" if t.due_at and t.due_at < now else "") + (" (high priority)" if t.priority == "high" else "")
        for t, title in tasks
    ]
    out = "Upcoming 7 days:\n" + ("\n".join(lines) if lines else "- nothing scheduled")
    out += "\n\nOpen tasks:\n" + ("\n".join(task_lines) if task_lines else "- none")
    return out


async def _case_context(db: AsyncSession, principal: Any, case: Case, question: str) -> str:
    lawyer_view = principal.is_lawyer
    parts = [memory.case_overview_text(case)]
    ahead = (Hearing.status == "scheduled") & (Hearing.starts_at >= now_utc())
    hearings = (await db.scalars(
        select(Hearing).where(Hearing.case_id == case.id).order_by(
            sql_case((ahead, Hearing.starts_at)).asc().nulls_last(), Hearing.starts_at.desc()
        ).limit(5)
    )).all()
    if hearings:
        parts.append("Hearings:\n" + "\n".join(
            f"- {fmt_datetime(h.starts_at)} · {h.purpose} · {h.status}" + (f" · {clip(h.outcome_notes, 160)}" if h.outcome_notes else "")
            for h in hearings))
    tasks = await search_tasks(db, principal, TaskSearch(case_id=case.id, limit=12))
    parts.append(f"Open tasks ({tasks['total']} total, up to 12 shown):\n" + "\n".join(
        f"- {t['title']} ({t['assignee']}) · {_task_timing(t)}"
        for t in tasks["items"]
    ))
    items = await memory.search(
        db, tenant_id=case.tenant_id, query=question, case_id=case.id, client_id=case.client_id,
        client_visible=not lawyer_view, limit=6,
    )
    if items:
        parts.append("Case notes:\n" + memory.render_snippets(items, 3000))
    return "\n\n".join(parts)


async def resolve_case(db: AsyncSession, principal: Any, case_id: uuid.UUID | None) -> Case | None:
    if case_id is None:
        return None
    case = await db.get(Case, case_id)
    if case is None:
        return None
    if principal.is_lawyer and case.tenant_id == principal.tenant_id:
        return case
    if principal.is_client and case.client_id == principal.id:
        return case
    return None


# Exact quick prompts answer from the current records, even while the model is unavailable.
_TASK_QUESTIONS = {
    "which tasks are overdue": "overdue",
    "what is due today": "today",
    "show my open tasks": "open",
    "what do i need to do now": "open",
    "list the open tasks for this case": "open",
}


def _task_timing(item: dict) -> str:
    if item["awaiting_review"]:
        return "File submitted · awaiting practice review"
    if item["due_at"] is None:
        return "No due date"
    return ("Overdue · " if item["overdue"] else "Due ") + fmt_datetime(item["due_at"]) + " IST"


_HEARING_QUESTIONS = {
    "what should i carry and expect at my next hearing",
    "prepare me for the next hearing", "what should i prepare for the next hearing",
    "when is my next hearing", "when is the next hearing", "what is my next hearing",
}


async def _hearing_answer(db: AsyncSession, principal: Any, case: Case | None):
    now = now_utc()
    query = select(Hearing, Case).join(Case, Hearing.case_id == Case.id).where(
        Hearing.tenant_id == Case.tenant_id, Hearing.status == "scheduled", Hearing.starts_at >= now,
    )
    if case:
        query = query.where(Case.id == case.id, Case.tenant_id == case.tenant_id)
    elif principal.is_client:
        query = query.where(Case.client_id == principal.id)
    else:
        query = query.where(Case.tenant_id == principal.tenant_id)
        if not principal.is_staff:
            query = query.where(Case.lead_lawyer_id == principal.id)
    result = (await db.execute(query.order_by(Hearing.starts_at, Hearing.id).limit(1))).first()
    hearing = None
    if result:
        hearing, case = result
    if case is None:
        scope = "your cases" if principal.is_client else "your practice" if principal.is_staff else "cases you lead"

        async def empty() -> AsyncIterator[str]:
            yield f"No future hearing is scheduled in {scope} as of {fmt_datetime(now)} IST."

        return [{"kind": "tasks", "title": "Hearing prep", "view": "hearings"}], empty()
    sources = [{"kind": "hearings", "title": "Case hearings", "case_id": str(case.id)}]
    lines = [f"{case.title} · As of {fmt_datetime(now)} IST"]
    if not hearing:
        lines.append("No future hearing is scheduled in this case file.")
    else:
        where = [hearing.court_name or case.court_name, f"Hall {hearing.court_hall}" if hearing.court_hall else None]
        lines.append(" · ".join(filter(None, [fmt_datetime(hearing.starts_at) + " IST", hearing.purpose, *where])))
        person = "Client" if principal.is_lawyer else "Your"
        lines.append(f"{person} attendance is " + ("required." if hearing.client_must_attend else "optional."))
    work = await search_tasks(db, principal, TaskSearch(
        case_id=case.id, hearing_id=hearing.id if hearing else None, limit=10,
    ))
    if work["total"]:
        sources.append({"kind": "tasks", "title": "Case tasks", "view": "open", "case_id": str(case.id)})
        lines.append(f"Open work · {work['total']} " + ("for this hearing or the whole case" if hearing else "on this case"))
        for item in work["items"]:
            label = "Hearing" if item["hearing_id"] else "Case"
            if principal.is_lawyer:
                label += " · " + ("Client" if item["assignee"] == "client" else "Practice")
            flag = ""
            if hearing and not item["awaiting_review"] and item["due_at"] and item["due_at"] >= hearing.starts_at:
                flag = " · Due at or after the hearing"
            lines.append(f"- {item['title']} · {label} · {_task_timing(item)}{flag}")
        if work["total"] > len(work["items"]):
            lines.append("Showing the first 10. Open case tasks for the full list.")
    else:
        lines.append("No open tasks recorded for you here.")

    async def stream() -> AsyncIterator[str]:
        yield "\n".join(lines)

    return sources, stream()


async def _task_answer(db: AsyncSession, principal: Any, case: Case | None, view: str):
    result = await search_tasks(db, principal, TaskSearch(
        view=view, case_id=case.id if case else None, limit=10,
    ))
    total = result["total"]
    label = {"overdue": "overdue", "today": "due today", "open": "open"}[view]
    scope = f" for {case.title}" if case else ""
    lines = [f"{total} task{'s' if total != 1 else ''} {label}{scope} as of {fmt_datetime(result['as_of'])} IST."]
    for item in result["items"]:
        due = _task_timing(item)
        owner = ("Client" if item["assignee"] == "client" else "Practice") if principal.is_lawyer else ""
        fields = [item["title"], owner, None if case else item["case_title"], due]
        lines.append("- " + " · ".join(s for s in fields if s))
    if total > len(result["items"]):
        lines.append("Showing the first 10. Open the task list to see the rest.")

    async def stream() -> AsyncIterator[str]:
        yield "\n".join(lines)

    source = {"kind": "tasks", "title": "Case tasks" if case else "Task list", "view": view}
    return [source], stream()


async def ask(
    db: AsyncSession,
    principal: Any,
    question: str,
    *,
    case_id: uuid.UUID | None = None,
    history: list[tuple[str, str]] | None = None,
    language: str = "en",
) -> tuple[list[dict[str, str]], AsyncIterator[str]]:
    case = await resolve_case(db, principal, case_id)
    if case_id and case is None:
        raise not_found("Case")
    prompt = " ".join(question.casefold().split()).rstrip("?.!")
    if prompt in _HEARING_QUESTIONS:
        return await _hearing_answer(db, principal, case)
    view = _TASK_QUESTIONS.get(prompt)
    if view and (case or not prompt.endswith("this case")):
        return await _task_answer(db, principal, case, view)
    context: list[str] = []
    if case is not None:
        context.append(await _case_context(db, principal, case, question))
    elif principal.is_lawyer:
        context.append(await _agenda(db, principal))
    name = display_name(principal.user.full_name, principal.role)
    context.append(f"The user is {name} ({'advocate' if principal.is_lawyer else 'client'}).")
    today = f"{now_ist():%A, %d %B %Y, %I:%M %p}"
    lang = LANGUAGES.get(language, "English")
    system = (LAWYER_PROMPT if principal.is_lawyer else CLIENT_PROMPT).format(today=today, language=lang)

    hits = await knowledge.search(db, question, limit=4)
    hints = knowledge.law_hints(question)
    notes = knowledge.render_notes(hits, hints, limit_chars=3500)
    messages: list[tuple[str, str]] = [("system", system), ("system", "Context:\n" + "\n\n".join(context))]
    for role, said in (history or [])[-6:]:
        messages.append(("human" if role == "user" else "ai", clip(said, 1200)))
    messages.append(("human", f"Reference notes on Indian law:\n{notes or '(none)'}\n\nQuestion: {question}"))

    async def _gen() -> AsyncIterator[str]:
        produced = False
        async for piece in llm.stream(messages, temperature=0.3, max_tokens=700):
            produced = True
            yield piece
        if not produced:
            fallback = knowledge.fallback_answer(hits, hints)
            if case is not None and principal.is_client:
                fallback = ("I can't reach the assistant right now. You can see your case status, hearings and "
                            "documents on this page, or message your lawyer.")
            yield fallback

    return knowledge.sources_payload(hits), _gen()
