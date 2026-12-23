# Practice operations

Sign in with a lawyer or staff account to manage contracts, plan work, monitor court records and review documents. For deployment, follow the [upgrade instructions](operations.md#upgrading-an-existing-workspace) for `0014`. Run the API and worker on the same version with PostgreSQL, Redis, shared file storage and matching encryption keys.

## Review and execute a contract

This [example approval screen](images/contract-approval.png) shows an office lease with a pending decision, notice date and three renewal tasks. It uses synthetic data.

1. In **Contracts**, select **New contract** and choose a case and a ready document or saved draft. A case draft also offers a shortcut to registration. Record the counterparty, value if known, renewal date and days of notice. Enter these terms from the agreement and verify them with the parties.
2. Use **Begin review** to confirm the agreement and terms. Open **Playbook review** or **Compare versions** to analyze the source. Analysis reports are separate records. For drafts, verify the version before relying on a report.
3. **Request approval** from up to 12 practice members. Each can approve once. A practice member can request changes with a reason. Revision or return clears approvals for the round and retains history. Changed draft versions block submission, approval and filing. Refresh stale records and review the current terms before trying again.
4. Once all reviewers approve, obtain signatures. Use the existing client signature flow for a draft, or collect signatures externally and upload the executed copy to the same case. **Record execution** requires confirmation and either the checked copy or that client's signature receipt for the approved draft version. A practice member must verify signatories and contents. There is no automatic signature validation or independent-approver requirement.
5. Select **Plan tasks** to record obligations. The worker sends one in-app reminder to the case lead when an executed contract reaches its notice date in IST. Filter by **Renewal due** to check outstanding records. Register a new term when renewing. Archive with a reason to stop reminders permanently. Existing case tasks continue.

**Access and retention.** Practice members share the register. Approval rights apply to a specific decision. They do not restrict editing the underlying draft. The register stores terms, versions, file identifiers, digests and decision history. It does not create another permanent copy of attached files. A move or deletion can break references, including delivery proofs. Retain the originals and signed records under the practice's records policy.

## Reuse a workflow

Open **Workflows** or **Plan tasks** from a contract. Choose a case, a base date or scheduled hearing, and a practice owner for the work. Customize up to 15 steps with priority, task type and recipient. Offsets are calendar days from −730 to +730. Deadlines fall at 17:00 IST, including weekends. Check each date in the preview. Confirm any client tasks explicitly, as these create visible requests using existing notifications. Practice tasks stay internal.

All steps are created together. A hearing must still be scheduled for the selected date and revision. Subsequent hearing changes use the existing deadline review. Contract dates seed the plan and do not automatically move tasks. Run history shows the current status of surviving tasks. Check history after a connection failure before starting another run.

Use **Save template** for reusable plans, research questions or table columns. Everyone in the practice can reuse them. Remove client details first. The creator and practice owner can delete a template without changing earlier runs or analyses.

## Check the court docket

**Cases → Court docket** shows scheduled hearings for a day in IST across active cases, pending records and watch status. Paste up to 250,000 characters from a cause list and select **Match CNRs**. The app looks for four letters and twelve digits, allowing spaces or hyphens between digits. It returns matching excerpts and line numbers without storing the pasted list or changing hearings. Verify dates, omissions, OCR errors and courtroom details with the court. No match is inconclusive.

To enable daily checks, configure `COURT_FEED_URL` and optionally `COURT_FEED_TOKEN` on the API and worker for a provider authorized to receive case identifiers. With no provider, manual JSON import and cause-list matching remain available. Enable monitoring per case from its hearing records after verifying the CNR. A CNR change or case closure clears the watch. Disabling the watch does not recall requests already sent.

The adapter sends `GET` with the `cnr` query parameter and optional bearer authorization to the configured HTTPS endpoint. It rejects redirects and limits responses to 1,000,000 bytes and 100 entries. A synthetic response looks like this.

```json
{
  "cnr": "TNCH010012342024",
  "records": [
    {
      "reference": "Example order 7",
      "issued": "2026-12-01",
      "summary": "Listed for further hearing",
      "source_url": "https://example.org/order/7",
      "next_hearing": "2027-01-15"
    }
  ]
}
```

Every five minutes the worker checks up to 200 due renewal alerts and up to 20 watches, oldest attempts first. Each watch becomes due again after 24 hours. Backlogs can delay checks. New entries await a human decision. Identical entries are suppressed, and a corrected entry can appear separately. The case lead gets an alert on the first failed check until a success resets the failure state. Check provider credentials, CNR, worker logs and schema, then use manual sync for urgent updates. Review the source before recording or scheduling a hearing.

## Work with files and reviews

- **Documents** retains the existing client-sharing default. Select **Keep new uploads private to the practice** before adding internal material. Check failed uploads individually. Labels and passage notes stay internal even on shared documents. The original file remains visible to its permitted readers.
- **Organize files** sorts, filters and labels selected documents. Apply the existing type detector's category or your own labels. A batch accepts 50 files and each file can have 20 labels. A ZIP requires one case and up to 40 MiB of source files. Its folders use the first label, then detected type as a fallback. Folder names disclose labels. Review the archive before sharing it.
- **Extracted text and practice notes** accepts a selection of 2–1,200 characters and a note of up to 1,500 characters. A document can have 100 notes. Lookup finds the first exact occurrence. Check repeated passages and changes after OCR against the original.
- **Review → Citation check** saves a report for the practice from an input snapshot and the practice library available at processing time. Re-running uses the saved input and current library. Inspect references and quotations before relying on a result. Unresolved references require separate research. Detected statute headings provide navigation within imported text.
- **Review → Table review** can save up to ten reusable column names. Filter answers and download a CSV with supporting quotations, status and references. CSV exports contain the entire result. **Visible rows to Excel** keeps the filtered order and includes separate answer, source and coverage sheets. Amber cells need review. A failed extraction means the model provided no usable result for that field. A missing answer refers to the excerpts the model reviewed. In **Translate**, check flagged numbers and unchanged paragraphs manually.
- **Compare versions → Tracked changes** generates a fresh DOCX with revision markup from saved text. It cannot retain original layout, tables, images or formatting-only edits. Compare shorter sections if the input reaches the extraction limit. The separate Word report provides a visual redline. Check the result in the intended editor before circulating it.

## Record a shipment

In **Dispatches**, log one package with a case file, recipient, carrier and tracking number. Enter carrier updates manually with notes and optional proof from the same case. A failed delivery or return alerts the case lead. Delivered, returned and cancelled shipments are closed. There is no connection to a courier account and no booking, payment or pickup.

## API and storage

All routes use the `/api` prefix. The practice actions below require a lawyer or authorized staff session. See the [API reference](api.md) for authentication. UUIDs identify records.

| Endpoint | Behavior |
|---|---|
| `GET /contracts`, `POST /contracts/case/{case_id}`, `GET /contracts/{id}` | Filter the register by `case_id`, register terms and load full history. Supply `source_type`, `source_id` and `version` for a draft. |
| `POST /contracts/{id}/decisions` | Send current `revision` and `action` of `review`, `submit`, `approve`, `return`, `file` or `archive`. A stale revision returns 409. |
| `GET /practice-templates?kind=workflow`, `POST /practice-templates`, `DELETE /practice-templates/{id}` | Supported kinds are `workflow`, `table` and `prompt`. |
| `GET /cases/{case_id}/workflows`, `POST /cases/{case_id}/workflows` | Optional `contract_id` filter. Launch with a fresh `request_id` UUID, `name`, `anchor` and `steps`. Retry the same launch with the same ID to avoid duplicate tasks. |
| `POST /docket`, `POST /cases/{case_id}/court-records/watch` | Supply `day` and optional `text` for comparison. Send the current `cnr` to enable a watch or `null` to disable it. |
| `GET /dispatches`, `POST /dispatches`, `POST /dispatches/{id}` | Optional `case_id` list filter. Send `revision`, `status`, `note` and optional `proof_id` for an update. |
| `POST /documents/labels`, `POST /documents/archive` | Send `documents` as an array of IDs and `case_id`. Label actions are `add`, `remove` and `classify`. |
| `GET /documents/{id}?full_text=true`, `POST /documents/{id}/notes`, `DELETE /documents/{id}/notes/{note_id}` | Full extracted text and notes are restricted to the practice. Add a note with `quote` and `note`. |
| `POST /analyses`, `GET /analyses/{id}/export` | Use `kind=citations` and one source. For table evidence use `?evidence=true`. For comparison revisions use `?tracked=true`. |
| `POST /analyses/{id}/workbook` | Send the table report's `completed_at` timestamp and a `rows` array of unique zero-based source indexes in the desired order. This prevents exporting a stale selection after a rerun. |

[Migration 0014](../backend/alembic/versions/0014_practice_operations.py) adds `contracts`, `dispatches` and `workflow_runs` scoped through the case, `practice_templates` scoped to the tenant, `documents.workspace` and watch fields on `cases`. The content and history payloads use the application's encrypted JSON type. Relational identifiers, dates, states and watch CNRs are queryable. Case deletion cascades to its register entries. Back up the database, files and matching key material together. Downgrading discards the new tables and fields. See [restore rehearsal](operations.md#restore-rehearsal).
