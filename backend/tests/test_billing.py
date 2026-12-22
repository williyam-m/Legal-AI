import os
import uuid
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.core.deps import Principal
from app.core.errors import AppError
from app.core.timeutil import now_ist
from app.modules.auth.models import User
from app.modules.cases import billing
from tests.test_task_database import matter

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(os.getenv("LEGALAI_TEST_DB") != "1",
                                                     reason="requires migrated test database")]


async def flush(session):
    await session.flush()


async def test_manual_work_and_timer(matter, monkeypatch):
    db, lawyer, client, case = matter
    monkeypatch.setattr(billing, "commit", flush)
    work = dict(worked=now_ist().date(), narrative="Conference", rate=60030, minutes=None)
    with pytest.raises(ValidationError):
        billing.Work(**{**work, "rate": 301.125})
    timer = billing.Work(**work)
    entry = await billing.enter(case.id, timer, lawyer, db)
    with pytest.raises(AppError):
        await billing.enter(case.id, timer, lawyer, db)
    assert (await billing.overview(case.id, lawyer, db, 0, 0))["timer_case"] == case.id
    assert "entries" not in await billing.overview(case.id, client, db, 0, 0)
    result = await billing.stop(case.id, entry["id"], lawyer, db)
    assert result["minutes"] == 1 and result["amount"] == 1001
    with pytest.raises(AppError):
        await billing.stop(case.id, entry["id"], lawyer, db)
    await billing.discard(case.id, entry["id"], lawyer, db)
    assert not (await billing.overview(case.id, lawyer, db, 0, 0))["entries"]


async def test_invoice_lifecycle(matter, monkeypatch):
    db, lawyer, client, case = matter
    monkeypatch.setattr(billing, "commit", flush)
    today = now_ist().date()
    work = billing.Work(worked=today, narrative="Prepare note", rate=10500, minutes=0)
    row = await billing.enter(case.id, work, lawyer, db)
    request = billing.Issue(entries=[row["id"]], total=10500, number="L/1", due=today + timedelta(days=5))
    with pytest.raises(AppError):
        await billing.issue(case.id, request.model_copy(update={"total": 10499}), lawyer, db)
    invoice = await billing.issue(case.id, request, lawyer, db)
    iid = invoice["id"]
    with pytest.raises(AppError):
        await billing.issue(case.id, request, lawyer, db)
    with pytest.raises(AppError):
        await billing.discard(case.id, row["id"], lawyer, db)
    with pytest.raises(AppError):
        await billing.detail(case.id, iid, Principal(lawyer.user, uuid.uuid4()), db)
    associate = Principal(User(full_name="Team", id=uuid.uuid4(), role="lawyer"), lawyer.tenant_id, "associate")
    assert not (await billing.overview(case.id, associate, db, 0, 0))["invoices"]
    with pytest.raises(AppError):
        await billing.detail(case.id, iid, associate, db)
    assert (await billing.overview(case.id, client, db, 0, 0))["balance"] == 10500
    receipt = billing.Receipt(amount=5000, reference="UPI 10", received=today, request_id=uuid.uuid4())
    correction = billing.Correction(reason="Incorrect entry")
    for _ in range(2):
        assert (await billing.receive(case.id, iid, receipt, lawyer, db))["outstanding"] == 5500
    for changes in ({"amount": 5020}, {"request_id": uuid.uuid4()},
                    {"amount": 5501, "request_id": uuid.uuid4(), "reference": "UPI 11"}):
        with pytest.raises(AppError):
            await billing.receive(case.id, iid, receipt.model_copy(update=changes), lawyer, db)
    with pytest.raises(AppError):
        await billing.void(case.id, iid, correction, lawyer, db)
    case.title = "Renamed matter"
    await db.flush()
    shared = await billing.detail(case.id, iid, client, db)
    assert shared["items"][0]["narrative"] == "Prepare note" and shared["case_title"] != case.title
    assert (await billing.detail(case.id, iid, client, db, True)).body.startswith(b"PK")
    await billing.reverse(case.id, iid, shared["payments"][0]["id"], correction, lawyer, db)
    await billing.void(case.id, iid, correction, lawyer, db)
    assert (await billing.overview(case.id, client, db, 0, 0))["balance"] == 0
    assert (await billing.overview(case.id, lawyer, db, 0, 0))["entries"][0]["id"] == row["id"]
    with pytest.raises(AppError):
        await billing.issue(case.id, request, lawyer, db)
