"""Seed reference content and demonstration accounts.  Usage:  python -m app.seed.run [--no-demo]

Idempotent: existing accounts are left as they are, so it is safe to run on every start-up.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal, commit
from app.core.deps import principal_for_user_id
from app.core.logging import setup_logging
from app.core.security import hash_password
from app.core.timeutil import IST, now_ist
from app.models import Engagement, LawyerProfile, User
from app.modules.assistant import planner
from app.modules.cases import service as cases
from app.modules.cases.schemas import CaseCreate, HearingCreate, NoteCreate, TaskCreate
from app.modules.chat.service import get_or_create_conversation, post_message
from app.modules.knowledge import service as knowledge
from app.modules.lawyers.service import create_practice
from app.seed.data import CLIENTS, LAWYERS, STAFF

log = logging.getLogger("seed")


class _Reg:
    """Minimal stand-in for the sign-up form used by create_practice()."""

    def __init__(self, **kw) -> None:
        self.__dict__.update(kw)


def _next_weekday(days_ahead: int, at: time) -> datetime:
    d = now_ist().date() + timedelta(days=days_ahead)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return datetime.combine(d, at, IST)


async def seed_lawyers(db, password_hash: str) -> dict[str, User]:
    out: dict[str, User] = {}
    for spec in LAWYERS:
        user = await db.scalar(select(User).where(User.email == spec["email"]))
        if user is None:
            user = User(
                email=spec["email"], phone=spec["phone"], password_hash=password_hash, full_name=spec["full_name"],
                role="lawyer", preferred_language=spec["languages"][0], state=spec["state"], district=spec["district"],
                is_demo=True,
            )
            db.add(user)
            await db.flush()
            _, profile = await create_practice(db, user, _Reg(
                firm_name=spec.get("firm_name"), languages=spec["languages"], practice_areas=spec["practice_areas"],
                headline=spec["headline"], bar_council=spec["bar_council"], enrolment_number=spec["enrolment_number"],
                enrolment_year=spec["enrolment_year"], consultation_fee=spec["consultation_fee"],
            ))
            profile.bio = spec["bio"]
            profile.courts = spec["courts"]
            profile.city = spec["city"]
            profile.office_address = spec["office_address"]
            profile.fee_note = spec.get("fee_note")
            profile.rating_avg = spec["rating"]
            profile.rating_count = spec["reviews"]
            profile.cases_handled = spec["cases_handled"]
            profile.verified = spec["verified"]
            profile.availability = spec.get("availability", "available")
            log.info("lawyer created: %s", spec["full_name"])
        out[spec["email"]] = user
    await db.flush()
    return out


async def seed_clients(db, password_hash: str) -> dict[str, User]:
    out: dict[str, User] = {}
    for spec in CLIENTS:
        user = await db.scalar(select(User).where(User.email == spec["email"]))
        if user is None:
            user = User(password_hash=password_hash, role="client", is_demo=True, **spec)
            db.add(user)
            await db.flush()
            log.info("client created: %s", spec["full_name"])
        out[spec["email"]] = user
    return out


async def seed_staff(db, password_hash: str, lawyers: dict[str, User]) -> None:
    """Colleagues in a demo practice, so matters can be handed between the lawyer and the support team."""
    from app.modules.assistant.config import default_config
    from app.modules.assistant.models import AssistantSettings
    from app.modules.tenants.models import TenantMember

    for spec in STAFF:
        if await db.scalar(select(User.id).where(User.email == spec["email"])):
            continue
        owner = lawyers[spec["practice_of"]]
        owner_profile = await db.get(LawyerProfile, owner.id)
        user = User(email=spec["email"], phone=spec["phone"], password_hash=password_hash, full_name=spec["full_name"],
                    role=spec["role"], preferred_language="en", state=owner.state, district=owner.district, is_demo=True)
        db.add(user)
        await db.flush()
        db.add(TenantMember(tenant_id=owner_profile.tenant_id, user_id=user.id, role=spec["role"]))
        db.add(LawyerProfile(
            user_id=user.id, tenant_id=owner_profile.tenant_id, slug=f"team-{user.id.hex[:10]}",
            headline="Support team", bio="", practice_areas=list(owner_profile.practice_areas), courts=[],
            languages=list(owner_profile.languages), state=owner_profile.state, district=owner_profile.district,
            office_address=owner_profile.office_address, accepting_clients=False, availability="available",
        ))
        db.add(AssistantSettings(lawyer_id=user.id, tenant_id=owner_profile.tenant_id, config=default_config(user.full_name)))
        log.info("support staff created: %s", spec["full_name"])
    await db.flush()


async def seed_matter(db, lawyer: User, client: User) -> None:
    """One active engagement with a cheque-bounce case, a hearing, tasks and a short chat."""
    profile = await db.get(LawyerProfile, lawyer.id)
    exists = await db.scalar(select(Engagement.id).where(
        Engagement.lawyer_id == lawyer.id, Engagement.client_id == client.id).limit(1))
    if exists:
        return
    engagement = Engagement(
        tenant_id=profile.tenant_id, lawyer_id=lawyer.id, client_id=client.id, status="active",
        practice_area="cheque_bounce", subject="Cheque of Rs 3,50,000 bounced",
        description="A business partner's cheque was returned for insufficient funds.", preferred_contact="chat",
        responded_at=now_ist(),
    )
    db.add(engagement)
    await db.flush()
    conv = await get_or_create_conversation(db, profile.tenant_id, lawyer.id, client.id)
    await post_message(db, conv, sender=client, sender_type="client",
                       body="Hello sir, the cheque from Suresh Traders for Rs 3,50,000 bounced again. What should I do now?")
    await post_message(db, conv, sender=lawyer, sender_type="lawyer",
                       body="Don't worry, Ravi. We have already sent the legal notice. If he doesn't pay within 15 days "
                            "we will file the complaint under Section 138. Please keep the original cheque and the bank memo safe.")

    principal = await principal_for_user_id(db, lawyer.id)
    case = await cases.create_case(db, principal, CaseCreate(
        client_id=client.id, engagement_id=engagement.id, title="Ravi Kumar v. Suresh Traders (cheque bounce)",
        case_type="cheque_138", stage="complaint", case_number="STC 1187/2026", court_type="magistrate",
        court_name="XVII Metropolitan Magistrate Court, Saidapet, Chennai", client_role="Complainant",
        opposing_party="Suresh Traders (Prop. K. Suresh)", acts_sections=["Section 138 NI Act", "Section 142 NI Act"],
        filing_date=date.today() - timedelta(days=20),
        description="Cheque No. 004512 dated 05.09.2026 for Rs 3,50,000 drawn on Indian Bank, T. Nagar, returned "
                    "'Funds Insufficient'. Statutory notice sent; no payment received within 15 days.",
    ))
    await cases.add_hearing(db, principal, case, HearingCreate(
        starts_at=_next_weekday(4, time(10, 30)), court_hall="17", purpose="Sworn statement of complainant",
        client_must_attend=True,
    ), announce=False)
    await cases.add_task(db, principal, case, TaskCreate(
        title="Upload the bank return memo", description="A clear photo or scan of the memo the bank gave you.",
        kind="document", assignee="client", due_at=_next_weekday(2, time(18, 0)),
    ))
    await cases.add_task(db, principal, case, TaskCreate(
        title="Prepare sworn statement affidavit", kind="filing", assignee="lawyer", due_at=_next_weekday(3, time(17, 0)),
        priority="high",
    ))
    await cases.add_note(db, principal, case, NoteCreate(
        body="Complaint filed within the limitation period (30 days after the notice period ended). Next: sworn "
             "statement of the complainant, then summons to the accused.", visibility="client"))
    conv.case_id = case.id


async def run(demo: bool) -> None:
    setup_logging()
    async with SessionLocal() as db:
        result = await knowledge.seed(db)
        await commit(db)
        log.info("legal guides: %s", result)
        if not demo:
            return
        password_hash = hash_password(settings.demo_password)
        lawyers = await seed_lawyers(db, password_hash)
        clients = await seed_clients(db, password_hash)
        await seed_staff(db, password_hash, lawyers)
        await commit(db)
        await seed_matter(db, lawyers["karthik.subramanian@demo.legalai.in"], clients["ravi.kumar@demo.legalai.in"])
        await commit(db)
        for lawyer in lawyers.values():
            await planner.replan_all(db, lawyer.id)
        await commit(db)
    log.info("seed complete (demo password: set by DEMO_PASSWORD)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-demo", action="store_true", help="only load reference content")
    args = parser.parse_args()
    asyncio.run(run(demo=settings.demo_mode and not args.no_demo))


if __name__ == "__main__":
    main()
