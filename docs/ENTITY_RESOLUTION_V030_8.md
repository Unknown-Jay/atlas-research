# Atlas v0.30.8 — Entity Resolution & Controlled Merging

## Scope and interpretation

This release introduces deterministic **candidate suggestions** and **explicit analyst-reviewed** graph consolidation. A matching identifier or normalized value is an investigative lead, not evidence that two natural persons, companies, accounts, or devices are the same real-world subject. Atlas never merges entities automatically.

The Graph Intelligence dialog now includes **Resolve entities**. Select two saved entities of the same type (source to remove, target to keep) and click **Preview merge**. Review original edge citations, source links, collection membership, dated observations, and any collapsed self-links. Enter a 10–500 character rationale and explicitly confirm before approving. The target's metadata is retained unchanged; the source's metadata is preserved in the merge journal and automatic pre-merge graph snapshot. The source is removed from the live graph and its incident edges are redirected, preserving original edge IDs, labels, confidence, citations, URLs, observation dates, providers, and notes. Any edge that becomes a self-loop is removed from the live graph but recorded for reversal.

Suggested matches use the same entity type plus an identical stored external identifier, normalized domain, normalized email, canonical IP literal, or E.164 phone number. Human names and organization names alone do **not** produce automatic suggestions; analysts can still review a pair manually. Multiple candidates are bounded and do not use quadratic pair enumeration.

## Guardrails

- Preview and approval require the current `projectVersion`. Approval also requires the server-computed `previewToken`, a SHA-256 of the reviewed graph and linked-evidence impact. Stale approvals fail with `409`.
- Both entities must exist within the same investigation and have the same type. Conflicting nonempty `externalId` values prohibit merging.
- Active workflows block a merge until completed or canceled. Any monitor on the entity being removed blocks a merge until the monitor is removed or reassigned. This avoids racing asynchronous research against deleted identities.
- Collections, registered source links, and dated observation links are retargeted in the **same database transaction** as the graph edit. Duplicate links are eliminated while preserving first-seen ordering.
- A merge creates a full graph recovery snapshot and an immutable-at-API-level operation journal with the original source entity, affected edges, original evidence links, project revision, and a post-merge graph fingerprint. An audit event records the operation without duplicating sensitive labels in the global audit table.
- **Undo** is allowed only at the exact original post-merge graph revision and only when the graph fingerprint and every affected linked-evidence record match the post-merge state. Otherwise Atlas refuses automatic undo and the analyst can examine the saved recovery snapshot; snapshots do not automatically revert source-register links, so manual review may be required.
- In individual-user mode, viewers may read suggestions, preview with valid CSRF, and view merge history. They cannot merge or undo. Only editors (with permitted user role) may change the graph. All endpoints are project-scoped.
- API request bodies are validated, source/target IDs are restricted to saved graph records, and all database writes occur in one transaction with a version compare-and-swap guard.

## API endpoints

| Method | Route suffix under `/api/projects/{project_id}/entity-resolution` | Purpose |
| --- | --- | --- |
| `GET` | `/suggestions?limit=50` | Bounded, read-only candidate list |
| `POST` | `/preview` | Full same-type merge impact and review token, read-only but CSRF-protected |
| `POST` | `/merge` | Analyst-approved, revision-checked merge with reason and preview token |
| `GET` | `/history?limit=20` | Project-specific decision journal |
| `GET` | `/merges/{merge_id}` | Inspect archived original entity and evidence records |
| `POST` | `/merges/{merge_id}/undo` | Strict, revision-checked safe inverse |

## Upgrade and operational verification

This release adds migration **0014** (`entity_merges`) without changing or deleting any existing graph records during migration. As usual, create a PostgreSQL backup, verify it, and perform an isolated restore drill **before** rebuilding the containers and running migrations.

Run from the Atlas repository root:

```bash
python3 -m pytest -q tests/test_entity_resolution.py tests/test_user_access.py
python3 tests/browser_entity_resolution_smoke.py
python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m alembic heads
```

All browser smoke checks use local synthetic data without outbound OSINT lookups. In CI, the PostgreSQL integration job tests the SQL migration; the browser-smoke job exercises the actual review, merge, and undo UI.

For owner review, compare `entity_merged` and `entity_merge_reversed` audit entries with the saved resolution history and recovery snapshots. Never interpret merging two graph records as proving real-world identity.

## Known limitations

- Resolution covers duplicate graph records **inside one investigation**. Cross-investigation entity resolution is deferred.
- Fuzzy name matching, identity inference, automatic merging, background auto-resolve and batch merge are deliberately excluded.
- The first release uses strict whole-graph version/fingerprint checks for automatic undo. An unrelated later graph edit makes automatic undo unavailable; retain snapshots and backups for manual recovery.
- Existing evidence checkpoints remain append-only; merging creates new graph versions but does not retroactively change old provenance hashes. Create a new checkpoint if you need to attest the post-merge state.
