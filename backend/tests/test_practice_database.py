import os
import uuid
from datetime import date

import pytest

from app.core.deps import Principal
from app.core.errors import AppError
from app.modules.cases import screening, service, workspace
from app.modules.cases.schemas import TaskCreate, TaskUpdate
from app.modules.documents import service as files
from app.modules.studio import authorities, evidence
from app.modules.tenants.models import TenantMember
from tests.test_task_database import matter

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(os.getenv("LEGALAI_TEST_DB") != "1",
                                                     reason="requires migrated test database")]


async def test_assign_reassign_and_filter(matter):
    db, lawyer, client, case = matter
    db.add(TenantMember(user_id=lawyer.id, tenant_id=lawyer.tenant_id))
    await db.flush()
    task = await service.add_task(db, lawyer, case, TaskCreate(title="Check papers", owner_id=lawyer.id))
    with pytest.raises(AppError):
        await service.update_task(db, lawyer, task.id, TaskUpdate(owner_id=client.id))
    with pytest.raises(AppError):
        await service.add_task(db, lawyer, case, TaskCreate(title="Return copy", assignee="client", owner_id=lawyer.id))
    mine = workspace.TaskSearch(assignee="mine")
    assert (await workspace.search_tasks(db, lawyer, mine))["total"] == 1
    assert (await workspace.search_tasks(db, client, mine))["total"] == 0
    await service.update_task(db, lawyer, task.id, TaskUpdate(owner_id=None))
    assert (await workspace.search_tasks(db, lawyer, mine))["total"] == 0


async def test_file_review_and_tenant_boundaries(matter, monkeypatch):
    db, lawyer, client, case = matter
    monkeypatch.setattr(files.storage, "save_bytes", lambda *a, **kw: "receipt.txt")
    task = await service.add_task(db, lawyer, case, TaskCreate(title="Send invoice", kind="document",
                                                              assignee="client", expected_type="invoice"))

    async def send():
        return await files.upload(db, client, task_id=task.id, data=b"sample receipt", filename="receipt.txt")

    withdrawn = await send()
    await files.delete(db, client, withdrawn)
    assert not task.document_id and task.status == "open"
    first = await send()
    assert task.status == "open"
    with pytest.raises(AppError):
        await send()
    with pytest.raises(AppError):
        await service.update_task(db, client, task.id, TaskUpdate(status="done"))
    with pytest.raises(AppError):
        await service.update_task(db, lawyer, task.id, TaskUpdate(status="done"))
    accept = screening.SubmissionReview(document_id=first.id, decision="accept")
    with pytest.raises(AppError):
        await screening.review_submission(db, lawyer, task.id, accept)
    await screening.review_submission(db, lawyer, task.id, screening.SubmissionReview(
        document_id=first.id, decision="return", reason="Please upload the reverse side too."))
    assert task.document_id is None
    second = await send()
    second.status = "ready"
    await db.flush()
    with pytest.raises(AppError):
        await screening.review_submission(db, lawyer, task.id, accept)
    with pytest.raises(AppError):
        await evidence.files_for(db, lawyer, uuid.uuid4(), evidence.Selection(documents=[second.id]))
    assert (await evidence.files_for(db, lawyer, case.id, evidence.Selection(documents=[second.id])))[0] == second
    await screening.review_submission(db, lawyer, task.id, screening.SubmissionReview(
        document_id=second.id, decision="accept"))
    assert task.status == "done"


async def test_party_lookups(matter):
    db, lawyer, _, case = matter
    case.opposing_party = "Ravi, M Kumar"
    case.status = "closed"
    await db.flush()
    body = screening.PartySearch(names=["Kumar Ravi", "Internal", "%"])
    result = (await screening.conflicts(db, lawyer, body))["groups"]
    assert result[0]["matches"][0]["role"] == "Opponent"
    assert result[1]["matches"][0]["role"] == "Opposing counsel"
    assert not result[2]["matches"]
    outsider = Principal(lawyer.user, uuid.uuid4())
    assert not any(g["matches"] for g in (await screening.conflicts(db, outsider, body))["groups"])


async def test_library_and_quote_review(matter, monkeypatch):
    db, lawyer, _, case = matter

    async def allow(*args):
        pass

    monkeypatch.setattr(authorities, "hit", allow)
    body = authorities.ImportBatch(sources=[authorities.Publication(
        citation="(2025) 2 SCC 125", title="Example reference", jurisdiction="Example", source_url="https://example.org/",
        as_of=date(2025, 4, 12), kind="judgment", body="These are the words in the original published edition.")])
    with pytest.raises(AppError):
        await authorities.add_sources(body, lawyer, db)
    lawyer.member_role = "owner"

    async def flush(session):
        await session.flush()

    monkeypatch.setattr(authorities, "commit", flush)
    new = await authorities.add_sources(body, lawyer, db)
    assert len(new["ids"]) == 1
    assert (await authorities.add_sources(body, lawyer, db))["duplicates"] == 1
    assert (await authorities.lookup(db, lawyer.tenant_id, "original edition"))[0].id == new["ids"][0]
    assert (await authorities.research_sources(db, lawyer, "published edition"))[0]["kind"] == "authority"
    text = '(2025) 2 SCC 125 “original published edition”\n(2025) 2 SCC 125 “changed wording”\n2023 INSC 150'
    refs = await authorities.check(db, lawyer, text)
    assert refs[0]["quote_result"] == "Exact wording"
    assert refs[1]["quote_result"] == "Wording not found"
    assert "match" not in refs[2]
    outsider = Principal(lawyer.user, uuid.uuid4())
    assert not any("match" in r for r in await authorities.check(db, outsider, text))
    assert not await authorities.lookup(db, outsider.tenant_id, "edition")
    with pytest.raises(AppError):
        await authorities.read_source(new["ids"][0], outsider, db)
    await authorities.remove_source(new["ids"][0], lawyer, db)
    assert not await authorities.lookup(db, lawyer.tenant_id, "edition")


async def test_feed_limits_auth_and_redirects(monkeypatch):
    import httpx
    from app.modules.cases import court_records as court

    cnr = "TEST123456789012"
    monkeypatch.setattr(court.settings, "court_feed_url", "https://example.org/records")
    monkeypatch.setattr(court.settings, "court_feed_token", "test-only")
    replies = [httpx.Response(200, stream=httpx.ByteStream(b'{"cnr":"TEST123456789012","records":[]}')),
               httpx.Response(302, headers={"Location": "https://other.example.org"}),
               httpx.Response(200, stream=httpx.ByteStream(b" " * 1000001)),
               httpx.Response(200, stream=httpx.ByteStream(b'{}'))]

    async def respond(request):
        assert request.url.params["cnr"] == cnr
        assert request.headers["Authorization"] == "Bearer test-only"
        return replies.pop(0)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(court.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(respond), **kw))
    assert (await court.fetch_feed(cnr)).records == []
    for _ in range(3):
        with pytest.raises(AppError):
            await court.fetch_feed(cnr)


async def test_court_reviews_are_explicit_and_idempotent(matter, monkeypatch):
    from sqlalchemy import select
    from app.modules.cases import court_records as court
    from app.modules.cases.models import Hearing

    db, lawyer, _, case = matter

    async def flush(session):
        await session.flush()

    monkeypatch.setattr(court, "commit", flush)
    case.cnr_number = "TEST123456789012"
    await db.flush()
    entry = dict(reference="Order 14", issued="2026-11-14", summary="Directions on venue",
                 next_hearing="2030-03-19", source_url="https://example.org/14")
    batch = court.CourtBatch(cnr=case.cnr_number, records=[entry, entry])
    with pytest.raises(AppError):
        await court.ingest(db, lawyer, case.id, batch.model_copy(update={"cnr": "TEST023456789012"}), "file")
    assert await court.ingest(db, lawyer, case.id, batch, "file") == {"added": 1, "duplicates": 1}
    assert (await court.ingest(db, lawyer, case.id, batch, "feed"))["added"] == 0
    records = (await court.records(case.id, lawyer, db, 0))["items"]
    assert len(records) == 1 and records[0]["summary"] == entry["summary"]
    row = records[0]["id"]

    async def schedule(day):
        body = court.Decision(action="schedule", hearing={"starts_at": f"2030-03-{day}T00:30:00+05:30"})
        return await court.decide(case.id, row, body, lawyer, db)

    hearings = select(Hearing.id).where(Hearing.case_id == case.id)
    with pytest.raises(AppError):
        await schedule(18)
    assert await db.scalar(hearings) is None
    assert (await schedule(19))["decision"] == "schedule"
    with pytest.raises(AppError):
        await schedule(19)
    assert len((await db.scalars(hearings)).all()) == 1


async def test_library_topics_comparison_and_cross_references(matter, monkeypatch):
    from sqlalchemy import select
    from app.modules.notifications.models import Notification
    from app.modules.studio import library

    db, lawyer, client, _ = matter

    async def flush(session):
        await session.flush()

    async def allow(*args):
        pass

    monkeypatch.setattr(authorities, "commit", flush)
    monkeypatch.setattr(library, "commit", flush)
    monkeypatch.setattr(library, "hit", allow)
    lawyer.member_role = "owner"
    db.add(TenantMember(user_id=lawyer.id, tenant_id=lawyer.tenant_id))
    saved = await library.follow(library.Topic(query="appeal deadline"), lawyer, db)
    with pytest.raises(AppError):
        await library.follow(library.Topic(query="Appeal   deadline"), lawyer, db)

    def article(citation, region, text):
        return authorities.Publication(citation=citation, title="Sample decision", jurisdiction=region,
                                       source_url="https://example.org/", as_of=date(2025, 4, 12),
                                       kind="judgment", body=text)

    items = [article("2015 INSC 42", "One", "The deadline for appeal is stated here."),
             article("2025 INSC 10", "Two", "See 2015 INSC 42 for the appeal deadline."),
             article("2021 INSC 11", "Two", "Other text citing 2015 INSC 421.")]
    await authorities.add_sources(authorities.ImportBatch(sources=items), lawyer, db)
    notices = (await db.scalars(select(Notification).where(
        Notification.user_id == lawyer.id, Notification.kind == "library.match"))).all()
    assert len(notices) == 1 and "deadline" not in notices[0].body
    first = (await authorities.lookup(db, lawyer.tenant_id, "2015 INSC 42"))[0]
    related = await library.linked(first.id, lawyer, db)
    assert [r["citation"] for r in related["incoming"]] == ["2025 INSC 10"]
    second_id = related["incoming"][0]["id"]
    assert (await library.linked(second_id, lawyer, db))["outgoing"][0]["id"] == first.id
    body = library.Survey(query="appeal deadline", jurisdictions=["one", "Two", "Three"])
    assert [len(g["items"]) for g in await library.compare(body, lawyer, db)] == [1, 1, 0]
    assert (await library.compare(body, lawyer, db, True)).body.startswith(b"PK")
    outsider = Principal(lawyer.user, uuid.uuid4())
    assert await library.topics(outsider, db) == []
    with pytest.raises(AppError):
        await library.linked(first.id, outsider, db)
    with pytest.raises(AppError):
        await library.unfollow(saved["id"], outsider, db)
    await library.unfollow(saved["id"], lawyer, db)
    assert not await library.topics(lawyer, db)


async def test_hearing_plan_conflicts_and_source_verification(matter, monkeypatch):
    from app.modules.studio import proof

    db, lawyer, client, case = matter

    async def flush(session):
        await session.flush()

    async def allow(*args):
        pass

    monkeypatch.setattr(proof, "commit", flush)
    monkeypatch.setattr(proof, "hit", allow)
    monkeypatch.setattr(files.storage, "save_bytes", lambda *a, **kw: "declaration.txt")
    doc = await files.upload(db, client, case_id=case.id, data=b"Exhibit", filename="declaration.txt")
    doc.status = "ready"
    doc.text_content = "The witness confirmed\nreceipt of the transfer."
    await db.flush()
    excerpt = await proof.find(case.id, proof.Find(document_id=doc.id, phrase="CONFIRMED"), lawyer, db)
    assert len(excerpt) == 1
    line = dict(document_id=doc.id, position="supports", quote="Another statement.")
    item = dict(issue="Receipt of the transfer", evidence=[line], witness="Recipient")
    with pytest.raises(AppError):
        await proof.save(case.id, proof.Plan(items=[item], revision=0), lawyer, db)
    line["quote"] = excerpt[0]
    request = proof.Plan(items=[item], revision=0)
    result = await proof.save(case.id, request, lawyer, db)
    assert result["items"][0]["evidence"][0]["verified"]
    with pytest.raises(AppError) as conflict:
        await proof.save(case.id, request, lawyer, db)
    assert conflict.value.status_code == 409
    with pytest.raises(AppError):
        await proof.view(case.id, Principal(lawyer.user, uuid.uuid4()), db)
    assert (await proof.view(case.id, lawyer, db, True)).body.startswith(b"PK")
    await files.delete(db, client, doc)
    assert not (await proof.view(case.id, lawyer, db))["items"][0]["evidence"][0]["verified"]
    refreshed = proof.Plan(items=[item, {"issue": "Second issue"}], revision=1)
    assert (await proof.save(case.id, refreshed, lawyer, db))["revision"] == 2
    assert (await proof.save(case.id, proof.Plan(items=[], revision=2), lawyer, db))["revision"] == 3


async def test_stage_board_activity_scoping_and_retry(matter, monkeypatch):
    from datetime import timedelta
    from app.core.timeutil import now_utc
    from app.modules.cases import board

    async def flush(session):
        await session.flush()

    monkeypatch.setattr(board, "commit", flush)
    db, lawyer, client, case = matter
    case.stage = "consultation"
    case.updated_at = now_utc() - timedelta(days=32)
    await db.flush()
    filters = board.Board(query="Test matter", quiet_days=30, mine=True)
    result = await board.board(filters, lawyer, db)
    assert len(result["items"]) == 1 and result["items"][0]["next"]["key"] == "review"
    assert not (await board.board(filters, Principal(lawyer.user, uuid.uuid4()), db))["items"]
    await service.add_task(db, lawyer, case, TaskCreate(title="Confirm next steps", due_at=now_utc()-timedelta(days=1)))
    await db.flush()
    assert not (await board.board(filters, lawyer, db))["items"]
    info = (await board.board(board.Board(), lawyer, db))["items"][0]
    assert info["open_tasks"] == info["overdue"] == 1
    step = board.Advance(current="consultation", target="review")
    assert (await board.advance(case.id, step, lawyer, db))["stage"] == "review"
    with pytest.raises(AppError) as conflict:
        await board.advance(case.id, step, lawyer, db)
    assert conflict.value.status_code == 409
