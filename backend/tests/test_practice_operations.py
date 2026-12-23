"""Private practice workflows using the disposable transaction fixture."""
import csv
import io
import os
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select, text

from app.core.deps import Principal
from app.core.errors import AppError, bad_request
from app.core.timeutil import now_ist, to_ist
from app.modules.cases import contracts, court_records, dispatch, service, workflows
from app.modules.cases.models import CaseTask, CourtRecord, Hearing
from app.modules.cases.schemas import CaseUpdate, HearingCreate, TaskUpdate
from app.modules.documents import organize
from app.modules.documents import service as documents
from app.modules.documents.models import Document
from app.modules.notifications.models import Notification
from app.modules.studio import review
from app.modules.studio.models import Analysis, Draft, DraftSignature
from app.modules.tenants.models import TenantMember
from tests.test_task_database import matter


def test_number_checks_are_per_paragraph_and_preserve_repeats():
    check = review.translation_checks
    assert check("१२", "12", "en")["flags"]
    assert not check("₹1,20,000.50 · 10% · 12/01/2027", "₹1,20,000.50 · 10% · 12/01/2027", "en")["flags"]
    assert check("11 and 11", "11", "en")["flags"] == ["Missing or changed · 11"]
    assert check("₹10", "₹100", "en")["flags"] == ["Missing or changed · 10", "Added or changed · 100"]
    assert check("12% 23%", "23% 12%", "en")["flags"] == ["Figures appear in a different order"]
    assert not check("hello", "hello", "hi")["checked"]


def test_table_export_with_evidence_and_safe_cells():
    a = Analysis(kind="table", title="Review", result={"columns": ["=Fee"], "rows": [
        {"document": "@file", "cells": {"=Fee": {"value": "+3", "ref": "¶2", "quote": " -danger",
                                                 "status": "verified"}}}]})
    data, _, _ = review.export(a, evidence=True)
    rows = list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))
    assert rows[1] == ["'@file", "'=Fee", "'+3", "verified", "¶2", "' -danger"]
    assert "'=Fee" in review.export(a)[0].decode()


dbtest = pytest.mark.skipif(os.getenv("LEGALAI_TEST_DB") != "1", reason="requires migrated test database")


@pytest.fixture
def no_commit(monkeypatch):
    async def flush(db):
        await db.flush()
    for module in (contracts, workflows, dispatch, organize, court_records):
        monkeypatch.setattr(module, "commit", flush)


async def file(db, case, name="lease.txt"):
    doc = Document(tenant_id=case.tenant_id, client_id=case.client_id, case_id=case.id,
                   uploader_role="lawyer", original_name=name, mime_type="text/plain", status="ready",
                   text_content="Exact text from the lease.", doc_type="agreement",
                   size_bytes=20, sha256="a" * 64, stored_path="original.txt")
    db.add(doc)
    await db.flush()
    return doc


@dbtest
@pytest.mark.asyncio
async def test_version_approval_and_execution(matter, no_commit):
    db, lawyer, client, case = matter
    other = Principal(lawyer.user, uuid.uuid4())
    db.add(TenantMember(user_id=lawyer.id, tenant_id=lawyer.tenant_id))
    draft = Draft(title="Lease", tenant_id=case.tenant_id, client_id=case.client_id, case_id=case.id,
                  body="My lease", version=1)
    db.add(draft)
    await db.flush()
    terms = contracts.Terms(title="Private lease", counterparty="Other side", source_type="draft",
                            version=1, source_id=draft.id, renewal=now_ist().date() + timedelta(days=20))
    row = await contracts.register(case.id, terms, lawyer, db)
    cid = row["id"]

    async def act(rev, action, **kwargs):
        return await contracts.decide(cid, contracts.Decision(revision=rev, action=action, **kwargs), lawyer, db)

    assert not await contracts.contracts(other, db)
    with pytest.raises(AppError):
        await contracts.detail(cid, other, db)
    assert "Private lease" not in await db.scalar(text("select details from contracts where id=:id"), {"id": cid})
    with pytest.raises(AppError):
        await act(1, "file", confirmed=True)
    await act(1, "review", terms=terms)
    with pytest.raises(AppError) as stale:
        await act(1, "submit", reviewers=[lawyer.id])
    assert stale.value.status_code == 409
    with pytest.raises(AppError):
        await act(2, "submit", reviewers=[client.id])
    await act(2, "submit", reviewers=[lawyer.id])
    draft.version = 2
    await db.flush()
    with pytest.raises(AppError) as stale:
        await act(3, "approve")
    assert stale.value.status_code == 409
    terms.version = 2
    await act(3, "review", terms=terms)
    await act(4, "submit", reviewers=[lawyer.id])
    assert (await act(5, "approve"))["stage"] == "signature"
    with pytest.raises(AppError):
        await act(6, "file", confirmed=True)
    db.add(DraftSignature(tenant_id=case.tenant_id, signer_id=client.id, version=2, draft_id=draft.id, record={}))
    await db.flush()
    assert (await act(6, "file", confirmed=True))["evidence"]["receipt"]
    for _ in range(2):
        await contracts.renewal_alerts(db)
        await db.flush()
    assert await db.scalar(select(func.count()).select_from(Notification).where(
        Notification.tenant_id == case.tenant_id, Notification.kind == "contract.notice")) == 1
    assert len((await act(7, "archive", note="Completed"))["history"]) == 8


@dbtest
@pytest.mark.asyncio
async def test_launch_confirmation_replay_progress_and_tenant(matter, no_commit):
    db, lawyer, client, case = matter
    other = Principal(lawyer.user, uuid.uuid4())
    steps = [workflows.Step(title="Review file", days=-2), workflows.Step(title="Send file", days=0, assignee="client")]
    template = workflows.Template(kind="workflow", name="Intake", steps=steps)
    saved = await workflows.save_template(template, lawyer, db)
    assert not await workflows.templates("workflow", other, db)
    with pytest.raises(AppError):
        await workflows.remove(saved["id"], other, db)
    hearing = await service.add_hearing(db, lawyer, case, HearingCreate(starts_at=now_ist()+timedelta(days=7)))
    body = workflows.Launch(name="Intake", anchor=to_ist(hearing.starts_at).date(), steps=steps,
                            request_id=uuid.uuid4(), hearing_id=hearing.id, hearing_revision=hearing.revision)
    with pytest.raises(AppError):
        await workflows.launch(case.id, body, lawyer, db)
    body.confirm_client = True
    with pytest.raises(AppError):
        await workflows.launch(case.id, body, other, db)
    assert not (await workflows.launch(case.id, body, lawyer, db))["replayed"]
    assert (await workflows.launch(case.id, body, lawyer, db))["replayed"]
    tasks = (await db.scalars(select(CaseTask).where(CaseTask.case_id == case.id).order_by(CaseTask.due_at))).all()
    assert len(tasks) == 2 and all(t.hearing_id == hearing.id for t in tasks)
    assert to_ist(tasks[0].due_at).date() == body.anchor - timedelta(days=2)
    assert to_ist(tasks[0].due_at).hour == 17
    await service.update_task(db, client, tasks[1].id, TaskUpdate(status="done"))
    await db.flush()
    assert (await workflows.runs(case.id, lawyer, db))[0]["tasks"][1]["status"] == "done"


@dbtest
@pytest.mark.asyncio
async def test_private_file_tools_and_dispatch(matter, no_commit, monkeypatch):
    db, lawyer, _, case = matter
    other = Principal(lawyer.user, uuid.uuid4())
    doc = await file(db, case, "../source.txt")
    label = organize.Label(documents=[doc.id], case_id=case.id, action="add", label="../Research")
    with pytest.raises(AppError):
        await organize.label(label, other, db)
    await organize.label(label, lawyer, db)
    await organize.label(label, lawyer, db)
    await organize.label(label.model_copy(update={"action": "classify"}), lawyer, db)
    assert len(doc.workspace["labels"]) == 2
    note = organize.Annotation(quote="Exact text", note="Private comment")
    with pytest.raises(AppError):
        await organize.annotate(doc.id, note.model_copy(update={"quote": "Invented"}), lawyer, db)
    await organize.annotate(doc.id, note, lawyer, db)
    assert "labels" not in documents.serialize(doc, for_lawyer=False)
    assert "Private comment" not in str(documents.serialize(doc, for_lawyer=False))
    monkeypatch.setattr(organize.storage, "read_bytes", lambda _: b"original")
    with zipfile.ZipFile(io.BytesIO(organize.archive([doc]))) as z:
        assert ".." not in z.namelist()[0]
        assert z.read(z.namelist()[0]) == b"original"
    shipment = dispatch.Shipment(case_id=case.id, document_id=doc.id, recipient="Counsel", carrier="Test", tracking="123")
    item = await dispatch.log_shipment(shipment, lawyer, db)
    scan = dispatch.Scan(status="failed", revision=1, note="Address incomplete", proof_id=doc.id)
    with pytest.raises(AppError):
        await dispatch.update(item["id"], scan, other, db)
    await dispatch.update(item["id"], scan, lawyer, db)
    with pytest.raises(AppError):
        await dispatch.update(item["id"], scan, lawyer, db)
    result = (await dispatch.dispatches(lawyer, db))[0]
    assert len(result["history"]) == 2
    assert result["document"]["url"].startswith(f"/api/media/documents/{doc.id}?")
    assert result["history"][1]["proof"]["url"]
    assert not await dispatch.dispatches(other, db)
    doc.case_id = None
    await db.flush()
    moved = (await dispatch.dispatches(lawyer, db))[0]
    assert not moved["document"]["url"] and not moved["history"][1]["proof"]["url"]


@dbtest
@pytest.mark.asyncio
async def test_feed_watch_rechecks_consent_and_deduplicates(matter, no_commit, monkeypatch):
    db, lawyer, _, case = matter
    cnr = "TNCH010012342024"
    case.cnr_number = cnr
    await db.flush()
    monkeypatch.setattr(court_records.settings, "court_feed_url", "https://example.org")
    await court_records.watch(case.id, court_records.Watch(cnr=cnr), lawyer, db)

    @asynccontextmanager
    async def session():
        yield db
        await db.flush()

    async def feed(number):
        return court_records.CourtBatch(cnr=number, records=[court_records.Entry(
            reference="Order", issued=date(2026, 1, 2), summary="Review",
            source_url="https://example.org/order", next_hearing=date(2027, 2, 3))])

    async def unavailable(number):
        raise bad_request("Offline")

    monkeypatch.setattr(court_records, "session_scope", session)
    monkeypatch.setattr(court_records, "fetch_feed", unavailable)
    await court_records.check_feed(case.id, cnr, None)
    assert case.feed_failed
    monkeypatch.setattr(court_records, "fetch_feed", feed)
    for _ in range(2):
        await court_records.check_feed(case.id, cnr, case.feed_checked)
    assert not case.feed_failed
    assert len((await db.scalars(select(CourtRecord).where(CourtRecord.case_id == case.id))).all()) == 1
    assert not await db.scalar(select(Hearing.id).where(Hearing.case_id == case.id))
    await service.update_case(db, lawyer, case, CaseUpdate(cnr_number="TNCH010012342025"))
    await db.flush()
    assert not case.watch_cnr
    await court_records.check_feed(case.id, cnr, None)
    assert not case.feed_checked
@dbtest
@pytest.mark.asyncio
async def test_docket_exact_matching_scope_and_ist(matter):
    from app.modules.cases import docket

    db, lawyer, _, case = matter
    case.cnr_number = "TNCH010012342024"
    hearing = await service.add_hearing(db, lawyer, case, HearingCreate(starts_at="2028-05-07T18:30:00Z"))
    await db.flush()
    data = docket.Listing(day="2028-05-08", text="1. tnch-01-001234-2024\n2. TNCH0100123420242\n3. ABBB010012342024")
    result = await docket.docket(data, lawyer, db)
    assert result["recognized"] == 2 and result["matched"] == 1
    item = result["items"][0]
    assert len(item["matches"]) == 1 and item["matches"][0]["line"] == 1
    assert item["hearings"][0]["starts_at"] == hearing.starts_at
    other = await docket.docket(data, Principal(lawyer.user, uuid.uuid4()), db)
    assert other["matched"] == 0 and not other["items"]


@dbtest
@pytest.mark.asyncio
async def test_background_citation_check_preserves_status_and_snapshot(matter):
    from app.modules.studio.models import Authority

    db, lawyer, _, case = matter
    source = Authority(tenant_id=lawyer.tenant_id, citation="TEST 123", title="Test case",
        lookup_key="test 123", status="overruled", kind="judgment", as_of=date(2026, 3, 2),
        source_url="https://example.org", jurisdiction="Test", body="Exact words from a synthetic test.")
    db.add(source)
    await db.flush()
    audit = await review.create(db, lawyer, kind="citations", title="Synthetic", case_id=case.id,
        sources=[{"type": "text", "text": '[[TEST 123]] "Exact words"\n[[Unknown number]]'}], params={})
    await review.run(db, audit.id)
    assert audit.status == "ready"
    assert audit.result["summary"]["unresolved"] == 1
    assert audit.result["references"][0]["attention"] == "Check authority status"
    assert review.export(audit)[0].startswith(b"PK")
    await db.delete(source)
    await db.flush()
    await db.refresh(audit)
    assert audit.result["references"][0]["match"]["status"] == "overruled"


@pytest.mark.parametrize("original,revised", [
    ("Payment within 30 days.", "Payment within 15 days."),
    ("A & B\nC\tD\n<Extra>", "A & B\nNew terms\nC\tD"),
    ("வாடகை १२३\nOld clause", "Reordered clause\nவாடகை 123"),
    ("First\nSecond\nThird", "Third\nSecond\nFirst"),
    ("Identical\n\nText", "Identical\n\nText"),
])
def test_word_revisions_recover_each_source(original, revised):
    from xml.etree import ElementTree
    from app.modules.studio.textops import tracked_docx

    with zipfile.ZipFile(io.BytesIO(tracked_docx(original, revised))) as archive:
        xml = ElementTree.fromstring(archive.read("word/document.xml"))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    changes = list(xml.iter(ns + "ins")) + list(xml.iter(ns + "del"))
    assert len({item.attrib[ns + "id"] for item in changes}) == len(changes)
    assert all(not list(item.iter(ns+"t")) for item in xml.iter(ns+"del"))

    def read(item, ignore):
        if item.tag == ns + ignore:
            return ""
        if item.tag == ns+"br":
            return "\n"
        if item.tag == ns+"tab":
            return "\t"
        return (item.text or "") + "".join(read(child, ignore) for child in item)

    for skip, expected in (("ins", original), ("del", revised)):
        assert "\n".join(read(p, skip) for p in xml.iter(ns+"p")) == expected


@pytest.mark.asyncio
async def test_table_partial_extraction_and_filtered_workbook(monkeypatch):
    from xml.etree import ElementTree
    from app.modules.studio.table_export import workbook

    answers = iter([
        {"Rent": {"value": "=1+2", "quote": "Rent is due monthly."}, "Date": "Not stated"},
        {"Rent": "Excluded answer"},
        None,
    ])

    async def respond(*args, **kwargs):
        return next(answers)

    monkeypatch.setattr(review.llm, "complete_json", respond)
    a = Analysis(kind="table", params={"columns": ["Rent", "Date"]}, inputs=[
        {"name": title, "text": "Rent is due monthly. The parties agree."}
        for title in ("Lease 1", "Excluded document", "Lease 3")
    ])
    result = await review._table(a)
    assert result["rows"][0]["cells"]["Rent"]["status"] == "verified"
    assert result["rows"][0]["cells"]["Date"]["status"] == "not_found"
    assert result["rows"][2]["cells"]["Rent"]["status"] == "unavailable"
    for choice in ([], [0, 0], [-1], [3]):
        with pytest.raises(AppError):
            workbook(result, choice)
    data = workbook(result, [2, 0])
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        names = [s.attrib["name"] for s in ElementTree.fromstring(book.read("xl/workbook.xml")).iter(ns+"sheet")]
        assert names == ["Answers", "Sources", "Coverage"]
        strings = [v.text for v in ElementTree.fromstring(book.read("xl/sharedStrings.xml")).iter(ns+"t")]
        assert "Excluded document" not in strings and "Excluded answer" not in strings
        assert "=1+2" in strings and "Rent is due monthly." in strings
        sheets = [ElementTree.fromstring(book.read(f"xl/worksheets/sheet{i}.xml")) for i in (1, 2, 3)]
        assert all(not list(sheet.iter(ns+"f")) for sheet in sheets)

        def contents(index):
            return {c.attrib["r"]: strings[int(v.text)] if c.get("t") == "s" else int(v.text)
                    for c in sheets[index].iter(ns+"c") if (v := c.find(ns+"v")) is not None}

        assert contents(0)["A2"] == "Lease 3" and contents(0)["A3"] == "Lease 1"
        assert contents(1)["D2"] == "unavailable" and contents(1)["D4"] == "verified"
        assert contents(2)["C2"] == 1 and contents(2)["E3"] == 1 and contents(2)["F2"] == 1
