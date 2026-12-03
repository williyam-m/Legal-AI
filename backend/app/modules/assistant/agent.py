"""The inbound assistant: answers a lawyer's clients over chat and calls, and acts on their behalf.

A LangGraph state machine:

    context -> understand --(intent)--> scheduling | case_info | knowledge | handoff | smalltalk -> localize

* understand - follow-ups to earlier offers ("2", "yes") are resolved deterministically; otherwise the
  local model classifies the message (JSON), with keyword rules as the fallback.
* Every action honours the lawyer's settings (capabilities, office hours, appointment rules).
* Facts (dates, stages, slots) always come from the records. Only free-form answers are generated,
  grounded on the case memory or the legal knowledge base.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm
from app.core.text import clip, detect_script_language, display_name, first_name
from app.core.timeutil import IST, fmt_time, now_ist, now_utc, to_ist
from app.modules.assistant import when as when_mod
from app.modules.assistant.config import AssistantConfig
from app.modules.assistant.service import log_action
from app.modules.auth.models import User
from app.modules.calendar import service as calendar
from app.modules.calendar.models import CalendarEvent
from app.modules.cases.models import Case, CaseTask, Hearing
from app.modules.engagements.models import Engagement
from app.modules.india.catalog import CASE_TYPE_BY_KEY, LANGUAGES, stage_label, track_stages
from app.modules.lawyers.models import LawyerProfile
from app.modules.memory import service as memory
from app.modules.memory.models import CaseMemory
from app.modules.notifications.service import notify

log = logging.getLogger(__name__)

INTENTS = (
    "greeting", "case_status", "next_hearing", "case_question", "schedule_appointment", "cancel_appointment",
    "my_appointments", "documents", "legal_question", "leave_message", "callback", "urgent", "fees",
    "availability", "thanks", "goodbye", "other",
)
ROUTES = {
    "schedule_appointment": "scheduling", "cancel_appointment": "scheduling", "my_appointments": "scheduling",
    "decline_offer": "scheduling", "keep_appointment": "scheduling",
    "case_status": "case_info", "next_hearing": "case_info", "case_question": "case_info", "documents": "case_info",
    "legal_question": "knowledge",
    "leave_message": "handoff", "callback": "handoff", "urgent": "handoff",
}
OFFER_TTL = timedelta(hours=3)
MODE_WORDS = {"call": "phone call", "video": "video call", "in_person": "in-person meeting"}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_STOP = {
    "case", "cases", "my", "the", "what", "when", "next", "hearing", "status", "update", "about", "please", "tell",
    "with", "and", "for", "this", "that", "there", "any", "is", "of", "on", "in", "to", "date", "court", "sir",
    "madam", "can", "you", "me", "know", "want", "have", "has", "will", "your", "our",
}

# Escalation: a general "how does X work?" question that merely mentions a keyword (e.g. "police") is not
# an emergency, unless it describes something happening now.
_QUESTION_RE = re.compile(r"^\s*(what|how|can|could|is|are|when|why|do|does|should|which|will|explain)\b")
_STRONG_ALERTS = {"arrested", "custody", "raid", "emergency", "urgent", "detained"}
_STRONG_RE = re.compile(r"\b(right now|today|tonight|just now|immediately|asap|help me|picked up|taken away|at the police station)\b")

_RULES: list[tuple[str, re.Pattern[str]]] = [(name, re.compile(rx, re.I)) for name, rx in [
    ("cancel_appointment", r"\b(cancel|call off|can'?t make it|cannot make it|won'?t be able to (come|make it))\b"),
    ("my_appointments", r"\b(when|what time) is my (appointment|meeting|consultation)\b|\bmy (upcoming )?(appointment|meeting)s?\b"),
    ("next_hearing", r"\b(next|upcoming)\s+(hearing|date|court date|posting)\b|\bhearing (date|on|is)\b|\bwhen\b.*\b(hearing|court)\b"
                     r"|\bcourt date\b|vaitha|vaida|தேதி|விசாரணை|सुनवाई|तारीख|\bpeshi\b"),
    ("schedule_appointment", r"\b(appointment|book|schedule|reschedule|slot|meet|meeting|consult|consultation|talk to|speak (to|with)|discuss)\b"),
    ("documents", r"\b(documents?|papers?|upload|copies|copy of|certificates?|proofs?|receipts?|memo|send you)\b"),
    ("case_status", r"\b(status|update|progress|stage|what happened|any news|how is my case|case going)\b|nilamai|நிலை|स्थिति|kya hua"),
    ("fees", r"\b(fee|fees|charges?|cost|how much|payment|price|retainer)\b|kitna|evvalavu"),
    ("callback", r"\b(call me( back)?|call back|callback|give me a call|ring me|phone me)\b"),
    ("availability", r"\bwhen (will|is|can)\b.*\b(sir|madam|lawyer|advocate|available|free|back|reply)\b|\b(is (sir|madam) (there|available|free))\b"),
    ("leave_message", r"\b(tell (sir|madam|him|her|the lawyer)|inform (sir|madam|him|her)|let (him|her) know|pass (it|this) on|message for)\b"),
    ("legal_question", r"\b(what is|what are|how (do|can|to|long)|can i|am i|is it (legal|allowed)|section|act|law|legal|bail|divorce|fir|maintenance|"
                       r"rights?|procedure|limitation|ipc|bns|bnss|crpc|custody|alimony|cheque|notice|police|court fee|property|tenant|consumer)\b"),
    ("greeting", r"^\s*(hi|hello|hey|hii+|vanakkam|namaste|namaskar|good (morning|afternoon|evening))\b"),
]]

CLASSIFY_PROMPT = """You route messages that clients send to an Indian law office. Today is {today} (India time).
Reply with JSON only, exactly these keys:
{{"intent": "one of: {intents}",
 "when": "date/time the client mentions, rewritten in simple English like 'tomorrow 4 pm' or 'friday evening', else null",
 "mode": "call, video, in_person or null",
 "case": "words that identify which of their cases, else null"}}
Intent guide:
- next_hearing: asks for the next court date or hearing
- case_status: asks for an update, progress or stage of their case
- case_question: a question about the facts or history of their own case
- schedule_appointment: wants to meet, talk, book or reschedule a consultation
- cancel_appointment: wants to cancel an appointment
- my_appointments: asks when their appointment is
- documents: asks which documents to give, or says they are sending documents
- legal_question: a general question about Indian law, rights or court procedure
- leave_message: wants the lawyer to know something
- callback: asks the lawyer to call back
- urgent: arrest, police custody, raid, violence, a deadline today, or any emergency
- fees: asks about fees or payment
- availability: asks when the lawyer is available or will reply
- greeting, thanks, goodbye, other"""

CASE_ANSWER_PROMPT = (
    "You are {assistant}, the assistant of {lawyer}, an advocate in India, replying to their client {client}. "
    "Answer the client's question using ONLY the case notes below. If the notes do not contain the answer, reply "
    "with exactly NOT_FOUND. Use plain, {tone} language, at most {words} words. Do not give legal advice, do not "
    "predict outcomes, and never invent dates, names or numbers.{custom}"
)
TRANSLATE_PROMPT = (
    "Translate the message into {language}. Keep names, numbers, dates, times, case numbers, line breaks and list "
    "numbering exactly as they are. Reply with the translation only."
)


# ---------------------------------------------------------------- context
@dataclass
class Ctx:
    lawyer: User
    client: User
    tenant_id: uuid.UUID
    cfg: AssistantConfig
    channel: str = "chat"  # chat | call
    conversation_id: uuid.UUID | None = None
    call_id: uuid.UUID | None = None
    profile: LawyerProfile | None = None
    engagement_status: str | None = None
    cases: list[Case] = field(default_factory=list)
    away: bool = True
    dry_run: bool = False

    @property
    def lawyer_name(self) -> str:
        return display_name(self.lawyer.full_name, self.lawyer.role)

    @property
    def client_first(self) -> str:
        return first_name(self.client.full_name)

    @property
    def assistant(self) -> str:
        return self.cfg.persona.name

    @property
    def active(self) -> bool:
        return self.engagement_status == "active"

    @property
    def open_cases(self) -> list[Case]:
        return [c for c in self.cases if c.status != "closed"]

    @property
    def on_call(self) -> bool:
        return self.channel == "call"


class AgentState(TypedDict, total=False):
    ctx: Ctx
    text: str
    history: list[tuple[str, str]]
    memo: dict[str, Any]
    language: str
    intent: str
    slots: dict[str, Any]
    reply: str
    localized: bool
    end_call: bool
    meta: dict[str, Any]


@dataclass
class Turn:
    reply: str
    intent: str
    language: str
    memo: dict[str, Any]
    meta: dict[str, Any]
    end_call: bool = False


def _db(config: RunnableConfig) -> AsyncSession:
    return config["configurable"]["db"]


# ---------------------------------------------------------------- formatting helpers
def when_text(dt: datetime, ctx: Ctx, *, with_year: bool = False) -> str:
    local = to_ist(dt)
    clock = fmt_time(dt)
    if ctx.on_call:
        clock = clock.replace(":00 ", " ")
        today = now_ist().date()
        if local.date() == today:
            return f"today at {clock}"
        if local.date() == today + timedelta(days=1):
            return f"tomorrow, {local:%A} {local.day} {local:%B}, at {clock}"
        return f"{local:%A}, {local.day} {local:%B} at {clock}"
    year = f" {local:%Y}" if with_year or local.year != now_ist().year else ""
    return f"{local:%a}, {local.day} {local:%b}{year}, {clock}"


def date_text(dt: datetime, ctx: Ctx) -> str:
    local = to_ist(dt)
    if ctx.on_call:
        return f"{local:%A}, {local.day} {local:%B}"
    return f"{local:%a}, {local.day} {local:%b}"


def options(items: list[str], ctx: Ctx) -> str:
    if ctx.on_call:
        if len(items) == 1:
            return items[0]
        return ", ".join(items[:-1]) + f", or {items[-1]}"
    return "\n".join(f"{i}. {item}" for i, item in enumerate(items, start=1))


def hours_text(cfg: AssistantConfig) -> str:
    days = cfg.office_hours.days
    if days == list(range(days[0], days[-1] + 1)) and len(days) > 2:
        span = f"{DAY_NAMES[days[0]]} to {DAY_NAMES[days[-1]]}"
    else:
        span = ", ".join(DAY_NAMES[d] for d in days)

    def _t(value: str) -> str:
        h, m = (int(x) for x in value.split(":"))
        return fmt_time(datetime.combine(now_ist().date(), time(h, m), IST))

    return f"{span}, {_t(cfg.office_hours.start)} to {_t(cfg.office_hours.end)}"


def case_label(case: Case) -> str:
    return f"\u201c{case.title}\u201d"


def _live(entry: dict[str, Any] | None) -> dict[str, Any] | None:
    if not entry:
        return None
    try:
        at = datetime.fromisoformat(entry["at"])
    except (KeyError, ValueError):
        return None
    return entry if now_utc() - at < OFFER_TTL else None


def keyword_intent(text: str) -> str:
    for name, rx in _RULES:
        if rx.search(text or ""):
            return name
    return "other"


def pick_cases(ctx: Ctx, hint: str | None, text: str) -> list[Case]:
    cases = ctx.open_cases or ctx.cases
    if len(cases) <= 1:
        return cases
    words = {w for w in re.findall(r"[a-z0-9]{3,}", f"{hint or ''} {text}".lower()) if w not in _STOP}
    scored = []
    for c in cases:
        label = CASE_TYPE_BY_KEY.get(c.case_type, {}).get("label", "")
        hay = f"{c.title} {c.case_number or ''} {label} {c.practice_area} {c.opposing_party or ''}".lower()
        scored.append((sum(1 for w in words if w in hay), c))
    best = max(s for s, _ in scored)
    if best > 0:
        return [c for s, c in scored if s == best]
    return cases[:3]


# ---------------------------------------------------------------- side effects (skipped in previews)
async def _lawyer_task(
    db: AsyncSession, ctx: Ctx, *, title: str, description: str, priority: str = "normal",
    due: datetime | None = None,
) -> None:
    if ctx.dry_run:
        return
    case = ctx.open_cases[0] if len(ctx.open_cases) == 1 else None
    db.add(CaseTask(
        tenant_id=ctx.tenant_id, case_id=case.id if case else None, client_id=ctx.client.id,
        title=clip(title, 200), description=clip(description, 4000), kind="callback", assignee="lawyer",
        due_at=due, priority=priority, status="open", created_by=None, created_by_assistant=True,
    ))
    await db.flush()


def _link(ctx: Ctx) -> str:
    if ctx.conversation_id:
        return f"/lawyer/messages?c={ctx.conversation_id}"
    return "/lawyer/calls"


async def _log(db: AsyncSession, ctx: Ctx, action: str, summary: str, **detail: Any) -> None:
    if ctx.dry_run:
        return
    case = ctx.open_cases[0] if len(ctx.open_cases) == 1 else None
    await log_action(
        db, tenant_id=ctx.tenant_id, lawyer_id=ctx.lawyer.id, channel=ctx.channel, action=action, summary=summary,
        client_id=ctx.client.id, case_id=case.id if case else None, conversation_id=ctx.conversation_id,
        call_id=ctx.call_id, detail=detail,
    )


# ---------------------------------------------------------------- nodes
async def load_context(state: AgentState, config: RunnableConfig) -> AgentState:
    db = _db(config)
    ctx = state["ctx"]
    ctx.profile = await db.get(LawyerProfile, ctx.lawyer.id)
    ctx.engagement_status = await db.scalar(
        select(Engagement.status)
        .where(Engagement.tenant_id == ctx.tenant_id, Engagement.client_id == ctx.client.id,
               Engagement.lawyer_id == ctx.lawyer.id)
        .order_by((Engagement.status == "active").desc(), Engagement.created_at.desc())
        .limit(1)
    )
    ctx.cases = list((await db.scalars(
        select(Case).where(Case.tenant_id == ctx.tenant_id, Case.client_id == ctx.client.id)
        .order_by(Case.status == "closed", Case.updated_at.desc())
    )).all())
    language = state.get("language") or detect_script_language(state.get("text"), default="en")
    return {"language": language if language in LANGUAGES else "en", "meta": {}, "localized": False, "end_call": False}


async def understand(state: AgentState, config: RunnableConfig) -> AgentState:
    ctx, text, memo = state["ctx"], (state.get("text") or "").strip(), state.get("memo") or {}
    lower = text.lower()
    if not text:
        return {"intent": "unclear", "slots": {}}

    offer = _live(memo.get("offer"))
    if offer:
        idx = when_mod.choice_index(text, len(offer["slots"]))
        if idx is not None:
            return {"intent": "schedule_appointment", "slots": {"pick": idx}}
        if len(offer["slots"]) == 1 and when_mod.is_yes(text):
            return {"intent": "schedule_appointment", "slots": {"pick": 0}}
        if when_mod.is_no(text):
            return {"intent": "decline_offer", "slots": {}}
        parsed = when_mod.parse_when(text)
        if not parsed.empty and keyword_intent(text) in ("other", "schedule_appointment", "greeting"):
            return {"intent": "schedule_appointment", "slots": {"when": text, "mode": when_mod.meeting_mode(text)}}
    confirm = _live(memo.get("confirm_cancel"))
    if confirm:
        if when_mod.is_yes(text):
            return {"intent": "cancel_appointment", "slots": {"confirmed": confirm["event_id"]}}
        if when_mod.is_no(text):
            return {"intent": "keep_appointment", "slots": {}}

    hits = [k for k in ctx.cfg.escalation.keywords if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", lower)]
    if hits:
        general_question = bool(_QUESTION_RE.match(lower))
        if not general_question or any(k in _STRONG_ALERTS for k in hits) or _STRONG_RE.search(lower):
            return {"intent": "urgent", "slots": {}}
    if len(lower) <= 40 and when_mod.is_goodbye(lower):
        return {"intent": "goodbye", "slots": {}}
    if len(lower) <= 40 and when_mod.is_thanks(lower) and keyword_intent(lower) in ("other", "greeting"):
        return {"intent": "thanks", "slots": {}}

    rule = keyword_intent(text)
    slots: dict[str, Any] = {"when": text, "mode": when_mod.meeting_mode(text)}
    intent = None
    if llm.available():
        recent = "\n".join(f"{who}: {clip(said, 200)}" for who, said in (state.get("history") or [])[-4:])
        today = now_ist()
        data = await llm.complete_json(
            [
                ("system", CLASSIFY_PROMPT.format(today=f"{today:%A, %d %B %Y}", intents=", ".join(INTENTS))),
                ("human", (f"Earlier messages:\n{recent}\n\n" if recent else "") + f"New message: {text}"),
            ],
            max_tokens=120,
        )
        if data:
            proposed = str(data.get("intent") or "").strip().lower()
            if proposed in INTENTS:
                intent = proposed
            if isinstance(data.get("when"), str) and data["when"].strip() and data["when"].strip().lower() != "null":
                slots["when_hint"] = data["when"].strip()
            if data.get("mode") in MODE_WORDS and not slots["mode"]:
                slots["mode"] = data["mode"]
            if isinstance(data.get("case"), str):
                slots["case"] = data["case"]
    # Clear keyword signals beat a vague model answer (small models over-use "other"/"legal_question").
    if intent is None or (intent in ("other", "greeting", "legal_question") and rule not in ("other", "greeting", "legal_question")):
        intent = rule
    if intent == "other" and ctx.open_cases and "?" in text:
        intent = "case_question"
    return {"intent": intent, "slots": slots}


def route(state: AgentState) -> str:
    return ROUTES.get(state.get("intent") or "other", "smalltalk")


# ---------------------------------------------------------------- scheduling
async def scheduling(state: AgentState, config: RunnableConfig) -> AgentState:
    db, ctx = _db(config), state["ctx"]
    intent, slots = state["intent"], state.get("slots") or {}
    memo = dict(state.get("memo") or {})
    cfg = ctx.cfg

    if intent == "keep_appointment":
        memo.pop("confirm_cancel", None)
        return {"reply": "No problem, your appointment stays as it is.", "memo": memo}
    if intent == "decline_offer":
        memo.pop("offer", None)
        return {"reply": "No problem. Tell me a day and time that suits you, and I'll check if "
                         f"{ctx.lawyer_name} is free.", "memo": memo}

    if not ctx.active:
        return {"reply": f"Once {ctx.lawyer_name} accepts your request, I can book appointments for you. "
                         "I've made sure your message is seen."}
    if not cfg.capabilities.schedule_appointments:
        await _lawyer_task(db, ctx, title=f"Appointment request from {ctx.client.full_name}",
                           description=state.get("text", ""))
        if not ctx.dry_run:
            await notify(db, ctx.lawyer.id, kind="assistant.message", title=f"{ctx.client.full_name} wants an appointment",
                         body=clip(state.get("text", ""), 180), link=_link(ctx), tenant_id=ctx.tenant_id)
        return {"reply": f"I've passed your request to {ctx.lawyer_name}. They'll confirm a time with you directly."}

    upcoming = await calendar.upcoming_for_client(db, ctx.client.id, ctx.lawyer.id)

    if intent == "my_appointments":
        hearings = await _next_hearings(db, ctx.open_cases)
        lines = [f"{MODE_WORDS.get(e.meeting_mode or '', 'Meeting').capitalize()} with {ctx.lawyer_name}: "
                 f"{when_text(e.starts_at, ctx)}" + (" (awaiting confirmation)" if e.status == "tentative" else "")
                 for e in upcoming[:3]]
        lines += [f"Hearing in {case_label(c)}: {when_text(h.starts_at, ctx)}" for c, h in hearings[:2]]
        if not lines:
            return {"reply": "You don't have any upcoming appointments. Would you like me to book one?"}
        lead = "Here's what's coming up:" if not ctx.on_call else "Here's what's coming up."
        return {"reply": f"{lead}\n{options(lines, ctx)}" if not ctx.on_call else f"{lead} {options(lines, ctx)}."}

    if intent == "cancel_appointment":
        confirmed = slots.get("confirmed")
        if confirmed:
            memo.pop("confirm_cancel", None)
            ev = await db.get(CalendarEvent, uuid.UUID(confirmed))
            if ev is None or ev.status == "cancelled":
                return {"reply": "That appointment is already cancelled.", "memo": memo}
            if not ctx.dry_run:
                from app.core.deps import Principal

                await calendar.cancel_event(db, Principal(user=ctx.client), ev.id, "Cancelled through the assistant")
            await _log(db, ctx, "cancelled_appointment", f"Cancelled {ctx.client.full_name}'s appointment on "
                       f"{when_text(ev.starts_at, ctx)}")
            return {"reply": f"Done, your appointment on {when_text(ev.starts_at, ctx)} is cancelled. "
                             "Would you like me to find another time?", "memo": memo}
        if not upcoming:
            return {"reply": "I couldn't find an upcoming appointment to cancel."}
        ev = upcoming[0]
        memo["confirm_cancel"] = {"event_id": str(ev.id), "at": now_utc().isoformat()}
        return {"reply": f"Shall I cancel your {MODE_WORDS.get(ev.meeting_mode or '', 'meeting')} on "
                         f"{when_text(ev.starts_at, ctx)}? Please reply yes or no.", "memo": memo}

    # ---- booking
    offer = _live(memo.get("offer"))
    allowed = cfg.appointments.modes or ["call"]
    mode = slots.get("mode") if slots.get("mode") in allowed else (offer or {}).get("mode") or allowed[0]

    if "pick" in slots and offer:
        start = datetime.fromisoformat(offer["slots"][slots["pick"]])
        return await _book_or_offer(db, ctx, memo, start, offer.get("mode") or mode)

    parsed = when_mod.parse_when(slots.get("when_hint") or "")
    raw = when_mod.parse_when(slots.get("when") or state.get("text", ""))
    if parsed.empty or (raw.at and not parsed.at):
        parsed = raw if not raw.empty else parsed
    exact = parsed.exact()
    if exact is not None:
        return await _book_or_offer(db, ctx, memo, exact, mode)
    after = datetime.combine(parsed.after, time(0, 0), IST) if parsed.after else None
    found = await calendar.free_slots(db, ctx.lawyer.id, cfg, day=parsed.day, part=parsed.part, after=after, count=3)
    if not found and parsed.day is not None:
        found = await calendar.free_slots(db, ctx.lawyer.id, cfg, after=datetime.combine(parsed.day, time(0, 0), IST), count=3)
        if found:
            return _offer(ctx, memo, found, mode, lead=f"{ctx.lawyer_name} isn't free then. The nearest available times are")
    if not found:
        await _lawyer_task(db, ctx, title=f"Find a time for {ctx.client.full_name}",
                           description=f"No free slot in the next {cfg.appointments.max_days_ahead} days. "
                                       f"Client wrote: {state.get('text', '')}")
        return {"reply": f"{ctx.lawyer_name}'s calendar is full for now. I've asked them to get back to you with a time."}
    lead = None
    if upcoming and not offer:
        lead = (f"You already have an appointment on {when_text(upcoming[0].starts_at, ctx)}. "
                f"If you'd like another, {ctx.lawyer_name} is free at")
    return _offer(ctx, memo, found, mode, lead=lead)


def _offer(ctx: Ctx, memo: dict[str, Any], found: list[datetime], mode: str, lead: str | None = None) -> AgentState:
    memo["offer"] = {"slots": [s.isoformat() for s in found], "mode": mode, "at": now_utc().isoformat()}
    memo.pop("confirm_cancel", None)
    labels = [when_text(s, ctx) for s in found]
    what = MODE_WORDS.get(mode, "meeting")
    head = lead or f"{ctx.lawyer_name} is free for a {what} at"
    if ctx.on_call:
        return {"reply": f"{head} {options(labels, ctx)}. Which one works for you?", "memo": memo}
    tail = "Reply with the number that suits you, or suggest another time."
    if len(labels) == 1:
        tail = "Shall I book it? Reply yes, or suggest another time."
    return {"reply": f"{head}:\n{options(labels, ctx)}\n{tail}", "memo": memo, "meta": {"slots": memo["offer"]["slots"]}}


async def _book_or_offer(db: AsyncSession, ctx: Ctx, memo: dict[str, Any], start: datetime, mode: str) -> AgentState:
    cfg = ctx.cfg
    ok, reason = await calendar.is_free(db, ctx.lawyer.id, cfg, start)
    if not ok:
        why = {
            "notice": f"Appointments need at least {cfg.appointments.min_notice_hours} hours' notice.",
            "too_far": f"I can book up to {cfg.appointments.max_days_ahead} days ahead.",
            "hours": f"That's outside office hours ({hours_text(cfg)}).",
            "busy": f"{ctx.lawyer_name} is busy at {when_text(start, ctx)}.",
        }.get(reason, "That time isn't available.")
        local_day = to_ist(start).date()
        found = await calendar.free_slots(db, ctx.lawyer.id, cfg, day=local_day, count=3)
        found = [s for s in found if s != start] or await calendar.free_slots(
            db, ctx.lawyer.id, cfg, after=start, count=3)
        if not found:
            return {"reply": f"{why} I couldn't find another free time soon, so I've asked {ctx.lawyer_name} to "
                             "get back to you.", "memo": memo}
        return _offer(ctx, memo, found, mode, lead=f"{why} The nearest available times are")
    memo.pop("offer", None)
    what = MODE_WORDS.get(mode, "meeting")
    meta: dict[str, Any] = {}
    if not ctx.dry_run:
        ev = await calendar.book_appointment(
            db, lawyer=ctx.lawyer, client=ctx.client, tenant_id=ctx.tenant_id, start=start, mode=mode, cfg=cfg,
            source="assistant", note=f"Booked by {ctx.assistant} over {'a call' if ctx.on_call else 'chat'}",
            case_id=ctx.open_cases[0].id if len(ctx.open_cases) == 1 else None,
        )
        meta["booked_event_id"] = str(ev.id)
    await _log(db, ctx, "booked_appointment",
               f"Booked a {what} with {ctx.client.full_name} for {when_text(start, ctx, with_year=True)}",
               when=start.isoformat(), mode=mode)
    status = "confirmed" if cfg.appointments.auto_confirm else "requested"
    reply = f"Done! Your {what} with {ctx.lawyer_name} is {status} for {when_text(start, ctx)}."
    if mode == "in_person" and ctx.profile and ctx.profile.office_address:
        reply += f" The office address is {ctx.profile.office_address}."
    if not cfg.appointments.auto_confirm:
        reply += f" {ctx.lawyer_name} will confirm it shortly."
    reply += " You'll get a reminder before it."
    return {"reply": reply, "memo": memo, "meta": meta}


# ---------------------------------------------------------------- case information
async def _next_hearings(db: AsyncSession, cases: list[Case]) -> list[tuple[Case, Hearing]]:
    if not cases:
        return []
    by_id = {c.id: c for c in cases}
    rows = (await db.scalars(
        select(Hearing).where(
            Hearing.case_id.in_(list(by_id)), Hearing.status == "scheduled",
            Hearing.starts_at >= now_utc() - timedelta(hours=1),
        ).order_by(Hearing.starts_at)
    )).all()
    out, seen = [], set()
    for h in rows:
        if h.case_id not in seen:
            seen.add(h.case_id)
            out.append((by_id[h.case_id], h))
    return out


def _hearing_sentence(ctx: Ctx, case: Case, h: Hearing, *, many: bool) -> str:
    where = h.court_name or case.court_name
    s = (f"{case_label(case)}: {when_text(h.starts_at, ctx)}" if many
         else f"Your next hearing in {case_label(case)} is on {when_text(h.starts_at, ctx)}")
    if where:
        s += f" at {where}" + (f", Court Hall {h.court_hall}" if h.court_hall else "")
    s += "."
    if not many:
        if h.purpose and h.purpose.lower() != "hearing":
            s += f" It's listed for {h.purpose.lower()}."
        if h.client_must_attend:
            s += f" Please be there by {fmt_time(h.starts_at - timedelta(minutes=30))} with a photo ID."
        else:
            s += f" You don't need to attend. {ctx.lawyer_name} will appear for you."
    return s


async def case_info(state: AgentState, config: RunnableConfig) -> AgentState:
    db, ctx, intent = _db(config), state["ctx"], state["intent"]
    caps = ctx.cfg.capabilities
    text = state.get("text", "")
    if not ctx.cases:
        if intent == "documents":
            return {"reply": "If you'd like to share a document, attach it here and "
                             f"{ctx.lawyer_name} will be notified right away."}
        return {"reply": f"There's no case on file for you yet. Once {ctx.lawyer_name} opens your case, I can share "
                         "updates and hearing dates here."}
    cases = pick_cases(ctx, (state.get("slots") or {}).get("case"), text)

    if intent == "next_hearing":
        if not caps.share_hearing_dates:
            return await _pass_on(db, state, ctx, "asked about the next hearing date")
        found = await _next_hearings(db, cases)
        if not found:
            names = case_label(cases[0]) if len(cases) == 1 else "your cases"
            return {"reply": f"There's no hearing scheduled in {names} right now. I'll let you know as soon as a "
                             "date is fixed."}
        await _log(db, ctx, "shared_hearing", f"Shared the next hearing date with {ctx.client.full_name}")
        if len(found) == 1:
            return {"reply": _hearing_sentence(ctx, *found[0], many=False)}
        items = [_hearing_sentence(ctx, c, h, many=True) for c, h in found[:3]]
        return {"reply": "Your upcoming hearings:\n" + options(items, ctx) if not ctx.on_call
                else "Your upcoming hearings are: " + options(items, ctx)}

    if intent == "documents":
        if not caps.request_documents:
            return await _pass_on(db, state, ctx, "asked about documents")
        tasks = (await db.scalars(
            select(CaseTask).where(
                CaseTask.tenant_id == ctx.tenant_id, CaseTask.client_id == ctx.client.id,
                CaseTask.assignee == "client", CaseTask.status == "open",
            ).order_by(CaseTask.due_at.asc().nulls_last())
        )).all()
        if not tasks:
            return {"reply": "There are no pending requests from your lawyer right now. If you'd like to share "
                             "something, attach it here and they'll be notified."}
        items = [t.title + (f" (by {date_text(t.due_at, ctx)})" if t.due_at else "") for t in tasks[:5]]
        await _log(db, ctx, "shared_documents", f"Reminded {ctx.client.full_name} of {len(tasks)} pending request(s)")
        if ctx.on_call:
            return {"reply": f"{ctx.lawyer_name} is waiting for: {options(items, ctx)}. You can upload them in the app."}
        return {"reply": f"{ctx.lawyer_name} is waiting for:\n{options(items, ctx)}\n"
                         "You can upload them from your case page, or attach them right here."}

    if intent == "case_status" or not caps.share_case_updates:
        if not caps.share_case_updates:
            return await _pass_on(db, state, ctx, "asked for a case update")
        return {"reply": await _status_reply(db, ctx, cases)}

    # case_question: grounded on the client-visible case memory
    answer = await _grounded_case_answer(db, ctx, cases, text)
    if answer:
        await _log(db, ctx, "shared_status", f"Answered {ctx.client.full_name}'s question about their case",
                   question=clip(text, 200))
        return {"reply": answer}
    status = await _status_reply(db, ctx, cases)
    await _lawyer_task(db, ctx, title=f"Question from {ctx.client.full_name}", description=text)
    return {"reply": f"{status}\n\nI've also passed your question to {ctx.lawyer_name}, who will get back to you."
            if not ctx.on_call else f"{status} I've also passed your question to {ctx.lawyer_name}."}


async def _status_reply(db: AsyncSession, ctx: Ctx, cases: list[Case]) -> str:
    hearings = dict((c.id, h) for c, h in await _next_hearings(db, cases))
    parts = []
    for case in cases[:3]:
        stages = track_stages(case.track)
        keys = [s["key"] for s in stages]
        idx = keys.index(case.stage) + 1 if case.stage in keys else 1
        desc = next((s["description"] for s in stages if s["key"] == case.stage), "")
        if case.status == "closed":
            line = f"{case_label(case)} is closed." + (f" {clip(case.outcome, 200)}" if case.outcome else "")
        else:
            line = (f"{case_label(case)} is at the \u201c{stage_label(case.track, case.stage)}\u201d stage "
                    f"(step {idx} of {len(stages)}). {desc}")
            if case.status == "on_hold":
                line += " It is on hold for now."
            h = hearings.get(case.id)
            if h:
                line += f" Next hearing: {when_text(h.starts_at, ctx)}."
        if len(cases) == 1:
            brief = await db.get(CaseMemory, case.id)
            if brief and brief.client_summary and brief.generated_by == "assistant":
                line += f"\n\n{clip(brief.client_summary, 500)}" if not ctx.on_call else f" {clip(brief.client_summary, 300)}"
        parts.append(line)
    await _log(db, ctx, "shared_status", f"Shared a case update with {ctx.client.full_name}")
    if ctx.on_call:
        return " ".join(parts)
    return "Here's the latest:\n\n" + "\n\n".join(parts) if len(parts) > 1 else parts[0]


async def _grounded_case_answer(db: AsyncSession, ctx: Ctx, cases: list[Case], question: str) -> str | None:
    if not llm.available():
        return None
    case = cases[0] if len(cases) == 1 else None
    items = await memory.search(
        db, tenant_id=ctx.tenant_id, query=question, case_id=case.id if case else None, client_id=ctx.client.id,
        client_visible=True, limit=6,
    )
    if not items:
        return None
    overview = "\n\n".join(memory.case_overview_text(c) for c in cases[:2])
    notes = f"{overview}\n\n{memory.render_snippets(items)}"
    custom = f" Also follow these instructions from the advocate: {ctx.cfg.persona.custom_instructions}" \
        if ctx.cfg.persona.custom_instructions else ""
    reply = await llm.complete(
        [
            ("system", CASE_ANSWER_PROMPT.format(
                assistant=ctx.assistant, lawyer=ctx.lawyer_name, client=ctx.client_first,
                tone=ctx.cfg.persona.tone, words=60 if ctx.on_call else 110, custom=custom)),
            ("human", f"Case notes:\n{notes}\n\nClient's question: {question}"),
        ],
        temperature=0.2, max_tokens=260,
    )
    if not reply or "NOT_FOUND" in reply.upper() or len(reply.strip()) < 8:
        return None
    return reply.strip()


# ---------------------------------------------------------------- legal knowledge
async def knowledge_node(state: AgentState, config: RunnableConfig) -> AgentState:
    db, ctx = _db(config), state["ctx"]
    if not ctx.cfg.capabilities.answer_legal_questions:
        return await _pass_on(db, state, ctx, "asked a legal question")
    from app.modules.knowledge.service import answer

    result = await answer(db, state.get("text", ""), language=state.get("language", "en"),
                          max_words=80 if ctx.on_call else 170)
    await _log(db, ctx, "answered_question", f"Answered a legal question from {ctx.client.full_name}",
               question=clip(state.get("text", ""), 200))
    reply = result["answer"].strip()
    language = detect_script_language(reply, default="en")
    if language == "en":
        note = f"This is general information. {ctx.lawyer_name} can advise you on your own case."
        reply += f" {note}" if ctx.on_call else f"\n\n_{note}_"
    return {"reply": reply, "localized": True, "language": language, "meta": {"sources": result["sources"]}}


# ---------------------------------------------------------------- hand-off to the lawyer
async def _pass_on(db: AsyncSession, state: AgentState, ctx: Ctx, what: str) -> AgentState:
    await _lawyer_task(db, ctx, title=f"{ctx.client.full_name} {what}", description=state.get("text", ""))
    if not ctx.dry_run:
        await notify(db, ctx.lawyer.id, kind="assistant.message", title=f"{ctx.client.full_name} {what}",
                     body=clip(state.get("text", ""), 180), link=_link(ctx), tenant_id=ctx.tenant_id)
    await _log(db, ctx, "took_message", f"Passed on a message from {ctx.client.full_name}: {clip(state.get('text', ''), 160)}")
    return {"reply": f"I've passed this to {ctx.lawyer_name}, who will get back to you soon."}


async def handoff(state: AgentState, config: RunnableConfig) -> AgentState:
    db, ctx, intent = _db(config), state["ctx"], state["intent"]
    text = state.get("text", "")
    if intent == "urgent":
        if not ctx.dry_run:
            await _lawyer_task(db, ctx, title=f"URGENT: call {ctx.client.full_name}", description=text,
                               priority="high", due=now_utc())
            if ctx.cfg.escalation.notify_lawyer:
                await notify(db, ctx.lawyer.id, kind="assistant.urgent", title=f"Urgent: {ctx.client.full_name} needs help",
                             body=clip(text, 200), link=_link(ctx), tenant_id=ctx.tenant_id, priority="high")
        await _log(db, ctx, "escalated", f"Flagged an urgent message from {ctx.client.full_name}: {clip(text, 160)}")
        reply = f"I've alerted {ctx.lawyer_name} right away and marked this urgent."
        if re.search(r"arrest|custody|police|detain", text, re.I):
            reply += (" If someone has been arrested, they must be told the grounds of arrest, can meet a lawyer, "
                      "and must be produced before a Magistrate within 24 hours. Please note the police station name "
                      "and the officer's name.")
        reply += " If anyone is in danger, call 112 now."
        return {"reply": reply}

    caps = ctx.cfg.capabilities
    if not caps.take_messages:
        return {"reply": f"{ctx.lawyer_name} will see your message here and reply as soon as possible."}
    callback = intent == "callback"
    title = f"Call back {ctx.client.full_name}" if callback else f"Message from {ctx.client.full_name}"
    await _lawyer_task(db, ctx, title=title, description=text)
    if not ctx.dry_run:
        await notify(db, ctx.lawyer.id, kind="assistant.message",
                     title=f"{ctx.client.full_name} asked for a call back" if callback else f"Message from {ctx.client.full_name}",
                     body=clip(text, 180), link=_link(ctx), tenant_id=ctx.tenant_id)
    await _log(db, ctx, "took_message", f"Took a message from {ctx.client.full_name}: {clip(text, 160)}")
    when = "" if not ctx.away else f" They're usually available {hours_text(ctx.cfg)}."
    if callback:
        return {"reply": f"I've asked {ctx.lawyer_name} to call you back.{when}"}
    return {"reply": f"I've passed your message to {ctx.lawyer_name}.{when}"}


# ---------------------------------------------------------------- small talk & everything else
def capabilities_line(ctx: Ctx) -> str:
    caps = ctx.cfg.capabilities
    can = []
    if caps.share_case_updates and ctx.cases:
        can.append("share updates on your case")
    if caps.share_hearing_dates and ctx.cases:
        can.append("tell you your next hearing date")
    if caps.schedule_appointments and ctx.active:
        can.append("book an appointment")
    if caps.answer_legal_questions:
        can.append("answer general legal questions")
    if caps.take_messages:
        can.append(f"pass a message to {ctx.lawyer_name}")
    if not can:
        return ""
    return "I can " + (", ".join(can[:-1]) + f" or {can[-1]}" if len(can) > 1 else can[0]) + "."


def greeting_text(ctx: Ctx) -> str:
    custom = (ctx.cfg.persona.greeting or "").strip()
    if custom:
        return (custom.replace("{client}", ctx.client_first).replace("{lawyer}", ctx.lawyer_name)
                .replace("{assistant}", ctx.assistant))
    away = f" {ctx.lawyer_name} is unavailable right now." if ctx.away else ""
    return (f"Hello {ctx.client_first}, this is {introduce(ctx)}.{away} "
            f"{capabilities_line(ctx)} How can I help?").replace("  ", " ")


def introduce(ctx: Ctx) -> str:
    """'Priya's Assistant' already says whose assistant it is; a custom name like 'Meera' does not."""
    if "assistant" in ctx.assistant.lower():
        return f"{ctx.assistant} from {ctx.lawyer_name}'s office"
    return f"{ctx.assistant}, {ctx.lawyer_name}'s assistant"


async def smalltalk(state: AgentState, config: RunnableConfig) -> AgentState:
    db, ctx, intent = _db(config), state["ctx"], state.get("intent", "other")
    first = ctx.client_first
    if intent == "unclear":
        how = "say that again" if ctx.on_call else "type it, or send the voice message again"
        return {"reply": f"Sorry {first}, I couldn't catch that. Could you {how}?"}
    if intent == "greeting":
        return {"reply": greeting_text(ctx)}
    if intent == "thanks":
        return {"reply": f"You're welcome, {first}! Is there anything else I can help with?"}
    if intent == "goodbye":
        return {"reply": f"Thank you for calling, {first}. Take care!" if ctx.on_call
                else f"Take care, {first}! {ctx.lawyer_name} will be in touch.", "end_call": True}
    if intent == "fees":
        p = ctx.profile
        if p and p.consultation_fee:
            from app.modules.documents.analysis import format_inr

            reply = f"{ctx.lawyer_name}'s consultation fee is {format_inr(p.consultation_fee)}."
            if p.fee_note:
                reply += f" {p.fee_note}"
            reply += " Fees for court work depend on the case, and they'll discuss it with you."
            return {"reply": reply}
        await _lawyer_task(db, ctx, title=f"Fee question from {ctx.client.full_name}", description=state.get("text", ""))
        return {"reply": f"{ctx.lawyer_name} will discuss fees with you directly. I've let them know you asked."}
    if intent == "availability":
        reply = (f"{ctx.lawyer_name} is away right now. " if ctx.away else "") + \
            f"Their office hours are {hours_text(ctx.cfg)}."
        if ctx.cfg.capabilities.schedule_appointments and ctx.active:
            reply += " I can book a time for you to talk. Just tell me when suits you."
        return {"reply": reply}

    # other: try the case notes, then offer what the assistant can do
    if ctx.cases and ctx.cfg.capabilities.share_case_updates:
        answer = await _grounded_case_answer(db, ctx, pick_cases(ctx, None, state.get("text", "")), state.get("text", ""))
        if answer:
            return {"reply": answer}
    if ctx.cfg.capabilities.take_messages and len(state.get("text", "")) > 25:
        await _lawyer_task(db, ctx, title=f"Message from {ctx.client.full_name}", description=state.get("text", ""))
        await _log(db, ctx, "took_message", f"Noted a message from {ctx.client.full_name}: {clip(state.get('text', ''), 160)}")
        return {"reply": f"I've noted this for {ctx.lawyer_name}. {capabilities_line(ctx)}".strip()}
    return {"reply": f"{capabilities_line(ctx)} What would you like to do?".strip()}


# ---------------------------------------------------------------- language
async def localize(state: AgentState, config: RunnableConfig) -> AgentState:
    ctx = state["ctx"]
    reply = (state.get("reply") or "").strip()
    memo = dict(state.get("memo") or {})
    mixed = bool(state.get("localized")) and state.get("language", "en") != "en"
    if ctx.channel == "chat" and not ctx.dry_run and not mixed and state.get("intent") not in ("greeting",):
        intro_at = memo.get("introduced_at")
        stale = True
        if intro_at:
            try:
                stale = now_utc() - datetime.fromisoformat(intro_at) > timedelta(hours=12)
            except ValueError:
                stale = True
        if stale:
            away = f" {ctx.lawyer_name} is away right now, so I'm helping in the meantime." if ctx.away else ""
            reply = f"Hi {ctx.client_first}, I'm {introduce(ctx)}.{away}\n\n{reply}"
        memo["introduced_at"] = now_utc().isoformat() if stale else intro_at
    language = state.get("language", "en")
    if language != "en" and not state.get("localized") and llm.available() and reply:
        translated = await llm.complete(
            [("system", TRANSLATE_PROMPT.format(language=LANGUAGES.get(language, "English"))), ("human", reply)],
            temperature=0.1, max_tokens=700,
        )
        if translated and detect_script_language(translated) == language:
            reply = translated.strip()
        else:
            language = "en"
    elif language != "en" and not state.get("localized"):
        language = "en"
    return {"reply": reply, "memo": memo, "language": language}


# ---------------------------------------------------------------- graph
def build_graph():
    g = StateGraph(AgentState)
    g.add_node("context", load_context)
    g.add_node("understand", understand)
    g.add_node("scheduling", scheduling)
    g.add_node("case_info", case_info)
    g.add_node("knowledge", knowledge_node)
    g.add_node("handoff", handoff)
    g.add_node("smalltalk", smalltalk)
    g.add_node("localize", localize)
    g.add_edge(START, "context")
    g.add_edge("context", "understand")
    g.add_conditional_edges("understand", route, ["scheduling", "case_info", "knowledge", "handoff", "smalltalk"])
    for node in ("scheduling", "case_info", "knowledge", "handoff", "smalltalk"):
        g.add_edge(node, "localize")
    g.add_edge("localize", END)
    return g.compile()


async def call_greeting(
    db: AsyncSession,
    *,
    lawyer: User,
    client: User,
    tenant_id: uuid.UUID,
    cfg: AssistantConfig,
    away: bool = True,
    call_id: uuid.UUID | None = None,
    conversation_id: uuid.UUID | None = None,
) -> str:
    """Opening line when the assistant picks up a client's call."""
    ctx = Ctx(lawyer=lawyer, client=client, tenant_id=tenant_id, cfg=cfg, channel="call", call_id=call_id,
              conversation_id=conversation_id, away=away)
    await load_context({"ctx": ctx, "text": ""}, {"configurable": {"db": db}})
    return greeting_text(ctx)


async def translate_text(text: str, language: str) -> tuple[str, str]:
    """Translate a reply into the client's language; returns (text, language actually used)."""
    if not text or language == "en" or language not in LANGUAGES or not llm.available():
        return text, "en"
    translated = await llm.complete(
        [("system", TRANSLATE_PROMPT.format(language=LANGUAGES[language])), ("human", text)],
        temperature=0.1, max_tokens=700,
    )
    if translated and detect_script_language(translated) == language:
        return translated.strip(), language
    return text, "en"


_graph = None


def graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


async def respond(
    db: AsyncSession,
    *,
    lawyer: User,
    client: User,
    tenant_id: uuid.UUID,
    cfg: AssistantConfig,
    text: str,
    channel: str = "chat",
    memo: dict[str, Any] | None = None,
    history: list[tuple[str, str]] | None = None,
    language: str | None = None,
    conversation_id: uuid.UUID | None = None,
    call_id: uuid.UUID | None = None,
    away: bool = True,
    dry_run: bool = False,
) -> Turn:
    ctx = Ctx(lawyer=lawyer, client=client, tenant_id=tenant_id, cfg=cfg, channel=channel,
              conversation_id=conversation_id, call_id=call_id, away=away, dry_run=dry_run)
    state: AgentState = {"ctx": ctx, "text": text or "", "memo": dict(memo or {}), "history": history or []}
    if language:
        state["language"] = language
    try:
        result = await graph().ainvoke(state, config={"configurable": {"db": db}})
    except Exception:
        log.exception("assistant turn failed")
        return Turn(
            reply=f"Sorry, I couldn't handle that just now. I've made sure {display_name(lawyer.full_name, lawyer.role)} "
                  "sees your message.",
            intent="error", language="en", memo=dict(memo or {}), meta={},
        )
    return Turn(
        reply=result.get("reply") or "",
        intent=result.get("intent") or "other",
        language=result.get("language") or "en",
        memo=result.get("memo") or {},
        meta=result.get("meta") or {},
        end_call=bool(result.get("end_call")),
    )
