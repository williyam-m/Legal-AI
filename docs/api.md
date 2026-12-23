# API reference

See the [practice API and storage guide](practice-operations.md#api-and-storage) for contract approvals, templates, workflow runs, docket and court monitoring, dispatches, private document notes and review exports.

Base path: `/api`. Interactive schema at `/api/docs` (disabled when `APP_ENV=production`).

**Authentication.** `Authorization: Bearer <access token>` (15 min). Obtain one from `/auth/login`, `/auth/register`, `/auth/accept-invite` or `/auth/refresh` (uses the `httpOnly` refresh cookie). Roles include `client`, `lawyer` and `staff`. Practice endpoints here include authorized staff, subject to owner restrictions.

**Errors.** Always `{"error": {"code": "...", "message": "user-friendly text", "details"?: ...}}`. Common codes: `unauthorized` 401, `forbidden` 403, `not_found` 404, `invalid_input` 422, `rate_limited` 429, `slot_unavailable` 409, `busy`/`offline`/`unavailable` 409 (calls), `server_error` 500.

**Times.** ISO-8601. Inputs without an offset are read as Indian Standard Time; outputs are UTC.

## Auth (`/auth`)
| Method | Path | Who | Notes |
|---|---|---|---|
| POST | `/auth/register` | public | `{role, full_name, email, password, phone?, state, district, preferred_language, …lawyer fields}`. Lawyers also get a practice, public profile and default assistant. |
| POST | `/auth/login` | public | `{email, password}` → `{access_token, user}` + refresh cookie |
| POST | `/auth/refresh` | cookie | Rotates the refresh token |
| POST | `/auth/logout` | cookie | Revokes the refresh token |
| GET/PATCH | `/auth/me` | any | Profile; PATCH name, phone, language, state/district |
| POST | `/auth/change-password` | any | Revokes other sessions |
| GET | `/auth/invite/{token}` | public | Invitation details |
| POST | `/auth/accept-invite` | public | `{token, password}` |

## Reference (`/reference`)
`GET /reference/catalog` (languages, practice areas, court types, case types, process tracks with stages, client roles, IPC/CrPC→BNS/BNSS map, helplines) · `GET /reference/states` · `GET /reference/states/{state}/districts`.

## Lawyers & practice
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/lawyers` | public | Directory. Query: `state, district, practice_area, language, q, sort (relevance\|rating\|experience\|fee_low), page, page_size`. Without a location it uses the configured home location (`DEFAULT_STATE`/`DEFAULT_DISTRICT`); widens to state, then India, reporting `scope`. |
| GET | `/lawyers/{slug}` | public | Public profile + reviews; for signed-in clients, their engagement status |
| POST | `/lawyers/{slug}/reviews` | client | Only after an engagement |
| GET/PATCH | `/lawyers/me/profile` | lawyer | Headline, bio, areas, courts, languages, fee, location, availability (`available\|busy\|away`) |
| GET/PATCH | `/practice` | lawyer | Practice details & members (owner edits) |

## Engagements & clients
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/engagements?status=` | any | Lawyer: requests to the practice. Client: own requests |
| POST | `/engagements` | client | Consultation request `{lawyer_id\|lawyer_slug, subject, description, practice_area?, preferred_contact}`; opens the conversation |
| POST | `/engagements/{id}/accept\|decline\|close` | lawyer | |
| POST | `/engagements/{id}/withdraw` | client | |
| GET | `/clients?q=` | lawyer | Clients overview (open cases, next hearing, pending items, presence) |
| POST | `/clients` | lawyer | Add a client directly; returns an invitation link for new users |
| GET | `/clients/{id}` | lawyer | Client detail with cases and engagements |

## Cases
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/cases?status=active\|open\|on_hold\|closed&q=&client_id=&practice_area=` | any | |
| POST | `/cases` | lawyer | `{client_id, title, case_type, stage?, case_number?, cnr_number?, court_*, …}` |
| GET / PATCH | `/cases/{id}` | any / lawyer | Detail (stages, hearings, tasks, notes, documents, brief). PATCH stage → timeline, notification, optional client update |
| GET | `/cases/{id}/timeline` | any | Clients see client-visible events only |
| GET | `/cases/{id}/brief` · POST `/cases/{id}/brief/refresh` | any · lawyer | Rolling AI brief |
| GET | `/cases/{id}/memory?q=` | any | Hybrid search of the case memory |
| GET | `/hearings?start=&end=` | any | |
| POST | `/cases/{id}/hearings` | lawyer | Plans reminders and a calendar event |
| PATCH / DELETE | `/hearings/{id}` | lawyer | Update date, venue, attendance, outcome and optional next listing. See [reviewing preparation](#reviewing-preparation). Deleting a hearing preserves the tasks. |
| GET | `/cases/{id}/task-hearings` | lawyer | Scheduled listings for the case in time order. Returns `id, case_id, starts_at, purpose, revision`. |
| GET | `/tasks?status=&assignee=` | any | Original array response |
| POST | `/tasks/search` | any | Read-only. Body accepts `view`, `case_id`, `hearing_id`, `assignee` (lawyer, client or mine), `high_only`, `q` (up to 100 characters), `page` and `limit` (25 by default, up to 100). Returns `items, counts, review_total, total, page, limit, as_of`. |
| POST | `/tasks/cases` | lawyer | Read-only. Optional `q` matches client name, case title, number or CNR. Returns up to 30 non-closed cases with next hearing times and a `has_more` flag. |
| GET | `/tasks/hearings?page=1&limit=12` | any | Scheduled hearings in the next 14 days, up to 50 per page. Counts `pending, linked, review, overdue, documents, undated, due_after`. Only practice users receive the lead lawyer overlap flag. |
| POST | `/cases/{id}/tasks`, `/tasks` | lawyer | Client tasks plan document/deadline reminders |
| PATCH / DELETE | `/tasks/{id}` | any / lawyer | Clients can set only `status` to `done` or `open` on their own assigned requests. Omit `due_at` to retain the deadline or send null as a practice user to clear it. DELETE cancels the task. |
| GET | `/tasks/document-types` | lawyer | Supported types for a reviewed document request |
| POST | `/tasks/{id}/review` | lawyer | Send `document_id` and `decision` (accept or return). Acceptance requires a ready file. Returning it requires a `reason`. |
| POST | `/cases/{id}/notes` · DELETE `/notes/{id}` | lawyer | `visibility: internal\|client`, `source: typed\|voice` |

Task views are `open` (default), `review`, `overdue`, `today` (now until midnight IST), `upcoming` (the next seven calendar days starting tomorrow), `undated` and `done`. Counts span all matching pages. Cancelled work is excluded. Selecting a hearing includes tasks linked to that appearance and unlinked work in the same case. The same scope applies to `pending` in hearing prep. Only `linked` counts exclusively linked tasks. The search response also includes the selected `hearing` with current time, status and revision, or null when unselected or unavailable.

Uploading through `POST /documents` requires an open document request with matching practice, case and client when a task is supplied. A client upload completes an ordinary request. With `expected_type` set, the request stays open until practice review. Submitted requests are included in `review_total`, excluded from deadline buckets and missing document counts, and marked `awaiting_review`.

### Reviewing preparation

1. Read `GET /cases/{id}`. Tasks and hearings expose `revision`. Send `expected_revision` on edits to detect a stale record. When creating or editing a case task, practice users may send `hearing_id` and its `hearing_revision`. The hearing must be scheduled for that case. An explicit null link returns the task to the whole case.
2. For a reschedule, send `starts_at` to `PATCH /hearings/{id}`. To record an outcome use `status` of `adjourned` or `completed` and optionally send a later `next_date` and `next_purpose`. Open linked tasks follow the new or existing scheduled listing at that time. Without a next listing, ending the hearing releases open tasks to the case.
3. Omitting `task_review` preserves all deadlines. To change dates with the hearing, send `expected_revision` and a `task_review` array with exactly one `{id, revision}` per open linked task. Add `due_at` only for selected tasks. Omitted or null values here preserve dates. Use ISO 8601 timestamps with offsets. Up to 100 new deadlines may be submitted, each in the future and strictly before the target hearing. Submitted files awaiting review cannot move.
4. A mismatched revision or changed set of open tasks returns HTTP 409 with code `stale_review`. Fetch the case again and review the changes. The hearing, task edits, calendar mirror, timeline and reminder records share a transaction. Realtime delivery and external calendar sync run separately.

## Calendar (`/calendar`)
| Method | Path | Notes |
|---|---|---|
| GET | `/calendar/events?start=&end=` | Lawyer: own calendar. Client: shared hearings & appointments |
| POST / PATCH / DELETE | `/calendar/events[/{id}]` | Lawyer events (meeting, appointment, deadline, reminder, personal, busy) |
| POST | `/calendar/events/{id}/cancel` | Lawyer or the client of an appointment |
| GET | `/calendar/slots?lawyer_id=&day=` | Free slots (office hours, buffers, notice, horizon, busy times) |
| POST | `/calendar/book` | Client books `{lawyer_id, starts_at, mode, note}` |
| GET | `/calendar/integrations` | Private ICS feed URL + Google status |
| POST | `/calendar/feed/rotate` | New feed link |
| GET | `/calendar/feed/{token}.ics` | Subscription feed (public, secret URL) |
| POST | `/calendar/google/connect` → GET `/calendar/google/callback` | OAuth (when configured) |
| POST | `/calendar/google/sync` · DELETE `/calendar/google` | |

## Messaging
| Method | Path | Notes |
|---|---|---|
| GET / POST | `/conversations` | List (unread counts, presence) / start with an engaged party |
| GET | `/conversations/unread` | Total unread |
| GET / PATCH | `/conversations/{id}` | PATCH `assistant_mode: auto\|on\|off` (lawyer) |
| GET | `/conversations/{id}/messages?before=&limit=` | Paginated, oldest first |
| POST | `/conversations/{id}/messages` | `{body}`; client messages may trigger the assistant |
| POST | `/conversations/{id}/voice` | multipart `file`, `seconds`; transcribed in the background |
| POST | `/conversations/{id}/read` | Read receipt |
| GET | `/media/voice/{message_id}?t=` | Signed audio URL |

## Calls (`/calls`)
| Method | Path | Notes |
|---|---|---|
| GET | `/calls/ice` | STUN/TURN servers with short-lived TURN credentials |
| GET / POST | `/calls` | Call log / start a call `{conversation_id, media: audio\|video}`. Client→lawyer goes straight to the assistant if the lawyer is away or busy. Calls include `media` and `transcribe` |
| GET | `/calls/{id}` | |
| POST | `/calls/{id}/accept\|decline\|end` | |
| POST | `/calls/{id}/assistant` | Caller hands over to the assistant while ringing |
| POST | `/calls/{id}/assistant/start` | Opening line `{reply, language, audio (base64 WAV)}` |
| POST | `/calls/{id}/assistant/turn` | multipart `file` (speech) or `text` → `{heard, reply, language, end_call, audio}` |
| WS | `/calls/{id}/live` | Live voice with the assistant (see below) |
| WS | `/calls/{id}/transcribe` | Live transcript of a call between people (see below) |

### Live call WebSocket (`/api/calls/{id}/live`)
1. Send `{"type":"auth","token"}` within 10 s. Only the client of an active assistant-handled call may connect (close codes: 4401 auth, 4403 not allowed, 4409 call over, 4429 rate limited).
2. Server sends `{"type":"ready","sample_rate":16000}`. Send `{"type":"start"}` to hear the greeting.

Client → server: binary frames of 16 kHz mono 16-bit little-endian PCM (any size up to 64 KB); `text {text}` (typed line); `flush` (finished speaking); `playback {playing}` (whether the reply is audible); `interrupt`; `ping`.

Server → client: `speech {on, utt}`, `partial {text, utt}` (live caption), `final {text, utt, language}`, `status {state: listening|transcribing|thinking}`, `reply {text, language, gen, end_call}`, `audio {gen, seq, data (base64 WAV or null → use browser speech), text, language, last}`, `interrupt` (stop playback), `ended`, `error {message}`, `pong`.

### Call transcript WebSocket (`/api/calls/{id}/transcribe`)
Each participant of a ringing/active person-to-person call streams **their own** microphone. Send `{"type":"auth","token"}` first (close codes: 4401 auth, 4403 not a party / transcripts off, 4409 call over, 4429 rate limited), then binary 16 kHz mono PCM16 frames; `{"type":"flush"}` ends the current utterance. The server replies `ready`, and each transcribed line is saved to the call and sent to both parties as the realtime event `call.caption {call_id, role, name, speaker_id, text, language, at}`. After the call, `call.summarized {id}` is sent once the summary is saved to case memory.

WebRTC signalling over `/api/ws` also carries `{"type":"media", "video", "screen"}` so each side knows whether the other's camera or screen is on.

## Team & handovers
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/team` | practice | Members with role label, online state, client count |
| POST | `/team` | owner | `{full_name, email, phone?, role: staff\|lawyer}` → `{user_id, invite_link?}` |
| GET | `/clients/{id}/handover` | practice | Current handler, counts of what would move, colleagues who can take over, history, `can_hand_over` |
| GET | `/handovers?status=&client_id=` | any | Practice: requests and handovers (with note, summary, brief, moved counts). Client: their own requests and completed handovers (no internal brief) |
| POST | `/handovers` | handler or owner | `{client_id, to_user_id, note?, request_id?}` moves conversation, engagements, cases, calls, calendar, reminders; saves the brief to case notes, timeline and memory. 409 `call_in_progress` during a live call |
| POST | `/handovers/request` | client | `{lawyer_id, prefer: any\|lawyer\|support, reason?}` |
| POST | `/handovers/{id}/cancel` | client or practice | Withdraw / decline a pending request `{reason?}` |

Realtime: `handover.updated {id, client_id, status, conversation_id?}` to the client, the previous and the new handler.

## Drafting
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/drafting/templates` | lawyer | Built-in and practice templates, categories, free-form kinds, languages |
| GET | `/drafting/templates/{key}` | lawyer | Built-in template body and fields |
| POST / GET / PUT / DELETE | `/drafting/custom-templates[/{id}]` | lawyer | Practice templates `{title, category, description, body}` |
| POST | `/drafting/custom-templates/from-document` | lawyer | `{document_id, title?, category}` |
| POST | `/drafts/prepare` | lawyer | `{template_key\|template_id\|kind, case_id?, client_id?, instructions}` → facts found + questions |
| POST | `/drafts` | lawyer | Same plus `{title, answers, language}`; drafted in the background (`draft.updated` event) |
| GET | `/drafts?case_id=&status=&q=` | any | Lawyers: practice drafts. Clients: drafts shared with them |
| GET / PATCH / DELETE | `/drafts/{id}` | lawyer (GET: client if shared) | PATCH `{body, title?, note?}` saves a new version |
| POST | `/drafts/{id}/retry\|refine\|restore\|share\|finalize\|save-document` | lawyer | `refine {passage, instruction}` → `{revised, segments}`; `restore {version_id}`; `share {message?}`; `finalize {save_to_documents}` |
| POST | `/drafts/{id}/respond` | client | `{decision: approve\|changes, comment?}` |
| GET | `/drafts/{id}/versions/{version_id}` | lawyer | |
| GET | `/drafts/{id}/export?version_id=` | any with access | Word (.docx) |

## Review & research
| Method | Path | Who | Notes |
|---|---|---|---|
| GET | `/review/presets` | lawyer | Playbooks (built-in + practice), table presets, languages, kinds |
| POST / PUT / DELETE | `/review/playbooks[/{id}]` | lawyer | `{name, description, doc_kind, rules: [{topic, position, keywords, risk, required, preferred}]}` |
| POST | `/analyses` | lawyer | `{kind: review\|table\|compare\|translate\|chronology, sources: [{type: document\|draft\|version\|text, id?, text?, name?}], case_id?, playbook_key?\|playbook_id?, columns?, preset?, target_language?, title?}`; runs in the background (`analysis.updated` event) |
| GET | `/analyses?kind=&case_id=` · `/analyses/{id}` | lawyer | |
| DELETE | `/analyses/{id}` · POST `/analyses/{id}/rerun` | lawyer | |
| POST | `/analyses/{id}/findings/{i}` | lawyer | `{state: open\|accepted\|resolved\|dismissed}` |
| POST | `/analyses/{id}/findings/{i}/apply` | lawyer | Writes the suggested wording into the reviewed draft `{text?}` |
| POST | `/analyses/{id}/to-draft` | lawyer | Save a translation as a draft |
| GET | `/analyses/{id}/export` | lawyer | Word report / redline, or CSV for tables |
| POST | `/research/ask` | lawyer | `{question, scope: all\|law\|matter, case_id?, history?, language?, jurisdiction?}` → NDJSON: `sources`, `delta`…, `done` |
| POST | `/research/web` | practice | Public query only. Returns numbered HTTPS links and excerpts, followed by an AI summary when available. |

For web research, send `query` (2–400 characters), optional `site` (`any`, `gov.in`, `sci.gov.in`, `indiacode.nic.in` or `ecourts.gov.in`), optional `time_range` (`any`, `day`, `month` or `year`) and optional `language` for the summary. Additional properties, including matter IDs and history, return 422.

The NDJSON stream starts with `sources`, `searched_at` and a `partial` indicator for upstream errors. If there are results, a `summary` event contains `findings` with a `point`, one-based `source` and corresponding `quote` from the excerpt. Its status is `ready`, `insufficient` or `unavailable`. The last event is `done`. HTTP 503 indicates a disabled or unavailable search service. The five-minute limits are 15 requests per user and 120 per practice.

## Documents
| Method | Path | Notes |
|---|---|---|
| GET | `/documents?case_id=&client_id=` | |
| POST | `/documents` | multipart: `file` + one of `case_id, client_id, conversation_id, lawyer_id`; `task_id?` (completes a document request), `visibility`, `title` |
| GET / PATCH / DELETE | `/documents/{id}` | Detail includes extracted fields; lawyers also get a text preview |
| POST | `/documents/{id}/reprocess` | Lawyer |
| GET | `/media/documents/{id}?t=&download=` | Signed file URL |

## Knowledge (`/knowledge`)
`GET /knowledge/articles?category=&practice_area=&q=` · `GET /knowledge/articles/{slug}` · `GET /knowledge/search?q=`.

## Assistant (`/assistant`)
| Method | Path | Who | Notes |
|---|---|---|---|
| GET / PUT | `/assistant/settings` | lawyer | Full configuration (see features.md); saving re-plans reminders |
| GET | `/assistant/status` | lawyer | Whether it is covering chats/calls right now |
| POST | `/assistant/preview` | lawyer | Dry-run a client message (nothing is booked or sent) |
| GET | `/assistant/activity` | lawyer | Audit log |
| GET / POST | `/assistant/outreach?scope=upcoming\|past` | lawyer | Planned/sent reminders; create a custom message or call |
| POST | `/assistant/outreach/{id}/cancel\|send-now` | lawyer | |
| POST | `/assistant/ask` | any | AI chat bar. `{question, case_id?, history?, language?}` → NDJSON stream: `{"type":"sources"}`, `{"type":"delta","text"}`…, `{"type":"done"}` |

## Other
`GET /notifications` · `POST /notifications/read {ids?}` · `POST /voice/transcribe` (multipart `file`, `language?`) · `POST /voice/speak {text, language?}` → `audio/wav` · `GET /dashboard` · `GET /health/live|ready|meta`.

## WebSocket (`/api/ws`)
1. Connect, then send `{"type":"auth","token":"<access token>"}` within 10 s (close code 4401 on failure, 4403 for a disallowed origin).
2. Server sends `{"type":"ready"}`. Send `{"type":"ping"}` every ~25 s (presence heartbeat).

Client → server: `ping`, `typing {conversation_id}`, `call.signal {call_id, data: {type: offer|answer|ice|ready, …}}`.

Server → client events (`{"type", "data"}`): `message.new`, `message.updated`, `conversation.read`, `typing`, `presence.updated`, `notification.new`, `engagement.updated`, `case.updated`, `task.updated`, `document.updated`, `calendar.updated`, `assistant.action`, `outreach.updated`, `call.incoming`, `call.accepted`, `call.assistant`, `call.ended`, `call.signal`, `draft.updated`, `analysis.updated`.

## Encryption
Responses always carry plaintext: data is encrypted at rest by the server and decrypted only for authorised requests. Document and voice-note downloads (`/media/documents/{id}`, `/media/voice/{message_id}`) are decrypted in memory and served with `Cache-Control: private`.
