# Feature workflows

## 1. Lawyer directory (India-first)
* `GET /lawyers` starts from the configured home location (`DEFAULT_STATE`/`DEFAULT_DISTRICT`); signed-in clients start from their own district. The location pill opens a state + district picker backed by the full list of Indian states/UTs and districts (`india/data/states_districts.json`).
* Filters: area of law, language, free-text (name, headline, bio, courts, city), sort (best match, rating, experience, lowest fee). If a district has no match the search widens to the state, then India, and the UI says so.
* Profiles show Bar Council enrolment, courts, languages, fees, reviews and live presence. Sample lawyer profiles are seeded in several states for evaluation (`DEMO_MODE`).

## 2. Engagement (two-way platform)
1. Client sends a consultation request → an `engagements` row (`requested`), the conversation is created with the request as its first message, and the lawyer is notified. The assistant may acknowledge it if the lawyer is away.
2. Lawyer accepts (optional welcome message) or declines (optional reason) from **Requests**. Accepted clients can chat, call, share documents and book meetings.
3. Lawyers can also **add clients** directly; new users get a 7-day invitation link (bound to the password hash so it stops working once used).

## 3. Case management
* Opening a case picks a **case type** from the catalog (e.g. Section 138 complaint, regular bail, mutual divorce, MACT claim, consumer complaint, writ, partition suit…). The type sets the practice area, default court type and **process track**: the ordered stages with plain-language explanations (criminal trial: FIR → investigation → bail → chargesheet → cognizance → documents → charges → evidence → statement of accused → defence → arguments → judgment → appeal; references use BNSS/BNS/BSA numbering).
* Moving a stage writes a timeline event, notifies the client and (if enabled) sends a case update through the assistant.
* **Hearings** create a mirrored calendar event and plan reminders. Recording an outcome (heard/adjourned) with a next date creates the next hearing automatically.
* **Tasks**: lawyer to-dos and client requests (documents, payments). Uploading a document against a client task completes it.
* **Notes**: private or shared with the client; can be dictated.
* **Timeline**: every significant event, filtered by visibility for clients.

## 4. Case-specific memory
* Every message, note, hearing, timeline event, ready document and assistant-handled call transcript is chunked and stored in `memory_items` (job `index_memory`) with an embedding and a full-text vector.
* Retrieval (`memory.search`) is hybrid: cosine similarity (HNSW) + full-text rank, fused by reciprocal rank; always scoped to the practice and to the case/client, and to client-visible items for clients.
* A rolling **case brief** (`case_memories`) is regenerated in the background (debounced) whenever the case changes; the lawyer version includes risks, the client version is plain-language. If the model is unavailable a rule-based brief is used.
* Lawyers can search a case's memory directly; the assistant and the chat bar use it to answer questions.

## 5. Chat
* One conversation per lawyer-client pair with live delivery, typing indicators, presence, read receipts ("Seen") and unread counts.
* **Voice notes** are recorded in the browser, stored, and transcribed in the background (faster-whisper, language auto-detected); a client's voice note is then answered like a typed message.
* Documents can be shared from the chat; they are processed like any upload.

## 6. Inbound assistant (chats and calls)
The assistant (`assistant/agent.py`) is a LangGraph state machine:

```
context → understand ─┬─ scheduling  (book / cancel / list appointments, offer slots)
                      ├─ case_info   (next hearing, case status, pending documents, case Q&A)
                      ├─ knowledge   (general Indian-law questions, grounded on the guides)
                      ├─ handoff     (take a message, call-back request, URGENT escalation)
                      └─ smalltalk   (greeting, fees, availability, thanks/bye)  → localize
```
* **Understanding**: replies to earlier offers ("2", "yes", "the first one", "naalai 4 mani") are resolved deterministically; otherwise the model classifies the message as JSON, with keyword rules as fallback. Dates and times are parsed by `when.py` (IST, day-first, English/Tamil/Hindi words).
* **Facts come from records**: hearing dates, stages, free slots and pending tasks are read from the database; only free-form answers are generated, grounded on case memory or the guides, and the model must answer `NOT_FOUND` rather than guess.
* **Language**: replies follow the client's script/language (Tamil, Hindi, …) via translation, keeping numbers and names intact.
* **When it answers chats**: conversation mode `on` always, `off` never, `auto` per the lawyer's settings: when away/busy/offline, outside office hours, or always; it stays silent if the lawyer is online and has replied in the last few minutes.
* **Calls**: if the lawyer is away/busy/offline (or settings say "answer every call") a client's call goes straight to the assistant; otherwise it rings the lawyer and the assistant takes over after the configured ring time or when declined. The browser records each utterance, detects silence, uploads it; the server transcribes, runs the agent with `channel="call"` (spoken phrasing) and returns the reply with synthesized audio. A summary is generated after the call and indexed into case memory.
* **Escalation**: keywords (arrest, custody, police, raid, urgent…) in a non-hypothetical message create a high-priority task and an urgent notification, and give the client basic rights information plus 112.
* Every action is logged in `assistant_actions` (visible under **My assistant → Activity**).

## 7. Outbound assistant (reminders and updates)
* The **planner** turns events into `outreach` rows using each lawyer's rules: hearing reminders (default: call, 48 h and 3 h before), appointment reminders (message, 24 h and 1 h), deadline reminders, document requests (immediately) and case updates. `dedupe_key` makes planning idempotent; changes to hearings/appointments cancel and re-plan; saving settings re-plans everything.
* The worker sweeps due outreach every minute. **Messages** are posted in the conversation and notified. **Calls** ring the client in the app (`assistant_outbound`); the assistant reads the reminder and asks "Will you be able to make it?" A "no" alerts the lawyer. Unanswered calls are retried (attempts/interval configurable) and finally sent as a message. Quiet hours are respected; text is rebuilt from live data at send time and skipped if no longer relevant.
* Lawyers can create custom messages/calls, send now or cancel from **My assistant → Reminders & calls**.

## 8. Configurable assistant
`AssistantConfig` (validated JSON per lawyer): on/off; persona (name, tone, languages, greeting with placeholders, extra instructions); chat mode; call mode and ring seconds; capabilities (share updates, share hearing dates, book appointments, answer legal questions, take messages, remind about documents); office hours and days; appointment length, buffer, notice, horizon, meeting types, auto-confirm; reminder rules per kind (channel + offsets), quiet hours, attempts, retry interval; escalation keywords. A **Try it out** panel dry-runs the assistant as any client without side effects.

## 9. AI chat bar ("Ask Legal AI")
Floating on every signed-in page (⌘/Ctrl + J), plus inline on case pages and the guides page. Answers stream (NDJSON). Context: Indian-law guides (+ old→new section mapping), the open case's memory when on a case page (client-visible only for clients), and for lawyers their 7-day agenda and open tasks. Voice input and read-aloud are built in; sources link to guides.

## 10. Speech (STT / TTS)
`/voice/transcribe` (faster-whisper, auto language) and `/voice/speak` (Piper voices: English, Hindi, Tamil, Telugu, Malayalam, Kannada, Marathi, Gujarati; browser speech as a fallback). Used for voice notes, dictating case notes and hearing outcomes, voice questions in the chat bar, read-aloud of answers/briefs/guides, and assistant calls.

## 11. Documents
Upload (PDF, images, Word, text; 20 MB; type checked by content) → background processing: text extraction (pypdf), OCR for scans/photos (Tesseract eng+tam), classification (FIR, chargesheet, court order, notice, agreement, ID…), field extraction (case/CNR/FIR numbers, sections, amounts in ₹ lakh/crore, dates, next date of hearing, courts, police stations; the model adds parties, deadlines and action items when available), summary, Aadhaar masking, memory indexing. A detected next date on a court order suggests a hearing to the lawyer.

## 12. Calendar
Lawyer calendar (agenda + month) with hearings, appointments, meetings, deadlines and busy blocks; clients see their hearings and appointments. Free-slot computation honours office hours, buffers, notice period, horizon and busy events (including Google busy times). Integrations: a private **ICS subscription feed** (works with Google/Apple/Outlook) and optional **Google Calendar sync**: events are pushed to Google, and Google events are imported as busy blocks (requires `GOOGLE_CLIENT_ID/SECRET`).

## 13. Calls (people)
WebRTC audio between lawyer and client. Signalling (offer/answer/ICE) is relayed over the app WebSocket only between the two parties of a live call. ICE servers: STUN plus TURN from Metered Open Relay (short-lived HMAC credentials from the static auth secret, or a Metered account API) so calls work across NATs. Calls have ringtones, mute, missed-call notifications and a call log; people-to-people calls are not recorded.

## 14. Dashboards & landing pages
* Lawyer home: today/next-7-days agenda, tasks, active cases, assistant status with one-tap availability (Available / In court / Away), stats.
* Client home: next hearing banner, cases with progress, to-do list, upcoming items.
* Public site: general landing (two journeys), **For clients** and **For lawyers** pages, a public directory, lawyer profiles and the "Know your rights" library. Black-and-white design system, light by default, dark mode toggle everywhere.

## 15. Scroll-linked 3D landing pages
All three landing pages use **scrubbed** animation: every motion is a pure function of scroll position, so it plays forwards and backwards with the scrollbar (no time-based reveals).
* **Engine** (`lib/scroll.js`): one passive scroll listener and one `requestAnimationFrame` loop. Each registered element gets a progress value 0→1 (modes `enter`, `through`, `leave`, `pin`), lightly smoothed. Elements marked `data-scrub` receive `--p` (linear) and `--e` (eased) CSS variables; JS consumers use `registerScrub` / `useScrub`.
* **3D hero** (`components/landing/Scene3D.jsx`): a pinned section (250 vh) with a three.js scene that follows its progress: scales of justice spinning into balance (home), a pile of case papers rising into an ordered timeline (clients), a courthouse building itself column by column (lawyers). three.js is code-split and loaded only on these pages; materials read the theme tokens and update on light/dark switch; rendering pauses off-screen; no WebGL → no scene.
* **Scroll blocks** (`components/landing/Motion.jsx` + `styles/motion.css`): headings that rise with a 3D hinge, product panels that tilt through the viewport while their content fills in, feature cards folding up from the floor, side lists swinging in, a statement whose words light up, a pinned horizontal **rail** of steps on a 3D arc, a scroll-driven ticker, and a call-to-action rising out of the page.
* **Accessibility**: `prefers-reduced-motion` removes pinning and shows every element in its final state; all content stays in the DOM and readable without JavaScript animation.
