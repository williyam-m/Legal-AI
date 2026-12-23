# Legal AI

**Legal help, simplified. Built for India.**

Legal AI connects people with the right advocate in their district and keeps both sides in step from the first consultation to the final order. Clients always know where their case stands. Lawyers run their whole practice from one workspace, with a personal AI assistant that answers clients, books meetings and sends reminders while they are in court.

- [Public site](https://legalai-in.vercel.app/) · [Full local workspace](#quick-start-run-it-locally) · [Documentation](docs/README.md)
- **Product Demo:** https://youtu.be/c4YbWMqTW9o

---

## Contents

- [Why Legal AI](#why-legal-ai)
- [Features](#features)
  - [For clients](#for-clients)
  - [For lawyers](#for-lawyers)
  - [The AI assistant](#the-ai-assistant)
  - [Across the platform](#across-the-platform)
- [How to use Legal AI](#how-to-use-legal-ai)
  - [As a client](#as-a-client)
  - [As a lawyer](#as-a-lawyer)
  - [Ask Legal AI (chat bar)](#ask-legal-ai-chat-bar)
- [Privacy and safety](#privacy-and-safety)
- [Documentation](#documentation)
- [Quick start (run it locally)](#quick-start-run-it-locally)
- [Tech stack](#tech-stack)

---

## Why Legal AI

Most people meet the legal system at the hardest moment of their lives. They don't know which lawyer to call, what an FIR or a court order means, or when they next have to be in court. Lawyers, meanwhile, spend their evenings returning calls, chasing documents and reminding clients about hearings.

Legal AI fixes both sides:

| Clients get | Lawyers get |
|---|---|
| Advocate profiles filtered by district and area of law | A steady stream of relevant consultation requests |
| A clear view of every case stage, hearing and to-do | Clients, cases, hearings, documents and calendar in one place |
| Reminders before every date, by message or a short call | An assistant that answers chats and calls when they're unavailable |
| Answers in their own language, day or night | Automatic hearing, appointment and document reminders |
| Plain-language guides to Indian law | Searchable case history and summaries |

---

## Features

See the hearing workflow in the full workspace. [Review preparation deadlines on desktop](docs/images/deadline-review.png) or [view a client's linked tasks on mobile](docs/images/client-hearings.png). Both screenshots use synthetic data.

### For clients

- **Find a lawyer near you**: browse advocates in any Indian state, union territory and district. Filter by area of law, language, experience and fee, and sort by best match, rating, experience or lowest fee. If your district has no match, the search widens to your state and then to all of India.
- **Trustworthy profiles**: Bar Council enrolment, courts of practice, languages, fees, reviews and live availability on every profile.
- **Consultation requests**: describe your problem in your own words. The lawyer accepts (or declines) and you're connected instantly.
- **Chat, voice notes, voice and video calls**: message your lawyer, send voice notes in Tamil, Hindi or English (written out automatically), share documents, and make voice or video calls in the app, with screen sharing and a live transcript (docked above the call controls, drag it anywhere) saved to your case. Minimise a call to a floating card or pop it out to picture-in-picture while you keep working.
- **Switch without starting over**: ask to move to another lawyer or the support team; your messages, documents, calls and case details go with you.
- **Book meetings**: pick a free slot for a phone call, video call or office visit; it lands in both calendars.
- **Track your case**: see the current stage of your matter on the real Indian court process (for example FIR → bail → chargesheet → trial, or a Section 138 cheque-bounce complaint), what it means, and what comes next.
- Open **To do** to see requests across your cases, filter by deadline, upload a requested document or reopen a completed task. **Hearing prep** shows attendance and pending requests for the next 14 days.
- Receive a message or a short automated call before a hearing or appointment when reminders are enabled. Hearing reminders reflect the attendance instructions your lawyer recorded.
- **Documents that read themselves**: upload an FIR, notice or court order (PDF, photo or scan) and key dates, case numbers, sections and amounts are picked out for you.
- **Know your rights**: practical guides on bail, arrest rights, divorce, tenancy, consumer complaints, cyber fraud and more, updated for the new BNS, BNSS and BSA, with old-to-new section mapping.

### For lawyers

- Use **Contracts** to review a specific version, collect internal approvals, record execution and follow renewal dates. **Workflows** turns a reusable plan into dated tasks with progress on the case.
- In **Cases**, compare a pasted cause list with saved CNRs and review court records. A configured provider supports optional daily checks. **Dispatches** tracks manually entered shipment updates and proof.
- Organize files with private labels and passage notes, download a case ZIP, save citation reports and export comparisons as Word tracked changes. The [practice guide](docs/practice-operations.md) explains how to use these tools and who can access each record.
- Open **Tasks** to search practice work and client requests, review overdue items and send a request directly from a hearing. **Hearing prep** flags calendar overlaps, outstanding documents and tasks due at or after the hearing. Times use IST.
- Check an extracted hearing date against the source file and enter a time in IST. Link preparation to a particular hearing or keep it on the whole case. When a hearing moves, review the original and proposed dates side by side. Only the deadlines you select will change.
- Open **Tasks → Review files** to accept a requested file or explain what needs correcting. While it waits for review, the client sees the submission as received and reminders pause.
- **Practice dashboard**: today's agenda, the next seven days, open tasks, active cases and one-tap availability (Available / In court / Away).
- **Consultation inbox**: new enquiries from the directory in one place. Accept with a welcome message, decline with a reason, or add clients yourself with a secure invitation link.
- **Clients and cases**: open a case from a catalogue of Indian case types (bail, criminal trial, Section 138, mutual-consent divorce, MACT claim, consumer complaint, writ, partition suit, and more). Each type comes with its court type and step-by-step process track.
- **Hearings**: record hearings and outcomes; an adjournment with a next date creates the next hearing automatically and re-plans reminders.
- **Tasks and notes**: your own to-dos, requests to clients (documents, payments), and private or shared notes, which you can dictate.
- **Case timeline and memory**: every message, note, hearing, document and call is kept with the case, searchable, with an always up-to-date case brief.
- **Smart documents**: OCR for scans in English, Tamil and Hindi; document type, case and CNR numbers, sections, amounts, courts, police stations and next hearing dates extracted; Aadhaar numbers masked. A next date found on a court order is suggested as a hearing.
- **Calendar**: month and agenda views of hearings, appointments, meetings, deadlines and busy blocks. Two-way Google Calendar sync, plus a private subscription link for Google, Apple or Outlook calendars.
- **Voice & video calls**: call clients from a chat or their page, turn the camera on or off, share your screen, and see live captions. Every call is transcribed, summarised and saved to the case memory and timeline.
- **Calls log**: every call with clients, including calls your assistant handled, with transcripts and summaries.
- **Team & handovers**: add lawyers and support staff to your practice, and hand a client to a colleague (and back) in one step. The conversation, call history, cases, documents, calendar entries and reminders move together, with a handover brief saved to the case file. Clients can ask to switch, too.
- **Drafting**: legal notices, agreements, bail applications, consumer complaints and affidavits from Indian templates, your own precedents or plain instructions. Names, dates, amounts and sections are filled from the case; anything missing is left as a highlighted blank. Edit with versions, rewrite a selected clause, draft in Indian languages, share with the client for approval and export to Word.
- **Review**: check agreements clause by clause against your playbook (with suggested wording you can apply to a draft), pull the same details from many documents into one table, compare two versions with a redline, translate side by side, and build a case chronology - every point linked to the exact text it came from.
- **Research** answers questions from the practice library, Indian-law guides, criminal law mappings and selected matters. Choose **Web search** for public sources, filter by website and time range, then inspect the excerpts behind the AI summary or copy the findings with links.
- **Client portal included**: clients see their stages, hearings and to-dos, so they call you less and trust you more.

### The AI assistant

Every lawyer gets a personal assistant that works exactly the way they configure it.

**Inbound: when you're busy, in court or offline**
- Answers client **chats** and **voice calls** in the client's language (English, Tamil, Hindi and more). On calls the client just talks, like a phone call: live captions while they speak, spoken replies that start right away, and they can interrupt at any time.
- Shares the next hearing, case stage and pending documents, straight from your records, never guessed.
- **Books appointments** into your free slots, respecting office hours, buffers and notice periods.
- Answers general questions about Indian law, grounded on the legal guides.
- Takes messages and call-back requests.
- **Escalates emergencies**: arrest, custody, police visits or same-day deadlines create an urgent alert and a task for you, and the client gets basic rights information and the 112 helpline.

**Outbound: keeping clients prepared**
- **Hearing reminders** (for example 48 hours and 3 hours before), **appointment reminders**, **deadline reminders** and **document requests**, by in-app message or an automated call.
- On reminder calls the assistant reads out the details and asks the client to confirm; a "no" alerts you.
- Unanswered calls are retried and then sent as a message. Quiet hours are respected, and reminders are re-planned whenever a date moves.

**Configurable per lawyer**
- Name, tone, languages, greeting and extra instructions.
- When it answers chats and calls (always, never, or only when you're away), and how long a call rings first.
- Exactly what it may do: share updates, share hearing dates, book appointments, answer legal questions, take messages, remind about documents.
- Office hours, appointment length, buffers, booking horizon, meeting types and auto-confirmation.
- Reminder channels, timings, quiet hours and retries; custom escalation keywords.
- A **Try it out** panel to test replies as any client, without sending anything.
- An **Activity** log of every action it took on your behalf.

### Across the platform

- **Ask Legal AI**: an AI chat bar on every signed-in page, aware of the open case, your schedule and Indian law.
- **Voice everywhere**: speak instead of typing (voice notes, dictated notes and hearing outcomes, voice questions) and listen to any answer, brief or guide read aloud in Indian languages.
- **Real-time**: live messages, typing indicators, read receipts, presence and notifications.
- **Encrypted**: messages, documents, voice notes, call transcripts, notes, drafts and case memory are encrypted at rest (AES-256-GCM, rotatable keys); calls are encrypted in transit (DTLS-SRTP).
- **India-first**: every state, union territory and district; Indian courts, case types and procedures; BNS/BNSS/BSA alongside IPC/CrPC references; IST dates; 13 Indian languages; emergency and legal-aid helplines.
- **Two separate workspaces**: a client app and a lawyer app, each designed for its own workflow; every practice's data is fully isolated.
- **Polished experience**: clean black-and-white design, light mode by default with a dark mode toggle, responsive on phones, and scroll-linked 3D landing pages.

---

## How to use Legal AI

### As a client

1. **Find a lawyer**: open **Find a lawyer**, choose your state and district from the location picker, pick an area of law (and optionally a language), and browse the results.
2. **Check the profile**: experience, courts, languages, fees and reviews. Use **Request a consultation** and describe your problem.
3. **Create your account**: sign up as a client (you can also do this first from **Get started**).
4. **Talk to your lawyer**: once they accept, open **Messages** to chat, send voice notes or documents, or tap the phone or camera icon for a voice or video call. If they're busy, their assistant replies and can book a time for you.
5. **Need someone else?** On **My lawyers**, choose **Ask to switch** to move to another lawyer or the support team. Everything you shared moves with you.
6. **Book a meeting**: from **My lawyers**, choose **Book a meeting**, pick a slot and the meeting type.
7. **Follow your case**: **Cases** shows the stage, what happens next, upcoming hearings and anything your lawyer needs from you. Upload requested documents right there.
8. **Stay on schedule**: **Appointments** lists hearings and meetings; you'll get reminders before each one.
9. **Learn your rights**: **Know your rights** has plain-language guides, and **Ask Legal AI** answers questions any time.

### As a lawyer

1. **Join as a lawyer**: sign up, then complete **Profile**: practice areas, courts, languages, fees, enrolment details and your district so clients can find you.
2. **Set up your assistant**: in **My assistant**, give it a name and tone, set office hours, choose what it may do, and set your reminder rules. Use **Try it out** to see how it will reply.
3. **Handle requests**: new enquiries appear in **Requests**. Accept or decline; accepted clients appear in **Clients**. You can also **add a client** yourself and they'll receive an invitation.
4. **Open cases**: from a client, choose **New case**, pick the case type and court. Move the case through its stages as it progresses; the client is kept informed.
5. **Add hearings and tasks**: reminders for the client are planned automatically. Record outcomes after each hearing; adjournments create the next hearing.
6. **Work with documents**: upload or receive documents; extracted details and summaries appear within moments.
7. **Connect your calendar**: in **Calendar**, connect Google Calendar or copy your subscription link into any calendar app.
8. **Go to court**: set your status to **In court**. Your assistant answers chats and calls, and everything it did is waiting in **My assistant → Activity** and **Calls** when you're back.
9. **Call by voice or video**: from a chat or a client's page, start a voice or **Video** call. Share your screen to walk through a document together; the call is transcribed live and the transcript and summary are saved to the case.
10. **Work as a team**: in **Team & handovers**, add lawyers or support staff (they get an invitation link). On a client's page, **Hand over** moves the client to a colleague with everything attached, plus your note; switch requests from clients appear there too.

### Ask Legal AI (chat bar)

Press **⌘ J** (Mac) or **Ctrl J** (Windows/Linux), or click **Ask Legal AI** in the corner of any signed-in page.

- On a case page it answers about that case ("What happened at the last hearing?", "Which documents are still pending?").
- Lawyers can ask about their schedule ("What do I have this week?").
- Anyone can ask about Indian law ("What are my rights if arrested?", "How does a cheque bounce case work?").
- Use the microphone to ask by voice and the speaker icon to hear the answer.

---

## Privacy and safety

- Clients see only their own matters; each practice's data is fully separated.
- Stored message bodies, uploaded files, voice notes, call transcripts, case notes and draft bodies are encrypted. Searchable metadata such as names, identifiers and task titles remains readable in the database. Calls use encrypted transport.
- Document links grant temporary access to anyone holding the link. Aadhaar-like numbers are masked in extracted text. Review original files separately before sharing.
- The assistant shares facts from the lawyer's records and general legal information only. Anything needing legal judgement goes to the lawyer.
- Every assistant action is logged for the lawyer.
- AI models run locally by default. Web search sends the terms you submit to external search engines. Keep client information out of public queries. The app leaves files, matter context and workspace history out of these requests.
- Legal AI provides general legal information and connects people with independent advocates; it is not a law firm and does not give legal advice.

---

## Documentation

The [technical documentation](docs/README.md) covers local setup, deployment and application workflows.

| Document | Contents |
|---|---|
| [Architecture](docs/architecture.md) | System design, tech stack, runtime components, folder structure, security model |
| [API](docs/api.md) | REST and WebSocket reference |
| [Database](docs/database.md) | Schema, relationships and indexes |
| [Features](docs/features.md) | End-to-end workflows for every feature |
| [Operations](docs/operations.md) | Configuration, running, seeding, testing, troubleshooting, production checklist |

---

## Quick start (run it locally)

**Prerequisites:** Docker with Compose, and [Ollama](https://ollama.com) running on the host.

```bash
# 1. Local AI models (chat + embeddings)
ollama pull qwen2.5:3b
ollama pull bge-m3

# 2. Create .env with strong random secrets (never overwrites an existing file)
./scripts/bootstrap.sh

# 3. Start the database, cache, speech models, web search, API, worker and web app
docker compose up -d --build
```

Open **http://localhost:5180**.

In the lawyer workspace, open **Research → Web search**. Compose includes the search service without a separate search API key. See [web search configuration](docs/operations.md#public-web-search) to disable external searches or connect a different instance.

With `DEMO_MODE=true` (the default in `.env.example`) the database is seeded with sample lawyers, clients and a case so you can explore straight away; the sample accounts are listed on the sign-in page (password from `DEMO_PASSWORD`). Set `DEMO_MODE=false` for a clean install.

| Service | URL |
|---|---|
| Web app | http://localhost:5180 |
| API | http://localhost:8100/api (interactive docs at `/api/docs` outside production) |

**Development with live reload**

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d   # backend with auto-reload
cd frontend && npm install && npm run dev                               # http://localhost:5181
```

**Tests**

Use a disposable seeded stack. The API and browser journeys create accounts, messages, files and tasks. Run the suites sequentially to stay within local rate limits. See [verification](docs/operations.md#testing--verification) for prerequisites.

```bash
docker compose exec -T -e LEGALAI_TEST_DB=1 api python -m pytest -q -p no:cacheprovider -o asyncio_default_fixture_loop_scope=function
docker compose exec api python tests/smoke_api.py
npm ci --prefix frontend
cd e2e && npm ci && npx playwright install chromium
npm run early-access
BASE=http://localhost:5180 npm run session
BASE=http://localhost:5180 CHECK_EXTRACTION=1 npm run tasks
BASE=http://localhost:5180 npm run practice
BASE=http://localhost:5180 npm run hearings
BASE=http://localhost:5180 npm run operations
BASE=http://localhost:5180 npm run research
BASE=http://localhost:5180 npm run overflow
BASE=http://localhost:5180 npm run pages                # every page as guest, lawyer and client (desktop + mobile)
BASE=http://localhost:5180 npm run live                 # two browsers: live chat, voice call, video call with screen sharing + transcript, assistant call
BASE=http://localhost:5180 npm run motion               # scroll-linked 3D landing pages (desktop, mobile, dark, reduced motion)
```

**Key configuration** (`.env`, see [operations](docs/operations.md) for the full list)

| Variable | Purpose |
|---|---|
| `LLM_BASE_URL`, `LLM_MODEL`, `EMBED_MODEL` | Any OpenAI-compatible endpoint (local Ollama by default) |
| `DEFAULT_STATE`, `DEFAULT_DISTRICT` | Location the lawyer directory opens on for visitors |
| `TURN_*`, `METERED_*` | Call relay servers for calls across restrictive networks |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Optional Google Calendar sync |
| `APP_ENV`, `COOKIE_SECURE`, `PUBLIC_BASE_URL` | Production hardening |

---

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic |
| Database | PostgreSQL 16 with pgvector (hybrid vector + full-text search) |
| Cache, queue, realtime | Redis 7, arq background workers, WebSockets with Redis pub/sub fan-out |
| AI and agents | LangChain, LangGraph (inbound assistant state machine), RAG over case memory and legal guides, prompt pipelines |
| Models | Ollama (local): `qwen2.5:3b` for chat, `bge-m3` for embeddings (any OpenAI-compatible endpoint works) |
| Documents | pypdf, pypdfium2, Tesseract OCR (English, Tamil, Hindi), python-docx, rule-based + model extraction |
| Speech | faster-whisper (speech-to-text), Piper (text-to-speech in Indian languages) |
| Calls | WebRTC voice/video and screen sharing with app-WebSocket signalling, STUN, and Metered Open Relay TURN fallback; live transcripts via faster-whisper |
| Calendar | Google Calendar API (OAuth), ICS subscription feed |
| Frontend | JavaScript, React 19, React Router 7, Vite, lucide icons, custom CSS design system |
| Landing motion | three.js (lazy-loaded) and a lightweight scroll-scrubbing engine |
| Infrastructure | Docker Compose (postgres, redis, models, api, worker, nginx web), asynchronous processing throughout |
