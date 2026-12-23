# Architecture

## Overview

```
 Browser (React SPA)
   │  HTTPS: REST (/api/*)  ·  WebSocket (/api/ws)  ·  WebRTC media (peer-to-peer, TURN fallback)
   ▼
 web (nginx) ── serves the SPA, proxies /api and the WebSocket to the API (no buffering, for streams)
   │
   ▼
 api (FastAPI, uvicorn) ──────────────┐
   │  SQLAlchemy (async)             │ publish events / enqueue jobs
   ▼                                 ▼
 PostgreSQL 16 + pgvector        Redis 7  ── pub/sub (live events), presence, rate limits, job queue
   ▲                                 │
   │                                 ▼
 worker (arq) ── assistant replies, reminders & reminder calls, OCR/extraction, memory indexing,
                 case briefs, call summaries, Google Calendar sync, periodic sweeps
   │
   ▼
 Ollama (host) ── OpenAI-compatible API: chat model (qwen2.5:3b) + embeddings (bge-m3)
 Speech (in-process) ── faster-whisper (speech-to-text), Piper voices (text-to-speech: en, hi, ta, …)
 Metered Open Relay ── STUN/TURN for calls when a direct peer-to-peer path fails
```

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| API | Python 3.11, FastAPI, Pydantic v2 | Async I/O, validation, OpenAPI |
| Data | PostgreSQL 16 + pgvector, SQLAlchemy 2 (async), Alembic | Relational integrity + vector search in one store |
| Cache / queue / realtime | Redis 7, arq | Pub/sub fan-out across processes, presence, rate limits, background jobs |
| AI | LangChain (`langchain-openai`), LangGraph | Model-agnostic chat calls; the inbound assistant is a LangGraph state machine |
| Models | Ollama (local): `qwen2.5:3b` chat, `bge-m3` embeddings (1024-d) | Runs offline on a laptop; any OpenAI-compatible endpoint works |
| Retrieval | Hybrid search: pgvector cosine (HNSW) + Postgres full-text, fused by reciprocal rank | Robust when the embedding service is down (keyword path still works) |
| Documents | pypdf, pypdfium2, Tesseract OCR (eng + tam + hin), python-docx | Typed PDFs, scans, photos and Word files |
| Speech | faster-whisper (`base`, int8 CPU), Piper TTS | Local, multilingual |
| Calls | WebRTC (browser), signalling over the app WebSocket, Metered Open Relay TURN | Media stays peer-to-peer whenever possible |
| Frontend | React 19, React Router 7, Vite, lucide icons, plain CSS design system | Small bundle, no UI framework lock-in |
| Landing motion | three.js (lazy-loaded), a tiny scroll engine (`lib/scroll.js`) + CSS custom properties | Scroll-scrubbed 3D without an animation framework; three.js only loads on landing pages |
| Web research | SearXNG on a separate network shared with the API | Public queries and result excerpts stay separate from matter retrieval and workspace chat |
| Infra | Docker Compose with postgres, redis, models (one-shot), websearch, api, worker and web (nginx) | One command to run |

## Design principles

* **Modules by feature.** Each feature has its own package under `backend/app/modules/<feature>/` with `models.py` (tables), `schemas.py` (request bodies), `service.py` (business logic) and `router.py` (HTTP). Routers are thin; services own transactions only through the caller.
* **Graceful AI degradation.** Every model call returns `None` on failure and the caller falls back to deterministic behaviour (keyword intent rules, extractive answers, rule-based case briefs). A failing model is skipped for a short cool-down. Facts the assistant states (dates, stages, slots) always come from the database, never from model output.
* **After-commit side effects.** Live events and job enqueues are registered with `publish_after_commit` / `enqueue_after_commit` and run only once the transaction commits, so receivers never see uncommitted state and rolled-back work never leaks.
* **IST everywhere in the UI, UTC in storage.** Naive inputs are interpreted as Indian Standard Time.
* **Plain language.** No technical terms in the UI; stages carry client-facing descriptions.

## Multi-tenancy

A *tenant* is a legal practice (solo chambers or firm). Lawyers belong to a tenant through `tenant_members`; every practice-owned row (cases, hearings, tasks, documents, conversations, calendar events, memory items, assistant logs, outreach) carries `tenant_id`. Access rules:

* Lawyers see rows where `tenant_id` = their tenant (from the authenticated principal, never from the request).
* Clients are platform-wide users; they see only rows tied to them (`client_id`) and only `visibility = 'client'` content (internal notes, private documents and internal timeline entries are hidden).
* A lawyer can act on a client only if that client has an engagement with the practice (`require_client_of_tenant`).
* Memory search is always scoped by tenant, and by case/client; clients only retrieve client-visible items.

## Backend folder structure

```
backend/
├── Dockerfile, requirements.txt, alembic.ini
├── alembic/                    migrations (initial schema)
├── scripts/entrypoint.sh       roles: api | api-dev | worker | migrate | seed | test
├── tests/smoke_api.py          end-to-end API smoke test
└── app/
    ├── main.py                 app factory: middleware, error handlers, routers, realtime hub
    ├── models.py               imports every ORM model (metadata for Alembic and jobs)
    ├── core/                   config, database, deps (auth principal, role guards), errors, jobs,
    │                           logging, middleware (security headers), ratelimit, realtime (WS hub,
    │                           presence, pub/sub), redis, security (argon2, JWT, Fernet), storage
    │                           (uploads + signed URLs), text, timeutil
    ├── ai/                     llm (LangChain chat, JSON mode, streaming, cool-down), embeddings, chunking
    ├── modules/
    │   ├── auth/               register, login, rotating refresh tokens, invitations, profile
    │   ├── tenants/            practice + membership tables
    │   ├── lawyers/            profiles, directory search, reviews, practice settings
    │   ├── engagements/        consultation requests, accept/decline, clients overview, add client
    │   ├── cases/              cases, stages, hearings, tasks, notes, timeline
    │   ├── calendar/           events, free slots, booking, ICS feed, Google Calendar sync
    │   ├── chat/               conversations, messages, voice notes, read receipts, typing
    │   ├── calls/              WebRTC signalling, TURN credentials, assistant-handled calls, call log,
    │   │                       live voice (`live.py`: streamed speech, captions, barge-in)
    │   ├── studio/             drafting (templates, versions, client approval, Word export), review
    │   │                       (playbooks, tables, comparison, translation, chronology), cited research
    │   ├── documents/          upload, OCR, classification, information extraction, sharing
    │   ├── memory/             case memory (hybrid search) and rolling case briefs
    │   ├── knowledge/          Indian-law guides (seeded content), retrieval, grounded answers
    │   ├── assistant/          config, agent (LangGraph), inbound chat, outbound dispatch, planner,
    │   │                       copilot (AI chat bar), date/time understanding (`when.py`)
    │   ├── notifications/      in-app notifications
    │   ├── voice/              speech-to-text, text-to-speech, model download
    │   ├── india/              catalog (areas, courts, case types, process tracks, law map), locations
    │   ├── dashboard/          home screens
    │   ├── realtime/           WebSocket endpoint
    │   └── health/             liveness, readiness, public meta
    ├── workers/                arq tasks + worker settings (cron sweeps)
    └── seed/                   demo lawyers, clients and a sample matter
```

## Frontend folder structure

```
frontend/
├── Dockerfile, nginx.conf, vite.config.js, index.html
└── src/
    ├── main.jsx, App.jsx               routes (public, /lawyer/*, /client/*) and role guards
    ├── lib/                            api (token + refresh), auth context, realtime (WS), hooks,
    │                                   format (IST dates), voice (recording, STT/TTS playback),
    │                                   liveCall (mic → 16 kHz PCM stream, chunked playback, barge-in)
    ├── components/                     Shell (sidebar, notifications), PublicLayout, AIChatBar,
    │                                   Calls (WebRTC + assistant call UI), Documents, LocationPicker,
    │                                   LawyerCard, Voice buttons, ui (modal, toast, markdown, …)
    ├── components/landing/             Scene3D (three.js scenes), Motion (ScrollHero, Rail, Tilt,
    │                                   ScrubHead, ScrubText, FeatureGrid, Points, CtaBand, Ticker)
    ├── pages/public/                   Home, ForClients, ForLawyers, Auth (sign in/up, invite)
    ├── pages/shared/                   Directory, LawyerProfile, Cases, CaseDetail, Calendar, Messages, Guides
    ├── pages/lawyer/                   LawyerHome, Requests, Clients, AssistantSettings, LawyerMisc,
    │                                   Drafts (drafting + client review pages), Review, Research
    ├── pages/client/                   ClientPages (home, my lawyers + booking)
    ├── lib/scroll.js                   Scroll-linked animation engine (progress → CSS variables / callbacks)
    └── styles/                         base.css (design tokens, light/dark), app.css, landing.css,
                                        motion.css (scroll-scrubbed 3D transforms)
```

## Security model

* Passwords: argon2id; timing-equalised failed logins; per-email failure lock-out (10 / 15 min) and per-IP rate limits.
* Sessions: 15-minute JWT access token kept in memory only; 30-day refresh token in an `httpOnly`, `SameSite=Lax` cookie scoped to `/api/auth`, rotated on every use with reuse detection (a replayed token revokes the whole family).
* Cookie-authenticated routes and WebSockets check supplied browser origins against explicit production origins. Same-host fallback applies in development. Clients without an Origin header are accepted. WebSockets authenticate in the first frame.
* Files: stored under server-generated paths, reads confined to the upload root, served via short-lived signed URLs with a sandboxing CSP. Aadhaar-like numbers are masked in extracted text.
* AES-256-GCM protects selected database fields and uploaded files. Names, case identifiers, task titles and other searchable metadata can remain readable. Case-memory keyword search uses a blind HMAC index. Rotation invalidates affected index entries in the same batch that rewrites the encrypted content. See [operations](operations.md#production-checklist) for rotation and restore procedures.
* Nginx and the API set frame, MIME and referrer protections. API responses use `no-store`. The proxy groups routine access logs by route without query strings. Postgres and Redis ports bind to loopback in the supplied Compose file.
* Selected English task prompts read the caller’s authorized task list directly. Other answers may use model generation and require review against sources. Assistant activity is available to the practice.
