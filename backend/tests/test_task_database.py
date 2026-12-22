"""Run against a migrated throwaway Postgres database with LEGALAI_TEST_DB=1.

No seed data or network services required. Roll back each fixture without publishing jobs.
"""
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import func, select

import app.models  # register all referenced tables
from app.core.database import SessionLocal, engine, rollback
from app.core.deps import Principal
from app.core.errors import AppError
from app.core.timeutil import IST, now_utc
from app.modules.assistant.models import Outreach
from app.modules.auth.models import User
from app.modules.calendar.models import CalendarEvent
from app.modules.cases import service, workspace
from app.modules.cases.models import Case, CaseEvent, CaseTask, Hearing
from app.modules.cases.schemas import HearingCreate, HearingUpdate, TaskCreate, TaskUpdate
from app.modules.cases.workspace import TaskSearch, hearing_preparation, search_tasks
from app.modules.documents import service as documents
from app.modules.memory.models import CaseMemory
from app.modules.tenants.models import Tenant

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(os.getenv("LEGALAI_TEST_DB") != "1",
                                                      reason="requires migrated test database")]


@pytest_asyncio.fixture
async def matter():
    async with SessionLocal() as db:
        try:
            practice = Tenant(name="Test practice", slug=uuid.uuid4().hex)
            users = [User(full_name=role, email=f"{uuid.uuid4().hex}@example.org",
                          role=role, password_hash="disabled") for role in ("lawyer", "client")]
            db.add_all([practice, *users])
            await db.flush()
            lawyer, client = Principal(users[0], practice.id), Principal(users[1])
            case = Case(tenant_id=practice.id, client_id=client.id, lead_lawyer_id=lawyer.id,
                        title="Test matter", case_type="cheque_138", track="advisory",
                        stage="complaint", practice_area="cheque_bounce", opposing_counsel="Internal only")
            db.add(case)
            await db.flush()
            yield db, lawyer, client, case
        finally:
            await rollback(db)
            await engine.dispose()


async def test_reminder_lifecycle_and_access(matter):
    db, lawyer, client, case = matter
    due = now_utc() + timedelta(days=8)
    task = await service.add_task(db, lawyer, case, TaskCreate(title="Confirm details", assignee="client", due_at=due))

    async def scheduled():
        return (await db.scalars(select(Outreach).where(
            Outreach.ref_id == task.id, Outreach.status == "scheduled"))).all()

    assert len(await scheduled()) == 1
    for patch in ({"title": "Changed"}, {"due_at": None}, {"status": "cancelled"}):
        with pytest.raises(AppError) as denied:
            await service.update_task(db, client, task.id, TaskUpdate(**patch))
        assert denied.value.status_code == 403
    for _ in range(2):
        await service.update_task(db, client, task.id, TaskUpdate(status="done"))
    assert task.due_at == due and task.completed_at and not await scheduled()
    assert await db.scalar(select(func.count()).select_from(CaseEvent).where(
        CaseEvent.ref_id == task.id, CaseEvent.kind == "task_done")) == 1
    await service.update_task(db, client, task.id, TaskUpdate(status="open"))
    assert len(await scheduled()) == 1 and not task.completed_at
    await service.update_task(db, lawyer, task.id, TaskUpdate(due_at=due + timedelta(days=1)))
    assert [o.scheduled_for for o in await scheduled()] == [due - timedelta(days=1)]
    await service.update_task(db, lawyer, task.id, TaskUpdate(due_at=None))
    assert task.due_at is None and not await scheduled()
    await service.update_task(db, lawyer, task.id, TaskUpdate(status="cancelled"))
    with pytest.raises(AppError) as missing:
        await service.update_task(db, client, task.id, TaskUpdate(status="open"))
    assert missing.value.status_code == 404


async def test_private_brief_and_cross_practice_scope(matter):
    db, lawyer, client, case = matter
    other = Principal(lawyer.user, uuid.uuid4())
    db.add(CaseMemory(tenant_id=case.tenant_id, case_id=case.id, summary="Internal only",
                      client_summary="Shared summary", risks=["Internal only"], key_facts=["Internal only"],
                      next_steps=["Internal only"]))
    task = await service.add_task(db, lawyer, case, TaskCreate(title="Internal only"))
    await service.add_task(db, lawyer, case, TaskCreate(title="Public request", assignee="client"))
    payload = await service.case_detail(db, client, case)
    assert "Internal only" not in str(payload)
    assert "Internal only" not in str(await service.list_cases(db, client))
    assert payload["brief"]["next_steps"] == ["Public request"]
    assert (await service.case_detail(db, lawyer, case))["brief"]["key_facts"] == ["Internal only"]
    for viewer in (other, client):
        assert (await search_tasks(db, viewer, TaskSearch(assignee="lawyer")))["total"] == 0
        with pytest.raises(AppError) as denied:
            await service.update_task(db, viewer, task.id, TaskUpdate(status="done"))
        assert denied.value.status_code == 404
    assert (await search_tasks(db, client, TaskSearch()))["total"] == 1
    assert (await search_tasks(db, other, TaskSearch()))["total"] == 0


async def test_deadline_edges_counts_pagination_and_literal_search(matter, monkeypatch):
    db, lawyer, client, case = matter
    now = datetime(2026, 12, 31, 18, 29, tzinfo=timezone.utc)
    monkeypatch.setattr(workspace, "now_utc", lambda: now)
    midnight = datetime(2027, 1, 1, tzinfo=IST)
    dates = [now - timedelta(seconds=1), now, midnight, midnight + timedelta(days=7), None]
    for i, due in enumerate(dates):
        db.add(CaseTask(tenant_id=case.tenant_id, client_id=client.id, case_id=case.id, title=f"Item {i}%",
                        assignee="client", due_at=due, priority="high" if i == 2 else "normal"))
    await db.flush()
    result = await search_tasks(db, client, TaskSearch(limit=2, page=2))
    assert result["counts"] == dict(open=5, overdue=1, today=1, upcoming=1, undated=1, done=0)
    assert [x["title"] for x in result["items"]] == ["Item 2%", "Item 3%"]
    assert (await search_tasks(db, lawyer, TaskSearch(page=99, limit=2)))["page"] == 3
    assert (await search_tasks(db, lawyer, TaskSearch(q="Item _")))["total"] == 0
    assert (await search_tasks(db, lawyer, TaskSearch(high_only=True, q="2%")))["total"] == 1
    assert (await search_tasks(db, client, TaskSearch(view="today")))["items"][0]["overdue"] is False


async def test_hearing_prep_calendar_overlap_and_idempotent_adjournment(matter):
    db, lawyer, client, case = matter
    start = now_utc() + timedelta(days=5)
    hearing = await service.add_hearing(db, lawyer, case, HearingCreate(
        starts_at=start, ends_at=start + timedelta(minutes=90)))
    await service.add_task(db, lawyer, case, TaskCreate(title="Private filing", due_at=start))
    await service.add_task(db, lawyer, case, TaskCreate(title="Request", assignee="client", kind="document"))
    assert not (await hearing_preparation(db, lawyer, 1, 12))["items"][0]["overlap"]
    db.add(CalendarEvent(tenant_id=case.tenant_id, owner_id=lawyer.id, kind="busy", title="Private event",
                         starts_at=start + timedelta(minutes=75), ends_at=start + timedelta(hours=2)))
    await db.flush()
    item = (await hearing_preparation(db, lawyer, 1, 12))["items"][0]
    assert item["overlap"] and item["pending"] == 2 and item["due_after"] == 1 and item["documents"] == 1
    item = (await hearing_preparation(db, client, 1, 12))["items"][0]
    assert "overlap" not in item and item["pending"] == 1 and item["due_after"] == 0
    assert not (await hearing_preparation(db, Principal(lawyer.user, uuid.uuid4()), 1, 12))["items"]
    moved = start + timedelta(days=1)
    await service.update_hearing(db, lawyer, hearing.id, HearingUpdate(starts_at=moved))
    assert hearing.ends_at == moved + timedelta(minutes=90)
    for _ in range(2):
        await service.update_hearing(db, lawyer, hearing.id, HearingUpdate(
            status="adjourned", next_date=moved + timedelta(days=1)))
    assert await db.scalar(select(func.count()).select_from(Hearing).where(Hearing.case_id == case.id)) == 2
    assert (await hearing_preparation(db, client, 1, 12))["total"] == 1


async def test_upload_matches_open_request(matter, monkeypatch):
    db, lawyer, client, case = matter
    monkeypatch.setattr(documents.storage, "save_bytes", lambda *a, **kw: "test.txt")
    request = await service.add_task(db, lawyer, case, TaskCreate(title="Proof", kind="document", assignee="client"))
    async def upload(case_id):
        return await documents.upload(db, client, task_id=request.id, case_id=case_id,
                                      data=b"test evidence", filename="proof.txt")
    with pytest.raises(AppError):
        await upload(uuid.uuid4())
    assert request.status == "open" and not request.document_id
    doc = await upload(case.id)
    assert request.status == "done" and request.document_id == doc.id
    with pytest.raises(AppError):
        await upload(case.id)


async def test_dashboard_and_picker_above_legacy_limits(matter):
    from app.modules.dashboard.router import dashboard

    db, lawyer, client, case = matter
    # Client requests fill the legacy first page. A practice task must still be visible.
    db.add_all([CaseTask(tenant_id=case.tenant_id, client_id=client.id, case_id=case.id, title=f"Request {n}",
                         assignee="client", due_at=now_utc() + timedelta(days=1)) for n in range(250)])
    db.add(CaseTask(tenant_id=case.tenant_id, client_id=client.id, case_id=case.id, title="Practice filing"))
    db.add_all([Case(tenant_id=case.tenant_id, client_id=client.id, lead_lawyer_id=lawyer.id,
                     title=f"Other case {n}", case_type="cheque_138", track="advisory",
                     stage="complaint", practice_area="cheque_bounce") for n in range(301)])
    await db.flush()
    client_home = await dashboard(client, db)
    assert client_home["stats"]["things_to_do"] == 250
    assert client_home["stats"]["active_cases"] == 302
    assert len(client_home["tasks"]) == 8 and len(client_home["cases"]) == 6
    assert (await service.list_tasks(db, lawyer, status="open", assignee="lawyer", limit=8))[0]["title"] == "Practice filing"
    options = await workspace.task_cases(db, lawyer, workspace.CaseLookup())
    assert options["has_more"] and len(options["items"]) == 30
    match = await workspace.task_cases(db, lawyer, workspace.CaseLookup(q="test matter"))
    assert len(match["items"]) == 1 and match["items"][0]["id"] == case.id
    assert "email" not in match["items"][0] and "description" not in match["items"][0]


async def test_grounded_task_stream_is_scoped_without_a_model(matter):
    from app.modules.assistant import copilot

    db, lawyer, client, case = matter
    await service.add_task(db, lawyer, case, TaskCreate(title="Office only"))
    await service.add_task(db, lawyer, case, TaskCreate(title="Confirm address", assignee="client"))
    sources, stream = await copilot.ask(db, client, "What do I need to do now?", case_id=case.id)
    response = "".join([chunk async for chunk in stream])
    assert "Confirm address" in response and "Office only" not in response
    assert sources[0]["kind"] == "tasks"
    with pytest.raises(AppError) as missing:
        await copilot.ask(db, client, "Show my open tasks", case_id=uuid.uuid4())
    assert missing.value.status_code == 404


async def test_memory_rotation_rebuilds_keyword_search(monkeypatch):
    """Only operate on a connection-local temporary table, including on batch commits."""
    from types import SimpleNamespace

    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.core import crypto, encrypt_data
    from app.core.config import settings
    from app.modules.memory.models import MemoryItem

    def reset_keys():
        crypto._keys.cache_clear()
        crypto._search_key.cache_clear()

    try:
        async with engine.connect() as conn, conn.begin():
            await conn.execute(text("CREATE TEMP TABLE memory_items (id uuid PRIMARY KEY, title text, "
                                    "content text, tsv tsvector) ON COMMIT DROP"))
            sessions = async_sessionmaker(bind=conn, join_transaction_mode="create_savepoint")
            monkeypatch.setattr(encrypt_data, "SessionLocal", sessions)
            metadata = SimpleNamespace(sorted_tables=[MemoryItem.__table__])
            monkeypatch.setattr(encrypt_data, "Base", SimpleNamespace(metadata=metadata))
            previous = settings.encryption_key
            await conn.execute(text("INSERT INTO memory_items VALUES (:id, :title, :body, to_tsvector('simple', :terms))"),
                               {"id": uuid.uuid4(), "title": crypto.encrypt_text("Order"),
                                "body": crypto.encrypt_text("Saidapet"), "terms": crypto.blind_terms("Order Saidapet")})
            monkeypatch.setattr(settings, "encryption_key", uuid.uuid4().hex)
            monkeypatch.setattr(settings, "encryption_previous_keys", "")
            reset_keys()
            with pytest.raises(RuntimeError, match="ENCRYPTION_PREVIOUS_KEYS"):
                await encrypt_data.encrypt_fields()
            monkeypatch.setattr(settings, "encryption_previous_keys", previous)
            reset_keys()
            assert await encrypt_data.encrypt_fields() == 2
            assert await encrypt_data.build_memory_index() == 1
            assert await encrypt_data.encrypt_fields() == await encrypt_data.build_memory_index() == 0
            monkeypatch.setattr(settings, "encryption_previous_keys", "")
            reset_keys()
            found = await conn.scalar(text("SELECT content FROM memory_items WHERE tsv @@ to_tsquery('simple', :q)"),
                                      {"q": crypto.blind_query("SAIDAPET")})
            assert crypto.decrypt_text(found) == "Saidapet"
    finally:
        reset_keys()
        await engine.dispose()
