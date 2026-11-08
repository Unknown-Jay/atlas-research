# Atlas Research v0.33.0 — Monitoring Operations & Alert Intelligence

An additive monitoring observability increment. No new tables, no Alembic revision, and no changes to source-capture, graph-promotion, verification, or report approvals.

## Read-only investigation operations view

**Monitoring → Operations & trends** is backed by the project-scoped `GET /api/projects/{project_id}/monitoring/operations` endpoint. The endpoint reuses `require_project` and existing permissions. It never performs a provider request, creates notifications, changes a monitoring configuration, or mutates graph data.

The response includes:

- Health classification for up to 20 monitors: `healthy`, `attention`, `overdue`, `stalled`, `running`, `pending`, `paused`. `overdue` means more than 15 minutes past `next_due_at` **when automatic scheduling is enabled**. `stalled` means a run has remained claimed for more than 5 minutes; it is an operational warning, not proof of a crashed process.
- Exact database-aggregated per-monitor check/error/change counts for the past 24 hours and a seven-day daily-check trend.
- At most eight consecutive error checks sampled per monitor, with an explicit truncated indicator at the limit.
- Per-case background monitor job counts and worker/scheduler heartbeat freshness (`current` under 180 seconds, `stale`, `unreported`, `embedded`). Only role, timestamp, and status are returned—no instance identifiers. The container's Docker health check is independent of this application heartbeat.
- Recurring alert clusters from at most the latest **300 notifications over seven days**. The cluster fingerprint is `SHA-256(monitor ID || NUL || canonical changed fields)`. The API returns at most 30 groups, and explicitly signals truncation. No notifications are merged or suppressed in storage. Each individual notification, review, citation and verification remains intact.

**Important:** change frequency, grouping, urgency and operational status are not threat scores, source reliability ratings, identity attribution, or confirmation of malicious activity. All provider records remain unverified until analysts follow the existing verification process.

## Optional backoff for failed provider checks

The monitoring worker supports `ATLAS_MONITOR_RETRY_BACKOFF=1` as a **new opt-in configuration**. When enabled, failures schedule the next check using consecutive *immutable recorded failures* and the already-allowed interval:

`retry_minutes = min(10080, interval_minutes × 2^min(consecutive_failures−1, 3))`

The first failure waits the normal interval; subsequent consecutive failures wait 2×, 4× or 8×, bounded at 7 days. Successful checks reset the failure streak. This does **not** retry immediately, create additional provider calls, change an existing alert, or bypass monitor authorization and job leases. Without this environment variable, the prior scheduling behavior is retained. In Docker Compose, pass the variable to whichever service actually runs monitoring checks (worker in external mode; web if using embedded mode); changing only the host shell's environment does not necessarily propagate into containers.

## Integration and security

- DB queries are scoped to the requested project and the HTTP route calls `require_project` before reading metrics.
- Samples are bounded; counts are aggregated in the database and old alerts are not enumerated indiscriminately.
- HTTP endpoint is read-only and can be used by an authorized investigation viewer; monitor state and provider operations still require existing editor permissions.
- `ATLAS_MONITORING_ENABLED=0` keeps scheduled collection disabled, without disabling read-only operational summaries.
- Repeated changes are merely grouped in this analytical view, never combined into a single reviewable evidence record.
- No new migration: database remains on revision `0025`; application version changes to `0.33.0`.

## Acceptance checks

1. Run `python3 -m pytest -q tests/test_monitor_operations.py tests/test_monitor_operations_api.py` then `python3 -m pytest -q tests`.
2. Confirm a case viewer can read only the operational data for their granted case, with no writes.
3. Verify a monitor status changes from `pending` to `healthy`, and provider errors are recorded without generating a false change notice.
4. Produce two separate identical public-record changes and confirm one cluster with two occurrences in Operations, **two independent records** in Notifications and preserved history/evidence.
5. Check the seven-day trend, queue counts and worker/scheduler application heartbeats; absent heartbeats must show `unreported` rather than healthy.
6. Exercise optional backoff only with a fake provider or controlled test fixture; never induce repeated real-world network requests just to test the feature.
