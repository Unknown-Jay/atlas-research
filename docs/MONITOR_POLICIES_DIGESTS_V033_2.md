# Atlas Research v0.33.2 — Monitoring Policies & Intelligence Digests

## Goal and boundary

Add a case-specific, versioned **digest selection policy** and explicit, locally issued monitoring digests to the existing Monitoring interface. This does **not** replace the monitoring scheduler, modify the alert priority assigned by monitoring, acknowledge alerts, suppress future collection, email analysts, call outside services, or change investigation graph claims. Alert priority is an analyst-triage label rather than a validated risk assessment.

### What an investigation policy controls

Each investigation may have one saved policy. Before the first edit, the read-only default is:

| Field | Default | Options |
|---|---|---|
| Minimum priority | Medium | Low / Medium / High |
| Include reviewed alerts | No | Yes / No |
| Lookback | 7 UTC calendar days | 1 / 3 / 7 / 14 / 30 |
| Maximum cited alerts | 50 | 10 / 25 / 50 / 100 |

Only individually signed-in case **editors** can save a policy. A monotonic revision prevents stale overwrite races, and the edit is recorded as an audit event. Readers with the relevant case grant can inspect the current policy and preview, but not save or issue. Legacy shared-token mode can read where existing access policy permits, but **cannot issue digests or change policies**. The owner portal is not used or changed by this release.

Policies filter **digest selection only**. Changing a threshold does not alter notifications, review records, citations, monitoring intervals, backlog jobs or external provider behavior.

### Preview

A read-only preview is computed from saved monitoring notifications joined to their original checks and monitors, all scoped to the requested investigation. It contains:

- UTC reporting window, policy revision and filtering criteria
- Record counts and explicit sample-truncation indicator
- Bounded, newest-first alert register (source URL as recorded, monitor/check/alert IDs, priority, reviewed status, check timestamp, and SHA-256 digest of the recorded change JSON)
- Read-only recurrence grouping within the selected records (same monitor ID and same change JSON hash)
- Methodology explaining that source-reported changes are not independently corroborated facts
- A canonical SHA-256 fingerprint of the preview snapshot

The UTC window is based on whole days including the current UTC day. A digest stays deterministic until its selection, policy, or UTC date changes; previews at two different moments on the same day select the same saved records. A new alert, review revision or policy change may invalidate an already viewed preview. Large matching sets are capped; **truncation is highlighted**, not hidden, and the full original alert history remains in Atlas. The digest does not turn recurrence into independent corroboration.

### Explicit issuance

In `ATLAS_ACCESS_MODE=users`, an authenticated case editor may issue the current preview. The API requires a matching policy revision, matching snapshot SHA-256 and idempotency key; stale requests return HTTP 409. Issuance is audited and stores an immutable snapshot in PostgreSQL. A unique constraint prevents duplicate issues for the same case/snapshot. Retry with the same idempotency key returns the original edition only if the supplied digest matches.

Issuance stores the alert summary and source metadata as they appeared at issue time; it does **not** overwrite the original alert, reviews, citations, or verification events. Later edits or deletion of original monitor records cannot silently change an already issued edition. Reads and exports recompute the content SHA-256 and fail closed on mismatch. This SHA-256 is **not an external signature or proof of the publisher's truth**.

### Exports

**Monitoring → Policies & digests → Issued digest editions → Download source-linked Markdown** uses a project-scoped, authenticated GET. Output is a UTF-8 attachment with `Cache-Control: no-store`, an edition fingerprint, UTC window, policy, per-alert provenance IDs, source URL as recorded, and methodology/limitations. User text is flattened and Markdown-escaped to reduce injection risk. No external network, email, webhook or file fetch is performed.

### New routes

All under `/api/projects/{project_id}/monitoring/digest`:

| Route | Action | Authorization in users mode |
|---|---|---|
| `GET /policy` | View current policy | Case grant |
| `PUT /policy` | Save versioned policy | Case editor + user session + CSRF |
| `GET /preview` | Compute live, read-only digest | Case grant |
| `POST /editions` | Explicitly issue frozen digest | Case editor + user session + CSRF |
| `GET /editions` | List latest editions | Case grant |
| `GET /editions/{edition_id}/markdown` | Verify and download edition | Case grant |

The authorization middleware checks **the path project ID**, and the edition query independently checks stored `project_id`. No cross-case retrieval is allowed. No role is inferred from client-side UI state.

### Schema migration

Alembic **`0026`**, parent **`0025`**, adds `monitor_digest_policies` and `monitor_digest_editions`. Existing monitor/check/notification data remains untouched. The down migration is destructive to issued digests; prefer verified backup restoration rather than routine downgrade. Production upgrades require a validated backup and isolated restore drill.

### Operational follow-ups

- Future releases may introduce subscriptions and external notifications, but only with explicit delivery authorization, rate limits, and source disclosure controls.
- Reported grouping is by identical record-difference payload and monitor, not identity attribution.
- A frozen digest is an analyst-facing summary, not a published/corroborated intelligence report. Formal independently reviewed intelligence reports remain in **Cases → Briefings**.
