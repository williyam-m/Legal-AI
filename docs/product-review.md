# Product and engineering review

22 December 2026 · Baseline `01f0793`

## Who this is for

Legal AI connects clients in India to an advocate and keeps a shared matter file from consultation through hearings. The full application combines a directory, private practice work, client communications, reminders, drafting, review and research. A separate early-access build serves public pages, guides and signup. The latter cannot run the practice workflows.

The first audience to serve exceptionally well is a small litigation practice and its clients. For an advocate heading to court, the key question is “Which hearings need my attention and what am I waiting for?” For a client it is “What do I need to send, to whom, and by when?” A shared answer is measurable. Chat quality alone cannot tell us whether a deadline was preserved, a document arrived or the right person saw it.

## Competitive landscape

These benchmarks come from vendor descriptions. They establish advertised capabilities. No comparative accuracy, market share or customer adoption was measured.

| Product | Capability to learn from | Implication for Legal AI |
| --- | --- | --- |
| [Clio](https://www.clio.com/features/task-management/) | Practice task tracking, reports and reusable task lists with relative deadlines | Make pending work easy to find. Then add lawyer-owned checklists and reviewed changes to dates when a hearing moves. |
| [MyCase](https://www.mycase.com/features/client-portal/) | Clients can follow progress, exchange documents, manage tasks and pay invoices in a portal | Give each request a direct action on a small screen. Track receipt separately from lawyer acceptance in a later iteration. |
| [Provakil](https://provakil.com/case-management) | Indian court listings, orders, cause lists and alerts | Court coverage matters locally. Offer a source and a confirmation step for dates now. Evaluate permitted data feeds by court and measure missed and duplicate events before offering synchronization. |
| [LEAP UK](https://community.leap.co.uk/s/article/How-Matter-Activity-Recording-Works-UK) | Records matter activity and supports review of billable time | Evaluate accounting exports and optional time capture with firms. Recording a task completion is insufficient evidence of time billed. |
| [Harvey](https://www.harvey.ai/platform/knowledge) | Research with selectable sources, jurisdiction controls and citations that open underlying materials | Answer questions about current work directly from authorized records. For research, measure source coverage and citation accuracy independently with qualified reviewers. |

## What changed and why

| Observed problem | Change in this release | How to verify |
| --- | --- | --- |
| Requests lived inside individual matters. Short dashboard lists could conceal work. | A practice task list and a separate client To do page provide scoped totals, search, filters, pagination and links to the matter. Hearing prep groups work around the next 14 days. | `e2e/tasks.mjs` and the large-list tests in `backend/tests/test_task_database.py` |
| An omitted date became a null update during validation. This could reject client completion or erase a deadline. | PATCH preserves omitted fields. Updates lock the task row. Completion and cancellation stop pending reminders. Reopening and date changes replan eligible client reminders. | Request contract, reminder lifecycle and repeat-completion tests |
| Internal steps could appear in client case details. Uploads could reference the wrong request. | Apply viewer rules before limiting results, build client steps from shared records and validate the document request against the case, client and practice. | Cross-user visibility and mismatched upload tests, then the two-browser journey |
| A suggested date can be mistaken for a confirmed appointment. | The review link identifies the uploaded document. The form requires a time and explicit save. The optional 24-hour task suggestion is a scheduling convenience. | Run the task journey with `CHECK_EXTRACTION=1` |
| Full application code loaded for public visitors. Temporary refresh failures could look like logout. | Load authenticated routes on demand. Retain the session hint on temporary failures, offer retry and serialize rotating-cookie refreshes in browsers supporting Web Locks. | Compare the production build output and run `e2e/session.mjs` |
| Disabling demo seeding left existing demo accounts accessible. Key rotation could leave a stale keyword index. | Disable demo authentication with demo mode, enforce production settings, limit request logging and rebuild affected keyword indexes during field rotation. | Production settings tests and PostgreSQL rotation test with the old key removed |

The access changes follow the [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html). The proxy limits routine access logs to route groups and operational fields, consistent with [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html). Review platform and proxy error logs separately.

## Architecture and measurements

Keep FastAPI and PostgreSQL as the transactional system of record. Authorization, task writes, reminder changes and timeline events belong in the same transaction. Redis delivers live updates and queued work. Database reads recover current state after reconnect. The task search service uses filtered SQL counts and only decrypts descriptions on the selected page. Two composite indexes serve client and practice lists.

Local measurements used a Docker PostgreSQL instance with 10,000 synthetic practice tasks, 25 rows per page, one warm-up and 30 sequential reads per query. The transaction was rolled back. These timings cover the Python read service and database, excluding HTTP, simultaneous users and rendering.

| Query | Median | 95th percentile |
| --- | ---: | ---: |
| Open, first page | 17 ms | 21 ms |
| Substring search, 1,111 matches | 51 ms | 58 ms |
| Overdue, page 30 | 12 ms | 17 ms |

With the full app flag, the Vite `FullApp` chunk decreased from about 105 KB to 41 KB gzip. The separate entry chunk remains about 83 KB gzip. Authenticated pages and the optional 3D scene have separate downloads. These are asset sizes, not measured page-load times.

## Next decisions and launch gates

1. **Before real matters** — Confirm practice-wide lawyer and staff access fits the pilot. Add matter-level restrictions where needed, multifactor sign-in, independent access review, retention and deletion procedures, and restore drills covering database, files and keys. Review terms for speech, AI, analytics and relay providers. The repository has no top-level license file. The owner should choose redistribution terms.
2. **Pilot with consenting practices** — Measure median request-to-upload time, the share of hearing days with overdue requests, stale reminders after rescheduling and the share of suggested dates corrected before saving. Track views and outcomes with aggregate counts. Exclude messages, document content and client names from product analytics.
3. **Reliability under growth** — Exercise concurrent tenants, interrupted workers and queue backlogs. Test replay and duplicate delivery, move critical after-commit work to a durable outbox, and test shared storage before running multiple hosts. Profile deep pagination and substring searches at the intended tenant size before introducing more indexes.
4. **Expand with evidence** — Trial advocate-reviewed templates, an explicit document approval state, and source-linked court imports. Evaluate extraction and citations on held-out orders per language and jurisdiction. Test external relay calls across restricted networks. Expand beyond India only with local calendar, time zone, language, legal-content and privacy reviews.

The current hearing view counts all open work on a case for each appearance. An advocate must decide which tasks apply, confirm hearing dates and review deadlines after a change. There is no automatic court synchronization or statutory deadline computation. The global leadership goal needs comparative user research and operating results.
