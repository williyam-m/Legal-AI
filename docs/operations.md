# Operations

## Upgrading an existing workspace

Back up PostgreSQL, uploaded files and the separate encryption keys first. For `0014`, pause the previous API and workers, build the new images, run `docker compose run --rm --no-deps api migrate` with PostgreSQL available, then start the updated API, worker and web services. The API entrypoint also runs migrations on startup. Check `/api/health/ready` and worker logs before resuming use. Existing deadlines and hearing dates stay unchanged. Downgrading to `0013` drops contracts, shared templates, workflow runs, dispatches, file labels, annotations and watch settings. Restore a matching backup to recover that information.

See [practice operations](practice-operations.md) for renewal notifications, court provider configuration, opt-in monitoring, access rules and record retention.

## Configuration (`.env`)
Created by `./scripts/bootstrap.sh` from `.env.example` with random secrets (never overwrites an existing file).

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development` or `production` (production enforces strong secrets and secure cookies, hides API docs) |
| `SECRET_KEY`, `ENCRYPTION_KEY` | Separate signing and encryption secrets, each at least 32 characters in production. Protect and back up the encryption key separately. |
| `ENCRYPTION_PREVIOUS_KEYS` | Comma-separated old encryption keys, still readable during a key rotation (empty normally) |
| `PUBLIC_BASE_URL`, `CORS_ORIGINS`, `COOKIE_SECURE` | Public URL, allowed browser origins, `Secure` cookies (true behind HTTPS) |
| `FORWARDED_ALLOW_IPS` | Trusted proxy IPs for Uvicorn, default `127.0.0.1`. Supply the actual trusted web proxy address in Docker so API rate limiting sees the original clients. |
| `RATE_LIMITS_ENABLED` | Defaults to true. Required in production. |
| `POSTGRES_*`, `REDIS_PASSWORD`, `*_PORT` | Data services (bound to 127.0.0.1) |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any OpenAI-compatible endpoint; default local Ollama `qwen2.5:3b` |
| `WEB_SEARCH_URL` | Leave unset in Compose for the bundled search service. Set an empty value to disable public research or supply an HTTPS SearXNG search endpoint. |
| `EMBED_MODEL`, `EMBED_DIM` | Embedding model and size (`bge-m3`, 1024). Changing the size requires a migration |
| `STT_MODEL`, `TTS_ENABLED` | Speech-to-text model size; text-to-speech on/off |
| `STUN_URLS`, `TURN_URLS`, `TURN_STATIC_AUTH_SECRET` | Call connectivity (Metered Open Relay by default) |
| `TURN_USERNAME`/`TURN_CREDENTIAL` or `METERED_DOMAIN`/`METERED_API_KEY` | Alternative TURN credentials |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional Google Calendar sync. Redirect URI: `${PUBLIC_BASE_URL}/api/calendar/google/callback` |
| `DEFAULT_STATE`, `DEFAULT_DISTRICT` | Home location the directory opens on for visitors (any Indian state and district) |
| `DEMO_PASSWORD` | Demo accounts share this public password. Set `DEMO_MODE=false` to skip seeding them and block existing demo users. |

## Running

```bash
ollama pull qwen2.5:3b && ollama pull bge-m3
./scripts/bootstrap.sh
docker compose up -d --build
```
Start-up order: postgres & redis (healthy) → `models` downloads speech models into a volume (best effort) → `api` runs migrations, seeds guides + demo data (idempotent) and serves → `worker` and `web`.

Development: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d` mounts the backend code with auto-reload (polling, so it works on macOS VMs). Frontend: `cd frontend && npm install && npm run dev` → http://localhost:5181 (proxies `/api` to :8100).

## Public web search

The default Compose stack starts a digest-pinned SearXNG service on a separate network with the API. It has no host port, database credentials or access to uploaded files. Its [configuration](../infra/search/settings.yml) enables DuckDuckGo and Bing. The image replaces the template secret at startup. Container logging is disabled because upstream errors can contain query terms.

For an upgrade, rebuild the API image with `docker compose build models` and the web image with `docker compose build web`. Start the stack with `docker compose up -d`. No additional database migration or search key is needed. Outside Compose the API defaults to disabled. A custom instance must accept [SearXNG form POST requests with JSON output](https://docs.searxng.org/dev/search_api.html) over HTTPS, without redirects, query parameters or credentials in the URL.

Only an explicit public search sends terms and filters to search engines. The configured language model receives the query and selected public excerpts. The application does not save search history in the database. Review the logging and retention practices of any external providers. To stop search requests, set `WEB_SEARCH_URL=` and recreate the API.

Check the service with `docker compose ps websearch` and a public query under **Research → Web search**. Results depend on network access and engine availability. An incomplete search can still yield usable links. Check the model if links appear without a summary. Workspace research remains available during external outages.

## Seeding
`docker compose exec api python -m app.seed.run` (`--no-demo` for guides only). Demo accounts: clients `ravi.kumar@demo.legalai.in`, `divya.s@demo.legalai.in`; lawyers e.g. `karthik.subramanian@demo.legalai.in`, `priya.raman@demo.legalai.in` (all with `DEMO_PASSWORD`). Ravi has an active cheque-bounce case with Adv. Karthik, including a hearing, tasks and planned reminders.

## Testing & verification

Use a disposable seeded database. Install both JavaScript projects with `npm ci --prefix frontend` and `npm ci --prefix e2e`, then run `cd e2e && npx playwright install chromium` in a subshell. Use a current Node 22 release. Browser tests assume the default demo password. Set `BASE` to the local web origin. The smoke and WebRTC suites use local models and speech assets. Run the page walk and overflow checks separately because both reload protected pages repeatedly from a single address. Set `SHOTS` to a temporary directory to keep screenshots outside the checkout.

[Application checks](../.github/workflows/checks.yml) builds both app modes, starts fresh containers without downloading models, runs the database suite, and exercises sessions, tasks and rule-based date extraction. Local live calls and speech tests complement those checks.

| Check | Command | Covers |
|---|---|---|
| API smoke test | `docker compose exec api python tests/smoke_api.py` | Directory & filters, sign-up, consultation, acceptance, assistant chat reply, case/hearing/task/stage, reminder planning, slot booking, ICS feed, document OCR & extraction, guides, streamed chat bar, TURN credentials, assistant-answered call, dashboards, settings, preview, activity, notifications, TTS → STT round trip |
| Page walk | `cd e2e && BASE=http://localhost:5180 npm run pages` | Every public, lawyer and client page (desktop + mobile, light + dark); fails on console errors, 404s and 5xx; screenshots in `e2e/shots/` |
| Python and database tests | `docker compose exec -T -e LEGALAI_TEST_DB=1 api python -m pytest -q -p no:cacheprovider -o asyncio_default_fixture_loop_scope=function` | Request validation, permissions, deadlines, reminders, dashboard totals, encryption and rotation. Omit the opt-in flag to skip database tests. |
| Client and practice workflow | `cd e2e && BASE=http://localhost:5180 CHECK_EXTRACTION=1 npm run tasks` | IST deadlines, case picker, reminder actions, scoped AI answers, uploads and source review. Requires the worker and a seeded hearing within 14 days. |
| Practice tools | `cd e2e && BASE=http://localhost:5180 npm run practice` | Board, evidence, file review, team ownership, signing and billing |
| Practice operations | `cd e2e && BASE=http://localhost:5180 npm run operations` | Use a disposable seeded workspace with a worker. Covers client isolation, contracts, private notes, ZIP, workflows, templates, dispatches, docket, citation reports and tracked changes. |
| Web research | `cd e2e && BASE=http://localhost:5180 npm run research` | Intercepts external searches and checks request isolation, filters, citations, clipboard, desktop and mobile views and fallback states. |
| Hearing changes | `cd e2e && BASE=http://localhost:5180 npm run hearings` | Two device time zones, private and client tasks, fixed dates, adjournment, stale edits, mobile and dark mode |
| Preparation benchmark | `docker compose exec -T -e LEGALAI_TEST_DB=1 api python -m scripts.benchmark_preparation` | Creates 10,000 tasks in a temporary transaction and checks visibility counts. Measures 30 warm service calls per scenario and rolls back. Excludes HTTP and browser rendering. |
| Session recovery | `cd e2e && BASE=http://localhost:5180 npm run session` | Simulated throttling, concurrent tabs, cookie expiry |
| Long content | `cd e2e && BASE=http://localhost:5180 npm run overflow` | Responsive layouts under stretched user-entered text |
| Public build | `cd e2e && npm run early-access` | Separate Vite preview with signup intercepted by Playwright, redirects and guide search |
| Landing motion | `cd e2e && BASE=http://localhost:5180 npm run motion` | Each landing page on desktop, mobile and dark: the 3D scene renders, the hero and step strip stay pinned, progress follows the scrollbar forwards and backwards, every scroll block finishes in place, no sideways scrolling, and reduced motion shows all content |
| Live journeys | `cd e2e && BASE=http://localhost:5180 npm run live` | Two browsers: presence, live chat, read receipts, peer-to-peer WebRTC call with audio, hang-up, video call with screen sharing, live transcript docked above the controls and draggable, minimise / expand, Document Picture-in-Picture pop-out and return, assistant-answered call with a spoken/typed turn, call log |

### Local relay test

Use the optional relay overlay on a disposable local stack with speech models. Keep the secret in the same shell while managing this stack. The overlay disables external STUN and TURN services and publishes a local TCP listener on loopback. Both browser peers run on this host.

```bash
export LOCAL_RELAY_SECRET="$(openssl rand -hex 32)"
docker compose -f docker-compose.yml -f docker-compose.relay.yml up -d --build
docker compose exec -T web nginx -s reload
BASE=http://localhost:5180 RELAY_ONLY=1 npm run --prefix e2e live
```

The browser test requires a selected relay candidate for audio and video. Run it again without `RELAY_ONLY` to exercise normal candidate selection. Use a separate, authenticated, publicly reachable TURN service and real networks for staging.

### Restore rehearsal

Use the image matching the backup schema. Quiesce writers for a consistent PostgreSQL dump, uploads snapshot and count report. Preserve the encryption keys separately. Run the following in the source Compose project while writes are stopped. The command overrides the API launch command so migrations, encryption jobs and seeding do not run.

```sh
docker compose run --rm --no-deps -T api python -m scripts.verify_restore > before.json
```

Restore the database and files to a separate project with isolated volumes, no external integrations and only PostgreSQL running. Configure the original keys, verify the database and uploads paths, then run the same command there with output redirected to `after.json`. Require both checks to exit successfully and compare the two reports with `cmp before.json after.json`. Keep the reports with the backup.

The checker runs a read-only transaction, counts rows by application table and checks all populated encrypted fields, document lengths and checksums, audio file decryption and task links. It reports only aggregate counts on success. Allow time for a full scan. Use an isolated copy for fault tests such as a missing uploads directory or missing key. Matching counts alone cannot prove that all data is identical. Open a sample matter and file in a separate, offline rehearsal before resuming service.

## Troubleshooting
* **Assistant replies are generic / slow**: check `curl localhost:11434/api/tags` lists both models. Without a model the product still works with rule-based replies and extractive answers.
* **Voice unavailable**: the `models` service could not download speech models (network). They are retried on first use; check `docker compose logs models`.
* **Calls connect but no audio across networks**: confirm `/api/calls/ice` returns a `turn:` server; set Metered credentials if the open relay is blocked.
* **Live updates stop**: the browser reconnects automatically; check Redis health and the API logs for `realtime listener`.
* **Reminders not sent**: check `docker compose logs worker`; outreach in quiet hours is deferred until they end.

## Production checklist

* Set `APP_ENV=production`, `DEMO_MODE=false`, `COOKIE_SECURE=true` and `RATE_LIMITS_ENABLED=true`. Use HTTPS origins for `PUBLIC_BASE_URL` and every `CORS_ORIGINS` entry. Keep `VITE_EARLY_ACCESS_MODE=false` for the authenticated workspace. Isolate production storage from development and demo volumes.
* Terminate TLS in front of the web service and restrict direct API access. Configure trusted client IP handling at every proxy. Nginx overwrites forwarded addresses with its peer by default. If another load balancer precedes it, configure the real IP module for that trusted hop. Verify distinct client IPs reach rate limiting. Never trust arbitrary forwarded headers.
* Use fresh random signing, encryption, database and cache secrets. Replace public TURN settings with private relay credentials. Exercise calls across real networks, OAuth redirects and any external signup provider in staging.
* Run migrations with a single writer before starting additional workers or replicas. Migration `0005` builds two ordinary indexes and can block writes on large tables. Rehearse it against a restored copy and schedule a maintenance window. Downgrading to `0004` removes only those indexes.
* Back up PostgreSQL, uploads and all needed encryption keys. Verify restoration with test records. To rotate, pause writers, retain the old key in `ENCRYPTION_PREVIOUS_KEYS`, set a new `ENCRYPTION_KEY` and start one API instance. Inspect startup results, search and open existing files. Check integrations separately, including calendar credentials and feed links, before retiring old keys. Preserve keys for historical backups.
* Protect database and volume access independently. Some metadata and vectors remain readable. Review access and error logs in infrastructure outside this repository. Monitor readiness at `/api/health/ready`, job backlog, delivery failures and storage availability. Test shared file storage and concurrent load before scaling to multiple hosts.
