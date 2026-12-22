"""Client <-> lawyer engagements: consultation requests, acceptance, and lawyer-added clients."""
from __future__ import annotations

import secrets
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError, bad_request, forbidden, not_found
from app.core.realtime import online_map, publish_after_commit
from app.core.security import hash_password
from app.core.text import clip, display_name, first_name, initials
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.auth.service import invite_token
from app.modules.cases.models import Case, CaseTask, Hearing
from app.modules.chat.models import Conversation
from app.modules.engagements.models import Engagement
from app.modules.india.catalog import practice_area_label
from app.modules.lawyers.models import LawyerProfile
from app.modules.notifications.service import notify

OPEN_STATUSES = ("requested", "active")


def serialize(e: Engagement, lawyer: User | None = None, client: User | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": e.id,
        "status": e.status,
        "practice_area": e.practice_area,
        "practice_area_label": practice_area_label(e.practice_area) if e.practice_area else None,
        "subject": e.subject,
        "description": e.description,
        "intake": e.intake,
        "preferred_contact": e.preferred_contact,
        "decline_reason": e.decline_reason,
        "created_at": e.created_at,
        "responded_at": e.responded_at,
        "closed_at": e.closed_at,
    }
    if lawyer is not None:
        data["lawyer"] = {"id": lawyer.id, "name": display_name(lawyer.full_name, lawyer.role),
                          "initials": initials(lawyer.full_name), "role": lawyer.role}
    if client is not None:
        data["client"] = {
            "id": client.id,
            "name": client.full_name,
            "initials": initials(client.full_name),
            "email": client.email,
            "phone": client.phone,
            "district": client.district,
            "state": client.state,
        }
    return data


async def ensure_conversation(
    db: AsyncSession, tenant_id: uuid.UUID, lawyer_id: uuid.UUID, client_id: uuid.UUID
) -> Conversation:
    from app.modules.chat.service import get_or_create_conversation

    return await get_or_create_conversation(db, tenant_id, lawyer_id, client_id)


async def request_consultation(db: AsyncSession, client: User, data: Any) -> Engagement:
    profile = await db.scalar(
        select(LawyerProfile).where(
            (LawyerProfile.user_id == data.lawyer_id) if data.lawyer_id else (LawyerProfile.slug == data.lawyer_slug)
        )
    )
    if profile is None:
        raise not_found("Lawyer")
    lawyer = await db.get(User, profile.user_id)
    if lawyer is None or not lawyer.is_active:
        raise not_found("Lawyer")
    existing = await db.scalar(
        select(Engagement).where(
            Engagement.client_id == client.id,
            Engagement.lawyer_id == lawyer.id,
            Engagement.status.in_(OPEN_STATUSES),
        )
    )
    if existing is not None:
        if existing.status == "active":
            raise AppError(409, "already_engaged", "This lawyer is already handling your matter. Message them from your dashboard.")
        raise AppError(409, "already_requested", "You already have a pending request with this lawyer.")
    if not profile.accepting_clients:
        raise bad_request("This lawyer is not accepting new clients right now.")
    pending = await db.scalar(
        select(func.count()).select_from(Engagement).where(Engagement.client_id == client.id, Engagement.status == "requested")
    )
    if (pending or 0) >= 10:
        raise bad_request("You have too many pending requests. Please wait for lawyers to respond.")

    engagement = Engagement(
        tenant_id=profile.tenant_id,
        lawyer_id=lawyer.id,
        client_id=client.id,
        status="requested",
        practice_area=data.practice_area,
        subject=data.subject,
        description=data.description,
        intake=data.intake.model_dump(mode="json") if data.intake else None,
        preferred_contact=data.preferred_contact,
    )
    db.add(engagement)
    await db.flush()
    conv = await ensure_conversation(db, profile.tenant_id, lawyer.id, client.id)
    from app.modules.chat.service import post_message

    intro = f"Consultation request: {data.subject}"
    if data.description:
        intro += f"\n\n{data.description}"
    await post_message(db, conv, sender=client, sender_type="client", body=intro, trigger_assistant=True, meta={"engagement_id": str(engagement.id)})
    await notify(
        db,
        lawyer.id,
        kind="engagement.requested",
        title=f"New consultation request from {client.full_name}",
        body=clip(data.subject, 160),
        link="/lawyer/requests",
        tenant_id=profile.tenant_id,
        priority="high",
    )
    publish_after_commit(db, [lawyer.id], "engagement.updated", {"id": str(engagement.id), "status": "requested"})
    return engagement


async def _engagement_for_lawyer(db: AsyncSession, principal: Any, engagement_id: uuid.UUID) -> Engagement:
    e = await db.get(Engagement, engagement_id)
    if e is None or e.tenant_id != principal.tenant_id:
        raise not_found("Request")
    return e


async def accept(db: AsyncSession, principal: Any, engagement_id: uuid.UUID, message: str | None) -> Engagement:
    e = await _engagement_for_lawyer(db, principal, engagement_id)
    if e.status != "requested":
        raise bad_request("This request has already been answered.")
    e.status, e.responded_at = "active", now_utc()
    conv = await ensure_conversation(db, e.tenant_id, e.lawyer_id, e.client_id)
    from app.modules.chat.service import post_message

    lawyer = await db.get(User, e.lawyer_id)
    await post_message(db, conv, sender=None, sender_type="system", body=f"{display_name(lawyer.full_name, lawyer.role)} accepted your consultation request.", trigger_assistant=False)
    if message and message.strip():
        await post_message(db, conv, sender=principal.user, sender_type="lawyer", body=message.strip(), trigger_assistant=False)
    await notify(
        db, e.client_id, kind="engagement.accepted",
        title=f"{display_name(lawyer.full_name, lawyer.role)} accepted your request",
        body="You can now chat, call and share documents.",
        link="/client/lawyers", tenant_id=e.tenant_id,
    )
    publish_after_commit(db, [e.client_id, e.lawyer_id], "engagement.updated", {"id": str(e.id), "status": e.status})
    return e


async def decline(db: AsyncSession, principal: Any, engagement_id: uuid.UUID, reason: str | None) -> Engagement:
    e = await _engagement_for_lawyer(db, principal, engagement_id)
    if e.status != "requested":
        raise bad_request("This request has already been answered.")
    e.status, e.responded_at, e.decline_reason = "declined", now_utc(), (reason or "").strip() or None
    lawyer = await db.get(User, e.lawyer_id)
    await notify(
        db, e.client_id, kind="engagement.declined",
        title=f"{display_name(lawyer.full_name, lawyer.role)} couldn't take up your request",
        body=e.decline_reason or "You can reach out to another lawyer from the directory.",
        link="/client/find-lawyer", tenant_id=e.tenant_id,
    )
    publish_after_commit(db, [e.client_id, e.lawyer_id], "engagement.updated", {"id": str(e.id), "status": e.status})
    return e


async def close(db: AsyncSession, principal: Any, engagement_id: uuid.UUID) -> Engagement:
    e = await _engagement_for_lawyer(db, principal, engagement_id)
    if e.status != "active":
        raise bad_request("Only active engagements can be closed.")
    e.status, e.closed_at = "closed", now_utc()
    publish_after_commit(db, [e.client_id, e.lawyer_id], "engagement.updated", {"id": str(e.id), "status": e.status})
    return e


async def withdraw(db: AsyncSession, client_id: uuid.UUID, engagement_id: uuid.UUID) -> Engagement:
    e = await db.get(Engagement, engagement_id)
    if e is None or e.client_id != client_id:
        raise not_found("Request")
    if e.status != "requested":
        raise bad_request("Only pending requests can be withdrawn.")
    e.status, e.closed_at = "closed", now_utc()
    publish_after_commit(db, [e.client_id, e.lawyer_id], "engagement.updated", {"id": str(e.id), "status": e.status})
    return e


async def list_for(db: AsyncSession, principal: Any, status: str | None) -> list[dict[str, Any]]:
    stmt = select(Engagement, User).order_by(Engagement.created_at.desc()).limit(200)
    if principal.is_lawyer:
        stmt = stmt.join(User, User.id == Engagement.client_id).where(Engagement.tenant_id == principal.tenant_id)
    else:
        stmt = stmt.join(User, User.id == Engagement.lawyer_id).where(Engagement.client_id == principal.id)
    if status:
        stmt = stmt.where(Engagement.status == status)
    rows = (await db.execute(stmt)).all()
    out = []
    for e, other in rows:
        if principal.is_lawyer:
            out.append(serialize(e, client=other))
        else:
            item = serialize(e, lawyer=other)
            profile = await db.get(LawyerProfile, other.id)
            if profile is not None:
                item["lawyer"]["slug"] = profile.slug
                item["lawyer"]["headline"] = profile.headline
            out.append(item)
    return out


async def require_client_of_tenant(db: AsyncSession, tenant_id: uuid.UUID, client_id: uuid.UUID) -> User:
    """The client must have (or have had) an engagement with the practice."""
    client = await db.get(User, client_id)
    if client is None or client.role != "client":
        raise not_found("Client")
    linked = await db.scalar(
        select(func.count()).select_from(Engagement).where(
            Engagement.tenant_id == tenant_id,
            Engagement.client_id == client_id,
            Engagement.status.in_(("active", "closed", "requested")),
        )
    )
    if not linked:
        raise not_found("Client")
    return client


async def add_client(db: AsyncSession, principal: Any, data: Any) -> dict[str, Any]:
    """Lawyer adds a client directly. New clients get an invitation link to set a password."""
    email = data.email.strip().lower()
    user = await db.scalar(select(User).where(User.email == email))
    invite_link = None
    if user is not None and user.role != "client":
        raise bad_request("This email belongs to a lawyer account.")
    if user is None:
        user = User(
            email=email,
            phone=data.phone,
            full_name=data.full_name,
            role="client",
            password_hash=hash_password(secrets.token_urlsafe(24)),
            preferred_language=data.preferred_language,
            state=data.state,
            district=data.district,
            must_change_password=True,
        )
        db.add(user)
        await db.flush()
        invite_link = f"{settings.public_base_url.rstrip('/')}/invite/{invite_token(user)}"
    existing = await db.scalar(
        select(Engagement).where(
            Engagement.tenant_id == principal.tenant_id,
            Engagement.client_id == user.id,
            Engagement.status.in_(OPEN_STATUSES),
        )
    )
    if existing is None:
        existing = Engagement(
            tenant_id=principal.tenant_id,
            lawyer_id=principal.id,
            client_id=user.id,
            status="active",
            practice_area=data.practice_area,
            subject=data.subject or "Legal matter",
            description=data.notes or "",
            preferred_contact="chat",
            responded_at=now_utc(),
        )
        db.add(existing)
    elif existing.status == "requested":
        existing.status, existing.responded_at = "active", now_utc()
    await db.flush()
    await ensure_conversation(db, principal.tenant_id, principal.id, user.id)
    if invite_link is None:
        await notify(
            db, user.id, kind="engagement.accepted",
            title=f"{display_name(principal.user.full_name, principal.user.role)} added you as a client",
            body="You can now chat, call and share documents.", link="/client", tenant_id=principal.tenant_id,
        )
    return {"client_id": user.id, "engagement_id": existing.id, "invite_link": invite_link}


async def clients_overview(db: AsyncSession, principal: Any, q: str | None) -> list[dict[str, Any]]:
    stmt = (
        select(User, func.max(Engagement.created_at).label("since"))
        .join(Engagement, Engagement.client_id == User.id)
        .where(Engagement.tenant_id == principal.tenant_id, Engagement.status.in_(("active", "closed")))
        .group_by(User.id)
        .order_by(User.full_name)
    )
    if q:
        from app.core.text import like_escape

        stmt = stmt.where(User.full_name.ilike(f"%{like_escape(q)}%") | User.email.ilike(f"%{like_escape(q)}%"))
    rows = (await db.execute(stmt)).all()
    ids = [u.id for u, _ in rows]
    if not ids:
        return []
    case_counts = dict(
        (await db.execute(
            select(Case.client_id, func.count()).where(
                Case.tenant_id == principal.tenant_id, Case.client_id.in_(ids), Case.status != "closed"
            ).group_by(Case.client_id)
        )).all()
    )
    now = now_utc()
    next_hearings = dict(
        (await db.execute(
            select(Case.client_id, func.min(Hearing.starts_at))
            .join(Hearing, Hearing.case_id == Case.id)
            .where(Case.tenant_id == principal.tenant_id, Case.client_id.in_(ids), Hearing.starts_at >= now, Hearing.status == "scheduled")
            .group_by(Case.client_id)
        )).all()
    )
    pending_tasks = dict(
        (await db.execute(
            select(CaseTask.client_id, func.count()).where(
                CaseTask.tenant_id == principal.tenant_id, CaseTask.client_id.in_(ids),
                CaseTask.assignee == "client", CaseTask.status == "open", ~CaseTask.awaiting_review,
            ).group_by(CaseTask.client_id)
        )).all()
    )
    convs = dict(
        (await db.execute(
            select(Conversation.client_id, Conversation.id).where(
                Conversation.tenant_id == principal.tenant_id, Conversation.client_id.in_(ids), Conversation.lawyer_id == principal.id
            )
        )).all()
    )
    presence = await online_map(ids)
    return [
        {
            "id": u.id,
            "name": u.full_name,
            "first_name": first_name(u.full_name),
            "initials": initials(u.full_name),
            "email": u.email,
            "phone": u.phone,
            "district": u.district,
            "state": u.state,
            "since": since,
            "open_cases": case_counts.get(u.id, 0),
            "next_hearing": next_hearings.get(u.id),
            "pending_tasks": pending_tasks.get(u.id, 0),
            "conversation_id": convs.get(u.id),
            "online": presence.get(str(u.id), False),
            "invited": u.must_change_password,
        }
        for u, since in rows
    ]


async def client_detail(db: AsyncSession, principal: Any, client_id: uuid.UUID) -> dict[str, Any]:
    client = await require_client_of_tenant(db, principal.tenant_id, client_id)
    engagements = (
        await db.scalars(
            select(Engagement).where(Engagement.tenant_id == principal.tenant_id, Engagement.client_id == client_id)
            .order_by(Engagement.created_at.desc())
        )
    ).all()
    cases = (
        await db.scalars(
            select(Case).where(Case.tenant_id == principal.tenant_id, Case.client_id == client_id).order_by(Case.updated_at.desc())
        )
    ).all()
    from app.modules.cases.service import case_summary
    from app.modules.handovers.service import _person as handler_person
    from app.modules.handovers.service import current_handler, member_role

    handler_id = await current_handler(db, principal.tenant_id, client_id)
    conv_id = await db.scalar(
        select(Conversation.id).where(
            Conversation.tenant_id == principal.tenant_id, Conversation.client_id == client_id,
            Conversation.lawyer_id == principal.id,
        )
    )
    handler = await db.get(User, handler_id) if handler_id else None

    presence = await online_map([client.id])
    return {
        "id": client.id,
        "name": client.full_name,
        "initials": initials(client.full_name),
        "email": client.email,
        "phone": client.phone,
        "state": client.state,
        "district": client.district,
        "preferred_language": client.preferred_language,
        "online": presence.get(str(client.id), False),
        "invited": client.must_change_password,
        "invite_link": (
            f"{settings.public_base_url.rstrip('/')}/invite/{invite_token(client)}" if client.must_change_password else None
        ),
        "conversation_id": conv_id,
        "handler": handler_person(handler, await member_role(db, principal.tenant_id, handler.id)) if handler else None,
        "viewer_id": principal.id,
        "engagements": [serialize(e) for e in engagements],
        "cases": [await case_summary(db, c) for c in cases],
    }
