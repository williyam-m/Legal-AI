"""Measure hearing preparation reads on a migrated, disposable PostgreSQL database.

Run as python -m scripts.benchmark_preparation with LEGALAI_TEST_DB=1. No commits.
"""
import asyncio
import math
import os
import statistics
import uuid
from datetime import timedelta
from time import perf_counter

from sqlalchemy import insert

import app.models  # register foreign key targets
from app.core.database import SessionLocal, engine
from app.core.deps import Principal
from app.core.timeutil import now_utc
from app.modules.auth.models import User
from app.modules.cases.models import Case, CaseTask, Hearing
from app.modules.cases.workspace import TaskSearch, hearing_preparation, search_tasks
from app.modules.tenants.models import Tenant


async def measure(label, query):
    await query()
    times = []
    for _ in range(30):
        start = perf_counter()
        await query()
        times.append((perf_counter() - start) * 1000)
    p95 = sorted(times)[math.ceil(0.95 * len(times)) - 1]
    print(f"{label:<30} median {statistics.median(times):.1f} ms   p95 {p95:.1f} ms")


async def run():
    if os.environ.get("LEGALAI_TEST_DB") != "1":
        raise SystemExit("Set LEGALAI_TEST_DB=1 on a disposable database.")
    async with SessionLocal() as db:
        tenant = Tenant(name="Benchmark", slug=uuid.uuid4().hex)
        lawyer, client = [User(role=r, full_name=r, email=f"{uuid.uuid4().hex}@example.org",
                               password_hash="disabled") for r in ("lawyer", "client")]
        db.add_all([tenant, lawyer, client])
        await db.flush()
        viewer = Principal(lawyer, tenant.id)
        case = Case(tenant_id=tenant.id, client_id=client.id, lead_lawyer_id=lawyer.id,
                    title="High volume", case_type="cheque_138", track="cheque_bounce",
                    stage="complaint", practice_area="cheque_bounce")
        db.add(case)
        await db.flush()
        start = now_utc() + timedelta(days=1)
        hearings = [Hearing(tenant_id=tenant.id, case_id=case.id, starts_at=start + timedelta(days=n))
                    for n in range(12)]
        db.add_all(hearings)
        await db.flush()
        await db.execute(insert(CaseTask), [
            dict(tenant_id=tenant.id, case_id=case.id, client_id=client.id, title=f"Prepare {n}",
                 hearing_id=hearings[n % 12].id if n < 9600 else None,
                 due_at=start + timedelta(minutes=n), assignee="client" if n % 5 == 0 else "lawyer")
            for n in range(10000)
        ])
        await db.flush()
        filters = TaskSearch(hearing_id=hearings[0].id)
        page = await hearing_preparation(db, viewer, 1, 12)
        assert len(page["items"]) == 12
        assert all(h["pending"] == 1200 and h["linked"] == 800 for h in page["items"])
        assert (await search_tasks(db, viewer, filters))["total"] == 1200
        await measure("12 hearings, 10,000 tasks", lambda: hearing_preparation(db, viewer, 1, 12))
        await measure("Hearing tasks, page 1", lambda: search_tasks(db, viewer, filters))
        await measure("All open, page 1", lambda: search_tasks(db, viewer, TaskSearch()))
        await db.rollback()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run())
