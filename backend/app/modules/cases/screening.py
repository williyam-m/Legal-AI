"""Review of prospective party names and submitted client records."""
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select

from app.core.deps import Principal
from app.core.errors import bad_request, not_found
from app.core.realtime import publish_after_commit
from app.core.text import like_escape
from app.modules.assistant import planner
from app.modules.auth.models import User
from app.modules.cases import service
from app.modules.cases.models import Case, CaseTask
from app.modules.cases.schemas import TaskUpdate
from app.modules.engagements.models import Engagement
from app.modules.notifications.service import notify


class PartySearch(BaseModel):
    names: list[str] = Field(min_length=1, max_length=10)
    exclude_request: uuid.UUID | None = None


def _match(column, terms):
    return and_(*(column.ilike("%" + like_escape(word) + "%") for word in terms))


async def conflicts(db, principal: Principal, body: PartySearch) -> dict:
    """Search both sides of existing matters, including closed and declined relationships."""
    groups = []
    for name in dict.fromkeys(n.strip() for n in body.names):
        # Split punctuation, preserving combining marks in Indic scripts.
        terms = re.findall(r"""[^\s.,/\\()\[\]&'"-]+""", name)
        if not terms or len(name) > 200 or len(terms) > 20:
            raise bad_request("Enter a name with up to 20 words and 200 characters.")
        client = _match(User.full_name, terms)
        party = _match(Case.opposing_party, terms)
        counsel = _match(Case.opposing_counsel, terms)
        rows = (await db.execute(
            select(Case.id, Case.title, Case.status, User.full_name, Case.opposing_party, Case.opposing_counsel,
                   client, party, counsel)
            .join(User, User.id == Case.client_id)
            .where(Case.tenant_id == principal.tenant_id, or_(client, party, counsel))
            .order_by(Case.updated_at.desc(), Case.id).limit(26)
        )).all()
        matches = [{"case_id": r.id, "subject": r.title, "status": r.status, "role": role, "name": r[i+3]}
                   for r in rows[:25] for i, role in enumerate(("Client", "Opponent", "Opposing counsel")) if r[i+6]]
        stmt = select(User.full_name, Engagement.subject, Engagement.status).join(
            Engagement, Engagement.client_id == User.id
        ).where(Engagement.tenant_id == principal.tenant_id, client)
        if body.exclude_request:
            stmt = stmt.where(Engagement.id != body.exclude_request)
        requests = (await db.execute(stmt.order_by(Engagement.created_at.desc(), Engagement.id).limit(26))).all()
        matches.extend({"case_id": None, "name": r.full_name, "subject": r.subject,
                        "role": "Consultation", "status": r.status} for r in requests[:25])
        groups.append({"name": name, "matches": matches, "more": len(rows) > 25 or len(requests) > 25})
    return {"groups": groups}


class SubmissionReview(BaseModel):
    document_id: uuid.UUID
    decision: Literal["accept", "return"]
    reason: str = Field(default="", max_length=600)


async def review_submission(db, principal: Principal, task_id: uuid.UUID, body: SubmissionReview) -> CaseTask:
    task = await db.get(CaseTask, task_id, with_for_update=True)
    if not task or task.tenant_id != principal.tenant_id:
        raise not_found("Request")
    if task.status != "open" or not task.expected_type or body.document_id != task.document_id:
        raise bad_request("The submission has changed. Refresh the request and review it again.")
    if body.decision == "accept":
        return await service.update_task(db, principal, task_id, TaskUpdate(status="done"), reviewed=body.document_id)
    reason = body.reason.strip()
    if not reason:
        raise bad_request("Explain what needs correcting.")
    task.document_id = None
    case = await db.get(Case, task.case_id) if task.case_id else None
    await db.flush()
    if case:
        await service.add_event(db, case, "document_returned", f"Correction requested: {task.title}",
                                detail=reason, visibility="client", actor_type="lawyer", actor_id=principal.id,
                                ref_type="task", ref_id=task.id)
    await notify(db, task.client_id, kind="task.updated", title=f"Correction requested: {task.title}",
                 body=reason, link="/client/tasks", tenant_id=task.tenant_id)
    await planner.plan_task(db, task, case.lead_lawyer_id if case else principal.id)
    publish_after_commit(db, {task.client_id, principal.id, task.created_by}, "task.updated", {"id": str(task.id)})
    return task
