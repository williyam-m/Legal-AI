"""Hearing updates, task review, reminders and source-backed answers in one transaction."""
import uuid
from datetime import timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.deps import Principal
from app.core.errors import AppError
from app.core.timeutil import fmt_datetime, now_utc
from app.modules.assistant import copilot
from app.modules.assistant.models import Outreach
from app.modules.calendar.models import CalendarEvent
from app.modules.cases import service, workspace
from app.modules.cases.models import Case, CaseEvent, Hearing
from app.modules.cases.schemas import HearingCreate, HearingUpdate, TaskCreate, TaskUpdate
from app.modules.cases.workspace import TaskSearch
from app.modules.dashboard.router import dashboard
from app.modules.documents import service as documents
from app.modules.memory import service as memory
from app.modules.notifications.models import Notification
from tests.test_task_database import matter, pytestmark


async def make_hearing(db, lawyer, case, days=6):
    return await service.add_hearing(db, lawyer, case, HearingCreate(
        starts_at=now_utc() + timedelta(days=days), purpose="Arguments", court_hall="7",
    ))


def entry(task, due=None):
    return {"id": task.id, "revision": task.revision, "due_at": due}


async def test_next_hearing_outside_case_uses_current_visible_records(matter):
    db, lawyer, client, case = matter
    await make_hearing(db, lawyer, case, -3)
    cancelled = await make_hearing(db, lawyer, case, 1)
    await service.update_hearing(db, lawyer, cancelled.id, HearingUpdate(status="cancelled"))
    future = await make_hearing(db, lawyer, case, 3)
    await make_hearing(db, lawyer, case, 7)
    await service.add_task(db, lawyer, case, TaskCreate(title="Counsel notes", hearing_id=future.id))
    for viewer in (client, lawyer):
        sources, stream = await copilot.ask(db, viewer, "When is my next hearing?")
        answer = "".join([part async for part in stream])
        assert sources[0]["case_id"] == str(case.id)
        assert fmt_datetime(future.starts_at) in answer
        assert ("Counsel notes" in answer) == viewer.is_lawyer
    sources, stream = await copilot.ask(db, Principal(lawyer.user, uuid.uuid4()), "When is my next hearing?")
    assert sources[0]["view"] == "hearings"
    assert "No future hearing" in "".join([part async for part in stream])


async def test_scope_by_hearing_case_and_viewer(matter):
    db, lawyer, client, case = matter
    first = await make_hearing(db, lawyer, case)
    second = await make_hearing(db, lawyer, case, 9)
    await service.add_task(db, lawyer, case, TaskCreate(title="Whole case", assignee="client"))
    private = await service.add_task(db, lawyer, case, TaskCreate(title="Internal affidavit", hearing_id=first.id))
    shared = await service.add_task(db, lawyer, case, TaskCreate(
        title="Later request", assignee="client", hearing_id=second.id, due_at=second.starts_at))
    for viewer, totals in ((lawyer, [2, 2]), (client, [1, 2])):
        items = (await workspace.hearing_preparation(db, viewer, 1, 12))["items"]
        assert [h["pending"] for h in items] == totals
        assert [h["due_after"] for h in items] == [0, 1]
        for h in items:
            page = await workspace.search_tasks(db, viewer, TaskSearch(hearing_id=h["id"]))
            assert page["total"] == h["pending"]
            assert page["hearing"]["starts_at"] == h["starts_at"]
            assert sum(t["hearing_id"] is not None for t in page["items"]) == h["linked"]
    inaccessible = await workspace.search_tasks(db, Principal(lawyer.user, uuid.uuid4()), TaskSearch(hearing_id=first.id))
    assert inaccessible["total"] == 0 and inaccessible["hearing"] is None
    assert (await workspace.search_tasks(db, client, TaskSearch(hearing_id=uuid.uuid4())))["total"] == 0
    for viewer in (client, Principal(lawyer.user, uuid.uuid4())):
        with pytest.raises(AppError):
            await service.update_hearing(db, viewer, first.id, HearingUpdate(status="cancelled"))
        with pytest.raises(AppError):
            await service.update_task(db, viewer, shared.id, TaskUpdate(hearing_id=first.id))
    other = Case(tenant_id=case.tenant_id, client_id=client.id, lead_lawyer_id=lawyer.id, title="Another",
                 case_type=case.case_type, track=case.track, stage=case.stage, practice_area=case.practice_area)
    db.add(other)
    await db.flush()
    wrong = await make_hearing(db, lawyer, other)
    for target in (None, other):
        with pytest.raises(AppError):
            await service.add_task(db, lawyer, target, TaskCreate(title="Wrong case", hearing_id=first.id))
    with pytest.raises(AppError):
        await service.update_task(db, lawyer, private.id, TaskUpdate(hearing_id=wrong.id))
    await service.update_task(db, lawyer, private.id, TaskUpdate(hearing_id=second.id))
    assert private.hearing_id == second.id
    await service.update_task(db, lawyer, private.id, TaskUpdate(hearing_id=None))
    assert private.hearing_id is None


async def test_move_selected_deadlines_and_preserve_others(matter):
    db, lawyer, client, case = matter
    h = await make_hearing(db, lawyer, case)
    original = h.starts_at
    due = original - timedelta(days=1)
    shared = await service.add_task(db, lawyer, case, TaskCreate(
        title="Confirm facts", assignee="client", hearing_id=h.id, due_at=due))
    fixed = await service.add_task(db, lawyer, case, TaskCreate(title="Filing", hearing_id=h.id, due_at=due))
    private = await service.add_task(db, lawyer, case, TaskCreate(title="Internal affidavit", hearing_id=h.id))
    general = await service.add_task(db, lawyer, case, TaskCreate(title="Case-wide", due_at=due))
    later = original + timedelta(days=3)
    new_due = later - timedelta(days=1)
    body = HearingUpdate(starts_at=later, expected_revision=h.revision, task_review=[
        entry(fixed), entry(shared, new_due), entry(private, new_due),
    ])
    await service.update_hearing(db, lawyer, h.id, body)
    assert fixed.due_at == general.due_at == due
    assert shared.due_at == private.due_at == new_due
    assert h.revision > body.expected_revision
    assert await db.scalar(select(CalendarEvent.starts_at).where(CalendarEvent.hearing_id == h.id)) == later
    assert list(await db.scalars(select(Outreach.scheduled_for).where(
        Outreach.ref_id == shared.id, Outreach.status == "scheduled"))) == [new_due - timedelta(days=2)]
    assert set(await db.scalars(select(Outreach.scheduled_for).where(
        Outreach.ref_id == h.id, Outreach.status == "scheduled"))) == {
            later - timedelta(hours=3), later - timedelta(hours=48)}
    timeline = str(await service.timeline(db, client, case, None, 100))
    assert "Internal affidavit" not in timeline and fmt_datetime(new_due) in timeline and "Previously" in timeline
    with pytest.raises(AppError) as stale:
        await service.update_hearing(db, lawyer, h.id, body)
    assert stale.value.status_code == 409
    assert list(await db.scalars(select(Notification.title).where(
        Notification.user_id == client.id, Notification.kind == "task.updated"))) == ["Updated: Confirm facts"]
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(starts_at=original))
    assert shared.due_at == new_due  # Older API clients never move deadlines implicitly.


async def test_stale_partial_invalid_and_replayed_reviews_change_nothing(matter):
    db, lawyer, client, case = matter
    h = await make_hearing(db, lawyer, case)
    task = await service.add_task(db, lawyer, case, TaskCreate(title="Draft", hearing_id=h.id))
    revision = task.revision
    before = entry(task)
    await service.update_task(db, lawyer, task.id, TaskUpdate(title="Draft revised"))
    start = h.starts_at
    target = start + timedelta(days=1)
    for snapshot in ([], [before], [dict(entry(task), id=uuid.uuid4())], [entry(task, target)],
                     [entry(task, now_utc() - timedelta(minutes=1))]):
        with pytest.raises(AppError):
            await service.update_hearing(db, lawyer, h.id, HearingUpdate(
                starts_at=target, expected_revision=h.revision, task_review=snapshot))
    assert h.starts_at == start and task.due_at is None
    assert not await db.scalar(select(CaseEvent.id).where(
        CaseEvent.ref_id == h.id, CaseEvent.kind == "hearing_rescheduled"))
    with pytest.raises(AppError):
        await service.update_task(db, lawyer, task.id, TaskUpdate(expected_revision=revision, due_at=target))
    with pytest.raises(ValidationError):
        HearingUpdate(starts_at=target, expected_revision=h.revision, task_review=[entry(task), entry(task)])
    with pytest.raises(ValidationError):
        HearingUpdate(starts_at=target, task_review=[entry(task)])
    with pytest.raises(AppError):
        await service.add_task(db, lawyer, case, TaskCreate(title="Stale", hearing_id=h.id, hearing_revision=42))


@pytest.mark.parametrize("existing", [True, False])
async def test_adjourn_and_reopen_then_cancel(matter, existing):
    db, lawyer, client, case = matter
    h = await make_hearing(db, lawyer, case)
    next_date = (await make_hearing(db, lawyer, case, 10)).starts_at if existing else h.starts_at + timedelta(days=3)
    task = await service.add_task(db, lawyer, case, TaskCreate(title="Pending", hearing_id=h.id))
    done = await service.add_task(db, lawyer, case, TaskCreate(title="Done", hearing_id=h.id))
    await service.update_task(db, lawyer, done.id, TaskUpdate(status="done"))
    for i in range(2):
        await service.update_hearing(db, lawyer, h.id, HearingUpdate(
            status="adjourned", next_date=next_date, expected_revision=h.revision,
            task_review=[entry(task, next_date - timedelta(days=1))] if i == 0 else None))
    next_h = (await db.scalars(select(Hearing).where(Hearing.case_id == case.id,
                                                     Hearing.status == "scheduled"))).one()
    assert task.hearing_id == next_h.id and done.hearing_id == h.id
    await service.update_task(db, lawyer, done.id, TaskUpdate(status="open"))
    assert done.hearing_id is None
    await service.update_hearing(db, lawyer, next_h.id, HearingUpdate(status="cancelled"))
    assert task.hearing_id is None and task.due_at == next_date - timedelta(days=1)
    with pytest.raises(AppError):
        await service.update_task(db, lawyer, task.id, TaskUpdate(hearing_id=h.id))


async def test_received_files_and_grounded_answers(matter, monkeypatch):
    db, lawyer, client, case = matter
    h = await make_hearing(db, lawyer, case)
    later = await make_hearing(db, lawyer, case, 9)
    await service.add_task(db, lawyer, case, TaskCreate(title="Internal prep", hearing_id=h.id))
    await service.add_task(db, lawyer, case, TaskCreate(title="Different hearing", assignee="client", hearing_id=later.id))
    request = await service.add_task(db, lawyer, case, TaskCreate(
        title="Send invoice", kind="document", expected_type="invoice", assignee="client",
        due_at=now_utc() - timedelta(hours=1), hearing_id=h.id))
    monkeypatch.setattr(documents.storage, "save_bytes", lambda *a, **kw: "test.txt")
    await documents.upload(db, client, task_id=request.id, data=b"receipt", filename="bill.txt")
    page = await workspace.search_tasks(db, client, TaskSearch(view="review"))
    assert page["review_total"] == page["total"] == 1 and not page["items"][0]["overdue"]
    assert page["counts"]["overdue"] == 0
    row = (await workspace.hearing_preparation(db, client, 1, 12))["items"][0]
    assert row["review"] == 1 and row["documents"] == row["overdue"] == 0
    assert (await dashboard(client, db))["stats"]["things_to_do"] == 1
    for viewer in (client, lawyer):
        sources, stream = await copilot.ask(db, viewer, "Prepare me for the next hearing", case_id=case.id)
        answer = "".join([part async for part in stream])
        assert "Different hearing" not in answer and ("Internal prep" in answer) == viewer.is_lawyer
        assert "File submitted" in answer and "Hall 7" in answer and "Overdue" not in answer
        assert [source["kind"] for source in sources] == ["hearings", "tasks"]
    for day in range(11, 21):
        await make_hearing(db, lawyer, case, day)
    _, shared, facts = await memory._brief_material(db, case)
    assert facts["next_hearing"].id == h.id and request not in facts["client_tasks"]
    assert "Internal prep" not in shared


async def test_outdated_call_cannot_replay_confirm_or_retry(matter, monkeypatch):
    from app.modules.assistant import outbound
    from app.modules.calls import service as calls
    from app.modules.calls.models import Call

    db, lawyer, client, case = matter
    h = await make_hearing(db, lawyer, case)
    original = h.starts_at
    async def online(_):
        return True
    monkeypatch.setattr(outbound, "is_online", online)
    reminder = await db.scalar(select(Outreach).where(Outreach.ref_id == h.id))
    await outbound.run(db, reminder.id, force=True)
    await db.flush()
    call = await db.get(Call, reminder.call_id)
    assert "script" not in call.meta
    await calls.accept(db, client, call.id)
    assert fmt_datetime(original) in (await calls.assistant_start(db, client, call.id, speak=False))["reply"]
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(starts_at=original + timedelta(days=2)))
    assert reminder.status == "cancelled"
    assert fmt_datetime(original) not in (await calls.assistant_start(db, client, call.id, speak=False))["reply"]
    reply = await calls.assistant_live_turn(db, client, call.id, said="yes", language="en")
    assert "changed" in reply["reply"] and "confirmed" not in reminder.result
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(starts_at=original))
    assert reminder.status == "scheduled" and reminder.call_id is None
    await calls.end(db, client, call.id)
    assert reminder.status == "scheduled"
    await outbound.run(db, reminder.id, force=True)
    await db.flush()
    current_id = reminder.call_id
    await outbound.call_finished(db, call)
    assert reminder.status == "in_progress" and current_id != call.id
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(status="cancelled"))
    await calls.ring_timeout(db, current_id)
    assert reminder.status == "cancelled"


async def test_optional_attendance_and_adjournment_on_calendar(matter, monkeypatch):
    from app.modules.assistant import outbound
    from app.modules.calendar import service as calendar
    from app.modules.calls import service as calls

    db, lawyer, client, case = matter
    h = await make_hearing(db, lawyer, case)
    start = h.starts_at
    async def online(_):
        return True
    monkeypatch.setattr(outbound, "is_online", online)
    reminder = await db.scalar(select(Outreach).where(Outreach.ref_id == h.id))
    await outbound.run(db, reminder.id, force=True)
    await db.flush()
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(client_must_attend=False))
    await calls.accept(db, client, reminder.call_id)
    reply = await calls.assistant_start(db, client, reminder.call_id, speak=False)
    assert "attendance as optional" in reply["reply"] and "Will you be able" not in reply["reply"]
    assert "will appear for you" not in reply["reply"]
    events = await calendar.list_events(db, client, start, start + timedelta(days=1))
    assert len(events) == 1 and events[0]["client_must_attend"] is False
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(client_must_attend=True))
    reconnect = await calls.assistant_start(db, client, reminder.call_id, speak=False)
    assert "no longer current" in reconnect["reply"] and "optional" not in reconnect["reply"]
    await service.update_hearing(db, lawyer, h.id, HearingUpdate(status="adjourned", next_date=start + timedelta(days=2)))
    events = await calendar.list_events(db, client, start, start + timedelta(days=4))
    assert len(events) == 1 and events[0]["starts_at"] == start + timedelta(days=2)
    assert not await calendar.busy_intervals(db, lawyer.id, start, start + timedelta(hours=1))
