# Atlas v0.29.3 — Evidence Provenance & Audit Trail

## Purpose

Atlas now provides **local integrity checkpoints** for investigation records and a
project-scoped view of existing operational audit events. It complements the
v0.29.2 Markdown, plain-text, and JSON reports with hashes of original saved
records. It works offline; no AI service, third-party lookup, or paid key is
needed to create or verify checkpoints.

This is **change detection**, not forensic source authentication, cryptographic
signing, timestamp certification, or immutable chain of custody.

## Using the feature

1. Open an investigation and allow any pending graph saves to finish.
2. Select **Cases → Evidence provenance** (or run `case provenance`).
3. Review the current SHA-256 fingerprint, evidence counts, and recent audit
   events. The displayed record-hash list is truncated to 150; the overall
   fingerprint includes **all** included records.
4. Enter an optional annotation and click **Create checkpoint**. Atlas stores
   the current fingerprint, record count, saved graph revision, UTC timestamp,
   and a hash linked to the previous checkpoint. The note is stored in the
   database; avoid secrets and personal data in annotations.
5. After subsequent changes, click **Refresh verification**. A checkpoint can
   show `matches_current`, `historical_revision`, `different_content`, or
   `chain_broken`.
6. Open **Cases → Generate report** to export the existing `.md`, `.txt`, or
   `.json` report. Each included entity, relationship, and registered case
   source now carries a SHA-256 of its **complete original saved record**.

New checkpoints are deliberately user-initiated; opening the Provenance tab or
generating reports never creates a checkpoint or changes the graph. Older
v0.29.2 records can be checkpointed after upgrading but **past states cannot
be retroactively verified**.

## Included in the full-investigation fingerprint

- Graph entities (ID, order, type, label, coordinates, description, reference,
  source URL, external ID).
- Graph relationships (ID, order, endpoints, label, confidence, references,
  provider, observation timestamp, and notes).
- Manually registered case sources and their stored metadata and creation time.
- Dated/geospatial observations and their stored metadata and recorded time.
- Stored transform-run history, investigation ID/title, demo flag, and graph
  revision number.

Graph snapshots, monitoring history, collections, workflow queue state,
background jobs, and server log files are **not** included in this fingerprint.
The audit panel displays the last 100 matching audit events and does not
contain a per-field before/after history. Saving an ordinary graph update is
still recorded by Atlas's existing `project_saved` audit event; source additions
have their own audit event, even when the graph revision number is unchanged.

## Integrity semantics

- `recordSha256` hashes the **stored record**, not the shortened/redacted
  Markdown or JSON display row. If a report omits URLs, the SHA-256 still
  reflects the original value. Treat hashes as potentially sensitive metadata.
- Selected-entity exports include hashes only for entities, relationships, and
  case sources inside that scope. A selected-entity export does **not** claim to
  represent or verify the whole investigation.
- Checkpoint digests are generated from deterministic canonical JSON with
  stable keys and sorted record identities (algorithm `SHA-256`, format
  `atlas-evidence-manifest/1`). Raw evidence is **not** duplicated into the
  checkpoint table.
- An older checkpoint is `historical_revision` when the current graph revision
  differs. If the revision has not changed but some saved evidence changed,
  the checkpoint reports `different_content`. This can reflect perfectly
  legitimate changes (for example, adding a registered case source), not fraud.
- A broken chain can indicate accidental modification of checkpoint metadata,
  missing checkpoints, or corruption. **All** checkpoints are replayed during
  verification; the UI displays the most recent 50.
- There is a cap of 100 checkpoints per investigation to bound local storage.
  Deleted investigations remove their integrity checkpoints, including notes.

## Security and evidentiary limitations

The entire ledger is stored **inside Atlas's own database**. A user with
sufficient database access can rewrite the saved evidence *and* recompute all
checkpoint hashes. There are **no digital signatures**, independent timestamp
anchors, write-once media, secure external attestation, evidence acquisition
procedures, or per-analyst identities. Atlas currently uses optional
single-operator bearer-token protection, not a multi-user identity system.

Hash equality only shows that the *values Atlas saved* have not changed relative
to a checkpoint. It does not prove that a domain, IP, person, observation time,
source citation, or provider statement is accurate, original, contemporaneous,
or legally admissible. For formal chain-of-custody requirements, use a separate
regulated evidence-storage and external signature/timestamp system.

Before sharing exports, review all text fields for sensitive information.
Dedicated URL-field redaction is not a general-purpose data sanitization tool.

## API

- `GET /api/projects/{project_id}/provenance` — read-only current fingerprint,
  record hashes (up to 150 displayed), checkpoint statuses and project-specific
  audit events.
- `POST /api/projects/{project_id}/provenance/checkpoints` — requires JSON
  `{ "projectVersion": 42, "note": "Reviewed before export" }`. The graph
  version is checked against the current saved revision; stale requests return
  HTTP `409`. The new checkpoint is stored in one database transaction with an
  `evidence_checkpoint` audit event.

Both endpoints require the same authentication as other Atlas project APIs.

## Installation

This release **includes database migration `0008_evidence_checkpoints.py`**.
Back up your database before applying the patch and deploying the new image.
Docker's standard startup command already runs `alembic upgrade head`; a
manual installation should run `python3 -m alembic upgrade head` before starting
Atlas. The migration creates a small new table and does not rewrite old
investigation records. No new Python package dependencies or API keys are
required.

## Validation

Run `python3 make_frontend.py --check`, `python3 -m pytest -q tests`,
`python3 tests/browser_evidence_provenance_smoke.py`, and `git diff --check`.
Rebuild Docker and confirm the Provenance tab works on a disposable project.
