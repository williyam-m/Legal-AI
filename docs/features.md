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
* **Tasks** brings practice work and client requests together. Search by title, matter, number or client and filter by deadline, owner type or high priority. Clients see their own requests in **To do** and can upload a requested document, complete an item or reopen it.
* **Hearing prep** covers the next 14 days. Each appearance includes its linked open tasks and work for the whole case. Tasks for a different appearance stay separate. Clients see only their own requests. Practice users can inspect calendar overlaps and choose **Add task** on an appearance to link work to it. The 24-hour suggestion is editable.
* **Review preparation** opens when a practice user moves or ends a scheduled hearing with open linked work. Initially every due date stays fixed. Select individual tasks to edit their dates. Suggestions preserve the original time interval where possible. Verify deadlines against the order before saving. The system does no court-rule or holiday calculation. A stale review leaves the hearing draft available for copying.
* **Adjournments and outcomes** move open links to the next hearing when specified. Without a next date, open tasks return to the whole case. Completed tasks remain with their original hearing. Cancellation keeps open deadlines on the case.
* **Review files** lists submitted requests that require approval. The client sees **In review**. While waiting, the file stays in the open list and drops out of overdue counts and reminder planning. A practice user can accept a processed file or send it back with a reason.
* **Prepare me for the next hearing** reads the current listing, attendance and up to ten visible open tasks directly from the workspace. It links back to the case and works with the language model disabled. Outside a case, **When is my next hearing?** checks the client's cases, the lawyer's lead matters or the staff member's practice.
* **Date review** opens the suggested hearing date alongside a link to its original document. The advocate confirms the date and supplies a time in IST before saving.
* **Notes**: private or shared with the client; can be dictated.
* **Timeline**: every significant event, filtered by visibility for clients.

## 4. Case-specific memory
* Every message, note, hearing, timeline event, ready document, call transcript (assistant-handled and person-to-person voice/video) and handover brief is chunked and stored in `memory_items` (job `index_memory`) with an embedding and a full-text vector.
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
Floating on every signed-in page (⌘/Ctrl + J), plus inline on case pages and the guides page. Answers stream (NDJSON). Context: Indian-law guides (+ old→new section mapping), the open case's memory when on a case page (client-visible only for clients), and for lawyers their 7-day agenda and open tasks. Voice input and read-aloud are built in; sources link to guides. The mic button is a toggle: press to talk, press again (or Escape) to stop and insert the words; pressing it while the microphone is opening or while the words are being transcribed cancels. The speaker button works the same way: press to read aloud, press again (or Escape) to stop, including while the voice is still loading.

## 10. Speech (STT / TTS)
`/voice/transcribe` (faster-whisper, auto language) and `/voice/speak` (Piper voices: English, Hindi, Tamil, Telugu, Malayalam, Kannada, Marathi, Gujarati; browser speech as a fallback). Used for voice notes, dictating case notes and hearing outcomes, voice questions in the chat bar, read-aloud of answers/briefs/guides, and assistant calls.

## 10a. Live voice on assistant calls
When the assistant takes a call, the caller simply talks - no button to press per turn.
* The browser streams the microphone as 16 kHz mono PCM over `WS /api/calls/{id}/live` (AudioWorklet; ScriptProcessor on older browsers).
* The server detects where each utterance starts and stops (adaptive noise floor, hysteresis, 750 ms end-of-speech pause, short clicks ignored), sends **live captions** while the caller is speaking, and transcribes the full utterance when they stop (faster-whisper on raw samples; common silence hallucinations are filtered; the detected language is remembered for later turns).
* The reply comes from the same assistant as typed calls (bookings, case facts, escalation to the lawyer) and is **spoken sentence by sentence**, so playback starts before the whole answer is synthesised. Without server voices the browser's own speech is used.
* **Barge-in**: speaking over the reply stops playback at once and the assistant listens. A stricter threshold applies while the reply plays so echo doesn't interrupt it.
* The call screen shows **one live caption line** instead of a chat transcript: the caller's words as they speak (with a small "working" indicator once they stop), then the reply, revealed word by word in step with the voice. Long lines show their newest words. Turn-taking is shown by the level bars only - no "your turn"/"listening" prompts; words appear only for connecting, reconnecting, muted and call ended. The full transcript stays in the call log.
* **Type instead** pauses the microphone and discards unfinished speech. **Return to voice** restores the prior mute setting. The assistant still speaks typed replies. Browsers without streaming audio fall back to recorded turns (`POST /calls/{id}/assistant/turn`) with the same caption.

## 10b. Drafting
Lawyers draft notices, agreements, petitions, affidavits and letters at **Drafting**.
* **Templates**: built-in Indian formats (Section 138 cheque-dishonour notice, money demand notice, reply to a legal notice, 11-month residential rental agreement, mutual NDA, services agreement, regular bail application under BNSS, consumer complaint before the District Commission, general affidavit) plus the practice's own templates, written by hand or created from an uploaded precedent. Templates use `{{field}}` slots for facts and `{{ai.part}}` slots for passages the assistant writes.
* **From instructions**: any document type can be drafted from plain instructions; the assistant first asks for up to five missing facts.
* **Facts from the matter**: client, opposing party, court, sections, case number, amounts, FIR and police station are pre-filled from the case and its documents (each shows where it came from). The model writes only narrative passages; it never invents names, dates, amounts, sections or citations, and anything unknown is left as a visible blank `[● label]` listed in a "To fill" panel.
* **Editing**: in-browser editor with versioning (every save is a version; view, export, restore or compare any version), and **clause rewrite** - select text, say how it should change, and accept the redlined suggestion.
* **Language**: drafts can be produced in any supported Indian language.
* **Client approval**: share a version with the client, who reads and downloads it and approves or asks for changes (with notifications and case timeline entries both ways).
* **Finalise** and **export to Word** (.docx); a copy can be saved privately to the matter's documents and is indexed into case memory.

## 10c. Review
At **Review**, lawyers run background analyses on documents, drafts or pasted text. Results arrive by notification and every point links back to its source text.
* **Playbook review**: an agreement is split into clauses and checked against a playbook of standard positions (built in: commercial agreements, leases, NDAs - all Indian law; or the practice's own). Each point is In line / Deviates / Missing with a risk level, the supporting quote (verified word-for-word against the clause), and suggested wording. Points can be accepted, dismissed or - for drafts - **applied to the draft** as a new version.
* **Table review**: the same columns pulled from up to 15 documents into one grid (presets for commercial agreements, leases and case records, or custom columns). Each cell shows the quote and paragraph it came from; cells whose quote can't be matched exactly are marked for checking. Exports to CSV.
* **Compare versions**: clause-aligned comparison of two documents or draft versions with word-level redlines, substantive vs wording-only classification, grouping by topic (payment, liability, termination…), a short explanation of what each substantive change means, and a full-document redline. Exports a redlined Word file.
* **Translate**: paragraph-by-paragraph translation shown side by side, with paragraphs that may not have translated fully flagged; save the result as an editable draft or export to Word.
* **Chronology**: a dated list of events built from every readable document in a case plus its filing date and hearings, each linked to the sentence it was taken from. Exports to Word.

## 10d. Research
**Research → Workspace** uses the practice library, legal guides, criminal law mappings and optionally the practice's matters. Choose a matter, state and answer language. Select a numbered citation to read the passage. Follow-up questions can refer to earlier answers.

**Research → Web search** starts with an independent query. Search the public web or restrict results to a listed domain. Examples fill the form. Sending a search shares the entered terms with search engines, so omit confidential facts and personal details. Time filters reflect search engine estimates. The date of a result can differ from a judgment or commencement date.

Open any source by title. Select a number in the AI summary to highlight the cited search excerpt. **Copy with sources** includes the findings, links and search time. The summary uses excerpts only. Check the full judgment or enactment and any later treatment before relying on it. If the model is unavailable or the evidence is insufficient, the source list remains available.

## 11. Documents
Upload (PDF, images, Word, text; 20 MB; type checked by content) → background processing: text extraction (pypdf), OCR for scans/photos (Tesseract eng+tam), classification (FIR, chargesheet, court order, notice, agreement, ID…), field extraction (case/CNR/FIR numbers, sections, amounts in ₹ lakh/crore, dates, next date of hearing, courts, police stations; the model adds parties, deadlines and action items when available), summary, Aadhaar masking, memory indexing. A detected next date on a court order suggests a hearing to the lawyer.

## 12. Calendar
Lawyer calendar (opens on the month view, with an agenda view) with hearings, appointments, meetings, deadlines and busy blocks; clients see their hearings and appointments. Free-slot computation honours office hours, buffers, notice period, horizon and busy events (including Google busy times). Integrations: a private **ICS subscription feed** (works with Google/Apple/Outlook; the link is copied with a button and never shown on screen) and optional **Google Calendar sync**: events are pushed to Google, and Google events are imported as busy blocks (requires `GOOGLE_CLIENT_ID/SECRET`).

## 13. Calls (people): voice, video and screen sharing
WebRTC between the client and whoever handles them (lawyer or support staff). Signalling (offer/answer/ICE) is relayed over the app WebSocket only between the two parties of a live call. ICE servers: STUN plus TURN from Metered Open Relay (short-lived HMAC credentials from the static auth secret, or a Metered account API) so calls work across NATs; a failed connection gets one ICE restart before the call is dropped.
* **Voice or video**: start either from a chat, the client page or *My lawyers* (`POST /calls {media: "audio"|"video"}`). Video calls show the other person full screen with your own camera in a corner; either side can turn the camera on or off at any time (also during a voice call), and mute.
* **Screen sharing**: one tap replaces the outgoing camera track with the screen (no renegotiation), and back again when sharing stops (also when the browser's own "Stop sharing" is used). The other side is told so the shared screen is shown uncropped.
* **Live transcript**: when transcripts are on (*My assistant → Calls → Transcribe calls with clients*, on by default), each side's browser streams **its own microphone** (16 kHz PCM) to `WS /api/calls/{id}/transcribe` alongside the peer-to-peer media, so every line is attributed to the right speaker. Finished utterances are transcribed (faster-whisper), appended to the call's transcript and pushed to both sides as live captions (`call.caption`). Both sides see a *Transcribing* indicator; captions can be hidden. The latest two lines sit at the bottom of the call screen, just above the controls, and can be dragged anywhere (mouse, touch, or arrow keys once focused) so they never cover a face or a shared document.
* **Saved to the case**: after hang-up (with a short delay for the last lines) the transcript is summarised, indexed into case memory (searchable by the assistant and from the case's Search tab), added to the case timeline as "Call transcript saved", and logged. The call log shows the full transcript and summary to the practice.
* **Minimise and picture-in-picture**: *Minimise* (top-right of the call screen) shrinks the call to a draggable floating card - the other side's video, status, the latest caption, mute, expand and end - so you can keep using the app (open the case, read a document) while talking. *Pop out* moves the call into a **Document Picture-in-Picture** window (Chrome/Edge 116+) that stays on top of other apps and tabs; the page shows a pill to return. Browsers without Document PiP get standard video picture-in-picture, or the minimised card. Calls answered by the assistant always stay full screen.
* **Encrypted**: call media is encrypted in transit by WebRTC (DTLS-SRTP, also through TURN relays, which cannot read it); the call screen shows *Encrypted*. Transcripts and summaries are encrypted at rest (see §16).
* Ringtones, missed-call notifications and the chat's call entries ("Video call · 4 min") are unchanged.

## 13a. Team and handovers (lawyers ↔ support staff)
* **Team**: the practice owner adds colleagues from **Team & handovers** as *lawyers* or *support staff* (`users.role = staff`). New colleagues get an invitation link. Support staff work from the same workspace as lawyers (clients, cases, messages, calls, documents, calendar, drafting) but have no public directory profile.
* **Handover**: from a client's page, **Hand over** shows who handles the client now, what will move (messages, calls, cases, documents, open tasks, calendar entries) and the colleagues who can take over. On confirm, everything moves together in one transaction:
  * the conversation (all messages, voice notes, shared documents and call entries) becomes the new handler's thread; if they already had a thread with the client the two are merged, so the client keeps one continuous history;
  * active engagements, open cases they lead, the call log, upcoming appointments and hearing entries in the calendar (re-synced to Google if connected) and scheduled reminders;
  * a **handover brief** is assembled from case briefs, next steps and risks, next hearings, open tasks, recent conversation and calls, documents and the handing-over note, summarised by the model, saved as an internal note on every moved case (with a timeline entry) and indexed into the client's memory.
  * The client sees a system message in the same chat and a notification; the new handler gets a high-priority notification linking to the client.
* **Who may hand over**: the current handler or the practice owner. Hand-overs are blocked while a call with the client is in progress.
* **Client requests**: on *My lawyers* a client can **Ask to switch** (to anyone available, another lawyer or the support team, with a reason). The handler and the owner are notified; the request appears on the client page and on **Team & handovers**, where it is completed (pre-filtered to the requested kind of colleague) or declined. Clients can cancel a pending request.
* **History**: every handover is kept (from, to, when, what moved, note, summary and full brief) on the client page and under *Handover history*.


## 14. Dashboards & landing pages
* Lawyer home: today/next-7-days agenda, tasks, active cases, assistant status with one-tap availability (Available / In court / Away), stats.
* Client home: next hearing banner, cases with progress, to-do list, upcoming items.
* Public site: general landing (two journeys; the hero highlights 13 Indian languages, including Tamil, English and Hindi; the feature grid has one *Chat, voice notes & video calls* box and an *Encrypted & private* box), **For clients** and **For lawyers** pages, a public directory, lawyer profiles and the "Know your rights" library. Black-and-white design system, light by default, dark mode toggle everywhere.

## 15. Scroll-linked 3D landing pages
All three landing pages use **scrubbed** animation: every motion is a pure function of scroll position, so it plays forwards and backwards with the scrollbar (no time-based reveals).
* **Engine** (`lib/scroll.js`): one passive scroll listener and one `requestAnimationFrame` loop. Each registered element gets a progress value 0→1 (modes `enter`, `through`, `leave`, `pin`), lightly smoothed. Elements marked `data-scrub` receive `--p` (linear) and `--e` (eased) CSS variables; JS consumers use `registerScrub` / `useScrub`.
* **3D hero** (`components/landing/Scene3D.jsx`): a pinned section (250 vh) with a three.js scene that follows its progress: scales of justice spinning into balance (home), a pile of case papers rising into an ordered timeline (clients), a courthouse building itself column by column (lawyers). three.js is code-split and loaded only on these pages; materials read the theme tokens and update on light/dark switch; rendering pauses off-screen; no WebGL → no scene.
* **Scroll blocks** (`components/landing/Motion.jsx` + `styles/motion.css`): headings that rise with a 3D hinge, product panels that tilt through the viewport while their content fills in, feature cards folding up from the floor, side lists swinging in, a statement whose words light up, a pinned horizontal **rail** of steps on a 3D arc, a scroll-driven ticker, and a call-to-action rising out of the page.
* **Accessibility**: `prefers-reduced-motion` removes pinning and shows every element in its final state; all content stays in the DOM and readable without JavaScript animation.

## 16. Encryption
* **In transit**: HTTPS in front of `web` in production; calls use WebRTC DTLS-SRTP end to end between the two browsers; the app WebSocket runs over the same TLS connection.
* **At rest, database**: selected content fields are encrypted with **AES-256-GCM** (authenticated - tampering is detected) before it reaches Postgres, through the `EncryptedText` / `EncryptedJSON` column types in `core/encrypted.py`: messages and conversation previews, case descriptions/outcomes, notes, event details, task descriptions, hearing outcomes, engagement requests, documents (summary, extracted fields, full text), case memory (chunks, titles, briefs, key facts, next steps, risks), call transcripts and summaries, handover reasons/notes/briefs/summaries, drafts (instructions, answers, body, client comments) and their versions, review/compare/chronology inputs and results, calendar descriptions, notifications, assistant activity and reminder messages. Google and calendar-feed tokens use the same scheme (older Fernet tokens stay readable).
* Searchable names, case and task titles, identifiers, scheduling metadata and vectors may remain readable to database administrators. Protect storage and backups accordingly.
* **At rest, files**: uploaded documents and voice notes are encrypted on disk and decrypted only in memory when served through their short-lived signed link.
* **Search over encrypted data**: case-memory keyword search uses a *blind index* - keyed HMAC hashes of each word in a `simple` tsvector - so Postgres can match query words without ever holding them; semantic (vector) search is unchanged.
* **Keys**: field, file and search keys are derived from `ENCRYPTION_KEY` with HKDF. Every ciphertext records its key id, so a key can be rotated: set the new `ENCRYPTION_KEY`, put the old one in `ENCRYPTION_PREVIOUS_KEYS`, restart. On every API start `python -m app.core.encrypt_data` encrypts any remaining plaintext (data from older versions) and re-encrypts anything made with an old key, then the old key can be removed. Losing `ENCRYPTION_KEY` makes the data unreadable - back it up with the database.

