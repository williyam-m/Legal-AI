# Database schema

[Practice operations](practice-operations.md#api-and-storage) covers the contract, dispatch, workflow and template tables, document metadata and court watch fields in migration `0014`.

PostgreSQL 16 with the `vector` extension. All primary keys are UUIDs; timestamps are `timestamptz` (UTC). Migrations live in `backend/alembic/versions` and run automatically at API start-up. Constraint names follow a fixed naming convention (`ix_`, `uq_`, `fk_`, `pk_`).

## Entity overview

```
users ─┬─< tenant_members >── tenants (practice)
       ├── lawyer_profiles (1:1, lawyers) ──< lawyer_reviews
       ├── assistant_settings (1:1, lawyers)
       └── refresh_tokens

tenants ──< engagements (client ↔ lawyer)          ──< cases ──< hearings
        ──< conversations ──< messages                       ├──< case_tasks
        │        └── conversation_participants               ├──< case_notes
        ──< calls                                            ├──< case_events (timeline)
        ──< documents                                        └── case_memories (brief, 1:1)
        ──< calendar_events                     memory_items (chunks + embeddings, per case/client)
        ──< assistant_actions (audit)           outreach (planned reminders / calls)
        ──< notifications                       knowledge_articles ──< knowledge_chunks (global)
users ── calendar_connections (Google tokens, feed token)
```

## Tables

### Identity & tenancy
| Table | Key columns |
|---|---|
| `users` | `email` (unique), `phone`, `password_hash` (argon2id), `full_name`, `role` (client\|lawyer\|staff\|admin; staff = support team in a practice), `preferred_language`, `state`, `district`, `is_active`, `is_demo`, `must_change_password` (invited), `last_seen_at` |
| `refresh_tokens` | `user_id`, `token_hash` (sha256, unique), `family_id` (rotation chain), `expires_at`, `revoked_at`, `user_agent` |
| `tenants` | Practice: `name`, `slug` (unique), `kind` (solo\|firm), `state`, `district`, `address`, `phone`, `email` |
| `tenant_members` | `tenant_id`, `user_id` (unique pair), `role` (owner\|associate\|staff) |

### Directory
| Table | Key columns |
|---|---|
| `lawyer_profiles` | PK `user_id`; `tenant_id`, `slug` (unique), `headline`, `bio`, `bar_council`, `enrolment_number`, `enrolment_year`, `practice_areas[]` (GIN), `courts[]`, `languages[]`, `state`+`district` (index), `city`, `office_address`, `consultation_fee`, `fee_note`, `rating_avg`, `rating_count`, `cases_handled`, `verified`, `accepting_clients`, `availability` |
| `lawyer_reviews` | `lawyer_id`, `client_id` (unique pair), `rating` 1-5, `comment` |

### Matters
| Table | Key columns |
|---|---|
| `engagements` | `tenant_id`, `lawyer_id`, `client_id`, `status` (requested\|active\|declined\|closed), `practice_area`, `subject`, `description`, `preferred_contact`, `decline_reason`, `responded_at`, `closed_at` |
| `cases` | `tenant_id`, `client_id`, `lead_lawyer_id`, `engagement_id`, `title`, `case_number`, `cnr_number` (16 chars), `practice_area`, `case_type`, `track` (process template), `stage`, `status` (open\|on_hold\|closed), `priority`, `court_type`, `court_name`, `court_state`, `court_district`, `judge`, `client_role`, `opposing_party`, `opposing_counsel`, `acts_sections[]`, `filing_date`, `description`, `outcome` |
| `hearings` | `case_id`, `starts_at`, `ends_at`, `court_name`, `court_hall`, `judge`, `purpose`, `status` (scheduled\|completed\|adjourned\|cancelled), `outcome_notes`, `client_must_attend`, `revision` |
| `case_tasks` | `case_id?`, `client_id?`, `hearing_id?`, `revision`, `title`, `description`, `kind` (document\|filing\|payment\|callback\|other), `assignee` (lawyer\|client), `owner_id?`, `due_at`, `status`, `priority`, `created_by_assistant`, `document_id`, `expected_type` |
| `case_notes` | `case_id`, `author_id`, `body`, `visibility` (internal\|client), `source` (typed\|voice) |
| `case_events` | Timeline: `case_id`, `kind`, `title`, `detail`, `visibility`, `actor_type` (lawyer\|client\|assistant\|system), `ref_type`, `ref_id` |

Migration `0013` starts task and hearing revisions at 1. SQLAlchemy checks the previous revision on ORM writes. A nullable hearing link references `hearings.id` with `ON DELETE SET NULL`. The partial index on `(hearing_id, status)` covers linked tasks. Existing tasks remain unlinked with their original dates. The application validates practice, case and hearing status when assigning links. An open task with both `expected_type` and `document_id` is awaiting review.

### Communication
| Table | Key columns |
|---|---|
| `conversations` | One per (tenant, lawyer, client), unique. `case_id`, `assistant_mode` (auto\|on\|off), `assistant_state` JSONB (assistant's short-term memory: pending offers, confirmations), `last_message_at`, `last_message_preview` |
| `conversation_participants` | PK (`conversation_id`, `user_id`), `last_read_at` (read receipts, unread counts) |
| `messages` | `conversation_id`, `sender_id?`, `sender_type` (client\|lawyer\|assistant\|system), `kind` (text\|voice\|document\|call\|system), `body`, `audio_path`, `audio_seconds`, `document_id`, `call_id`, `meta` JSONB |
| `calls` | `conversation_id`, `lawyer_id`, `client_id`, `caller_id`, `direction` (client_to_lawyer\|lawyer_to_client\|assistant_outbound), `handled_by` (human\|assistant), `media` (audio\|video), `status` (ringing\|active\|ended\|missed\|declined\|no_answer\|failed), `answered_at`, `ended_at`, `duration_seconds`, `end_reason`, `transcript` JSONB (assistant turns, or live lines `{role, name, speaker_id, text, language, at}` for calls between people), `summary`, `outreach_id`, `meta` |
| `handovers` | `tenant_id`, `client_id`, `from_user_id`, `to_user_id`, `requested_by`, `performed_by`, `status` (requested\|completed\|cancelled), `reason`, `note`, `brief` (assembled context), `summary` (model-written handover note), `moved` JSONB (counts, client preference), `completed_at`. Indexed into `memory_items` as `source_type = handover` |
| `notifications` | `user_id`, `kind`, `title`, `body`, `link`, `priority`, `read_at` |

### Documents & memory
| Table | Key columns |
|---|---|
| `documents` | `case_id?`, `client_id`, `uploaded_by`, `uploader_role`, `original_name`, `stored_path`, `mime_type`, `size_bytes`, `sha256`, `visibility`, `status` (uploaded\|processing\|ready\|failed), `doc_type`, `title`, `summary`, `extracted` JSONB (`fields`: case numbers, CNR, FIR, sections, amounts, dates, next dates, courts, police stations, parties, deadlines, action items), `text_content`, `page_count`, `ocr_used`, `error` |
| `memory_items` | `tenant_id`, `case_id?`, `client_id?`, `source_type` (case\|document\|message\|note\|event\|hearing\|call\|draft), `source_id`, `chunk_index`, `title`, `content`, `visibility`, `embedding vector(1024)` (HNSW cosine), `tsv` (blind keyword index: `simple` tsvector of keyed word hashes, written by the app, GIN) |
| `case_memories` | PK `case_id`; `summary` (lawyer), `client_summary`, `key_facts`, `next_steps`, `risks` (JSONB), `source_hash` (skip regeneration when unchanged), `generated_by` (assistant\|fallback) |
| `knowledge_articles` | `slug`, `title`, `category`, `summary`, `body_md`, `tags[]`, `practice_areas[]`, `reading_minutes`, `content_hash` |
| `knowledge_chunks` | `article_id`, `chunk_index`, `heading`, `content`, `embedding vector(1024)` (HNSW), `tsv` (GIN) |

### Legal work (drafting, review)
| Table | Key columns |
|---|---|
| `draft_templates` | `tenant_id`, `created_by`, `title`, `category` (notice\|agreement\|petition\|affidavit\|opinion\|custom), `description`, `body` (`{{field}}` / `{{ai.part}}` slots), `fields` JSONB |
| `drafts` | `tenant_id`, `case_id?`, `client_id?`, `created_by`, `title`, `kind`, `template_key?` (built-in) / `template_id?`, `instructions`, `answers` JSONB, `body`, `language`, `status` (generating\|draft\|client_review\|changes_requested\|approved\|final\|failed), `version`, `client_comment`, `shared_at`, `responded_at`, `document_id?` (saved Word copy), `error` |
| `draft_versions` | `draft_id`, `version` (unique per draft), `body`, `note`, `created_by` |
| `playbooks` | `tenant_id`, `name`, `description`, `doc_kind`, `rules` JSONB (`topic`, `position`, `keywords`, `risk`, `required`, `preferred`) |
| `analyses` | `tenant_id`, `case_id?`, `created_by`, `kind` (review\|table\|compare\|translate\|chronology), `title`, `status` (processing\|ready\|failed), `inputs` JSONB (source texts snapshot), `params` JSONB (playbook snapshot, columns, target language), `result` JSONB, `error`, `completed_at` |

### Calendar & assistant
| Table | Key columns |
|---|---|
| `calendar_events` | `owner_id` (lawyer), `client_id?`, `case_id?`, `hearing_id?` (hearing mirror), `kind` (hearing\|appointment\|meeting\|deadline\|reminder\|personal\|busy), `title`, `starts_at`, `ends_at`, `all_day`, `status` (confirmed\|tentative\|cancelled), `source` (manual\|assistant\|hearing\|client\|google), `meeting_mode`, `share_with_client`, `google_event_id` |
| `calendar_connections` | PK `user_id`; `feed_token_hash`, `feed_token_enc`, Google `*_token_enc` (Fernet), `google_calendar_id`, sync state |
| `assistant_settings` | PK `lawyer_id`; `config` JSONB (validated by `AssistantConfig`) |
| `assistant_actions` | Audit: `channel` (chat\|call\|outbound\|copilot), `action`, `summary`, `detail`, links to client/case/conversation/call |
| `outreach` | `kind` (hearing_reminder\|appointment_reminder\|deadline_reminder\|document_request\|case_update\|custom), `ref_type`/`ref_id`, `dedupe_key` (unique, idempotent planning), `channel` (call\|message), `scheduled_for`, `status` (scheduled\|in_progress\|completed\|no_answer\|failed\|cancelled\|skipped), `attempts`, `message`, `result`, `call_id`, `created_by` |

## Encryption at rest
Selected content columns are stored as AES-256-GCM tokens (`enc1:<key id>:<data>`), so they are `text` in Postgres even where the model holds JSON: `calls.transcript`, `documents.extracted`, `drafts.answers`, `analyses.inputs`/`result`, `case_memories.key_facts`/`next_steps`/`risks` (migration `0004`). Encrypted columns cannot be filtered or sorted in SQL other than `= ''` / `IS NULL`. See *features.md §16*.

## Notable indexes
`lawyer_profiles(state, district)`, GIN on `practice_areas`; `cases(tenant_id, status)`; `hearings(tenant_id, starts_at)`; `messages(conversation_id, created_at)`; `calendar_events(owner_id, starts_at)` and `(client_id, starts_at)`; `outreach(status, scheduled_for)`; HNSW (`vector_cosine_ops`) on both embedding columns; GIN on both `tsv` columns.

## Test database
`infra/postgres/init/01-init.sql` enables `vector` and creates an isolated `legal_ai_test` database on first start.

## Task queries

Migration `0005` adds indexes for `(tenant_id, status, due_at)` and `(client_id, assignee, status, due_at)` on `case_tasks`. Task descriptions use encrypted storage. Titles, dates, statuses, identifiers and priorities remain readable in PostgreSQL. The task workspace restricts records by practice or assigned client before filtering and paging.
