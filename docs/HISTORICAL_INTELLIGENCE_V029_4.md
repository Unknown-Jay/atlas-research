# Atlas v0.29.4 — Historical Intelligence

Atlas's **Spacetime → Historical intelligence** is a read-only, project-scoped
review of saved evidence timestamps and *saved graph-state* transitions.
It introduces no new providers, API keys, background jobs, or migrations.

## Access

- **Spacetime → Historical intelligence** in the main menu
- **Historical intelligence** tab in the Spacetime dialog
- `time history` in the Atlas command console
- Authenticated `GET /api/projects/{project_id}/spacetime/history`

## Evidence chronology

The new view displays separate clocks:

| Field | Definition | Sources |
| --- | --- | --- |
| `eventAt` | Date/time asserted in a source or by an analyst | Observation `start_at`, case-source `observed_at`, relationship `observed_at` |
| `recordedAt` | Time that Atlas stored the record (where available) | Observation `recorded_at`, case source `created_at`, transform-run `at` |

An edge with an `observedAt` date but no saved creation timestamp displays
**Recorded: Unknown**, not the observation date or current time. A transform
run uses its execution timestamp in `recordedAt` without implying that its
subject was observed at that time. Day-only dates preserve day-only precision.

Chronology can be sorted by asserted event time or Atlas recording time and
filtered by visible evidence labels. The API returns the latest 400 dated /
recorded records with an explicit truncation indicator. A record having only
`recordedAt` is included. Source URL links are restricted to HTTP(S) and are
opened without page opener access.

## Saved graph-state transitions

The server compares successive named case snapshots and the most recent
snapshot with the current graph. For each interval, it reports:

- Added, removed, and modified saved entities and relationships
- The subset of changed relationships touching an IP address, domain, or
  other supported infrastructure-type node
- Field-level before/after values for inspection
- Snapshot names, graph revisions, and save timestamps

Graph positioning (`x`, `y`) is excluded, and record ordering is irrelevant.
The server compares the **latest 40** snapshots and returns a maximum of **60
change details per interval**; total change counts are not truncated. A
snapshot comparison is **not** historical DNS, Whois, ownership, or routing
truth. Intermediate edits may be missing when no snapshots were taken.

`to.savedAt` is null for the current graph, as the graph itself is not a named
historical snapshot. This prevents implying a precisely dated observation.

## Privacy, scope, and guarantees

- Access is protected by the existing Atlas API security middleware.
- Every query is limited to the requested investigation project.
- Rendering uses text nodes, not untrusted HTML interpolation.
- It performs no external requests, graph edits, or automatic correlation.
- Source dates, citations, and provider assertions are not independently
  verified by this feature.
- SQLite may deserialize server-generated UTC date columns without timezone
  metadata; these are interpreted as UTC because Atlas writes them in UTC.
- All ISO timestamps with explicit offsets are normalized to UTC; date-only
  timestamps remain calendar dates.

## Local validation

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_historical_intelligence_smoke.py
python3 tests/browser_spacetime_smoke.py
```

No Alembic migration is necessary for v0.29.4. The existing v0.29.3 migration
`0008` remains the schema head.
