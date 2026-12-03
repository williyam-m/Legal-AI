# Operations

## Configuration (`.env`)
Created by `./scripts/bootstrap.sh` from `.env.example` with random secrets (never overwrites an existing file).

| Variable | Purpose |
|---|---|
| `APP_ENV` | `development` or `production` (production enforces strong secrets and secure cookies, hides API docs) |
| `SECRET_KEY`, `ENCRYPTION_KEY` | Token signing; encryption at rest of all client/case data, files and integration tokens (back this key up - data is unreadable without it) |
| `ENCRYPTION_PREVIOUS_KEYS` | Comma-separated old encryption keys, still readable during a key rotation (empty normally) |
| `PUBLIC_BASE_URL`, `CORS_ORIGINS`, `COOKIE_SECURE` | Public URL, allowed browser origins, `Secure` cookies (true behind HTTPS) |
| `POSTGRES_*`, `REDIS_PASSWORD`, `*_PORT` | Data services (bound to 127.0.0.1) |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Any OpenAI-compatible endpoint; default local Ollama `qwen2.5:3b` |
| `EMBED_MODEL`, `EMBED_DIM` | Embedding model and size (`bge-m3`, 1024). Changing the size requires a migration |
| `STT_MODEL`, `TTS_ENABLED` | Speech-to-text model size; text-to-speech on/off |
| `STUN_URLS`, `TURN_URLS`, `TURN_STATIC_AUTH_SECRET` | Call connectivity (Metered Open Relay by default) |
| `TURN_USERNAME`/`TURN_CREDENTIAL` or `METERED_DOMAIN`/`METERED_API_KEY` | Alternative TURN credentials |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional Google Calendar sync. Redirect URI: `${PUBLIC_BASE_URL}/api/calendar/google/callback` |
| `DEFAULT_STATE`, `DEFAULT_DISTRICT` | Home location the directory opens on for visitors (any Indian state and district) |
| `DEMO_PASSWORD` | Password of seeded demo accounts (set `DEMO_MODE=false` to skip demo data) |

## Running

```bash
ollama pull qwen2.5:3b && ollama pull bge-m3
./scripts/bootstrap.sh
docker compose up -d --build
```
Start-up order: postgres & redis (healthy) → `models` downloads speech models into a volume (best effort) → `api` runs migrations, seeds guides + demo data (idempotent) and serves → `worker` and `web`.

Development: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d` mounts the backend code with auto-reload (polling, so it works on macOS VMs). Frontend: `cd frontend && npm install && npm run dev` → http://localhost:5181 (proxies `/api` to :8100).

## Seeding
`docker compose exec api python -m app.seed.run` (`--no-demo` for guides only). Demo accounts: clients `ravi.kumar@demo.legalai.in`, `divya.s@demo.legalai.in`; lawyers e.g. `karthik.subramanian@demo.legalai.in`, `priya.raman@demo.legalai.in` (all with `DEMO_PASSWORD`). Ravi has an active cheque-bounce case with Adv. Karthik, including a hearing, tasks and planned reminders.

## Testing & verification
| Check | Command | Covers |
|---|---|---|
| API smoke test | `docker compose exec api python tests/smoke_api.py` | 45 checks: directory & filters, sign-up, consultation, acceptance, assistant chat reply, case/hearing/task/stage, reminder planning, slot booking, ICS feed, document OCR & extraction, guides, streamed chat bar, TURN credentials, assistant-answered call, dashboards, settings, preview, activity, notifications, TTS → STT round trip |
| Page walk | `cd e2e && BASE=http://localhost:5180 npm run pages` | Every public, lawyer and client page (desktop + mobile, light + dark); fails on console errors, 404s and 5xx; screenshots in `e2e/shots/` |
| Encryption unit tests | `docker compose run --rm api test tests/test_crypto.py` | Field/file round trips, legacy plaintext, tamper detection, key rotation, column types, blind index |
| Landing motion | `cd e2e && BASE=http://localhost:5180 npm run motion` | Each landing page on desktop, mobile and dark: the 3D scene renders, the hero and step strip stay pinned, progress follows the scrollbar forwards and backwards, every scroll block finishes in place, no sideways scrolling, and reduced motion shows all content |
| Live journeys | `cd e2e && BASE=http://localhost:5180 npm run live` | Two browsers: presence, live chat, read receipts, peer-to-peer WebRTC call with audio, hang-up, video call with screen sharing, live transcript docked above the controls and draggable, minimise / expand, Document Picture-in-Picture pop-out and return, assistant-answered call with a spoken/typed turn, call log |

## Troubleshooting
* **Assistant replies are generic / slow**: check `curl localhost:11434/api/tags` lists both models. Without a model the product still works with rule-based replies and extractive answers.
* **Voice unavailable**: the `models` service could not download speech models (network). They are retried on first use; check `docker compose logs models`.
* **Calls connect but no audio across networks**: confirm `/api/calls/ice` returns a `turn:` server; set Metered credentials if the open relay is blocked.
* **Live updates stop**: the browser reconnects automatically; check Redis health and the API logs for `realtime listener`.
* **Reminders not sent**: check `docker compose logs worker`; outreach in quiet hours is deferred until they end.

## Production checklist
* `APP_ENV=production`, `COOKIE_SECURE=true`, HTTPS in front of `web`, real `PUBLIC_BASE_URL`/`CORS_ORIGINS`.
* `DEMO_MODE=false`; rotate all secrets; private TURN credentials.
* Keep `ENCRYPTION_KEY` in a secret store and back it up separately from the database. To rotate: move the current key to `ENCRYPTION_PREVIOUS_KEYS`, set a new `ENCRYPTION_KEY`, restart (data is re-encrypted on start), then clear `ENCRYPTION_PREVIOUS_KEYS`.
* Back up the `pgdata` and `uploads` volumes; run several API replicas safely (realtime fans out through Redis, jobs through the queue).
