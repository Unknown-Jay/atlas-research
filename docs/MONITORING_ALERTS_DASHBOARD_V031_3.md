# Atlas v0.31.3 — Monitoring Alerts & Intelligence Dashboard

## What this release adds

Open an investigation, then choose **Monitoring → Intelligence dashboard** (or run `monitor dashboard` in the Operations Console). The dashboard summarizes its existing, authorized monitors and alerts. It does **not** run provider lookups, query arbitrary URLs, mutate the graph, or enable background scheduling. It is safe to use with `ATLAS_MONITORING_ENABLED=0`, which remains the default.

- **Coverage and health:** counts of configured, pending, healthy, paused, and attention-needed monitors. An enabled monitor is attention-needed after a check error, or if automatic scheduling is enabled and a due check is more than 15 minutes overdue. These are operational states, not provider reliability scores.
- **Alert priority:** `high` when a normalized DNS record disappears or a stable public profile account ID changes; `medium` for ordinary additions or profile metadata changes. A priority indicates *review urgency*, not risk, malicious activity, ownership, identity attribution, or confirmed deletion. No alert is emitted for the initial baseline, unchanged records, or transient provider errors.
- **Change context:** recent notifications show their recorded before/after delta and check timestamp. Analysts can navigate to the full check history and existing provider-source citation.
- **Review workflow:** assigned editors can mark alerts as reviewed with a required note or reopen a reviewed alert. Each transition saves the reviewer ID and time and produces a minimal audit event. A compare-and-set condition rejects stale concurrent updates (HTTP 409). The existing `Mark read` button/API remains supported for earlier clients, without requiring a note.
- **Dashboard bounds:** at most 20 configured monitors, the latest 20 alert details, and 20 recent provider checks are returned. **Total open-alert counts are queried independently** and include older alerts. The UI explicitly warns when the recent list is truncated. No external calls are made while loading the dashboard.

Alerts are scoped to one investigation, and viewing a dashboard does not increment the graph version. Individual-user mode enforces the existing case grants: assigned viewers can read, only editors can review or reopen, and users without a grant receive a not-found response. All browser text—including review notes—is rendered as text, not HTML.

## API additions

- `GET /api/projects/{project_id}/monitoring/dashboard` — read-only overview with `monitorCount`, `monitorHealth`, `unreviewedCount`, `unreviewedPriority`, `recentAlerts`, `recentChecks`, and `recentAlertsTruncated`.
- `POST /api/projects/{project_id}/monitor-notifications/{notification_id}/review` — review state transition; requires project editor access, an active session, and a CSRF header in users mode. Request example:

```json
{
  "reviewed": true,
  "expectedReviewed": false,
  "note": "Compare the retired A record to independent DNS evidence before making a graph claim."
}
```

Use `reviewed:false, expectedReviewed:true, note:""` to reopen. The note is limited to 500 characters. A stale `expectedReviewed` returns HTTP 409; same-state updates return HTTP 422. The original `.../read` endpoint is unchanged in shape and stays backward compatible.

The existing notifications list now also includes `priority`, `reviewNote`, `reviewedAt` and `reviewedBy`. The data is returned only through the investigation-scoped API.

## Migration, backup and deployment

Migration **`0018`** adds four fields to `monitor_notifications`: `priority`, `review_note`, `reviewed_at`, `reviewed_by`. Historical alerts receive a default `medium` classification; Atlas does **not retroactively infer priorities** from earlier snapshots. Existing read flags and stored check histories are preserved. Downgrading to `0017` removes the new review fields and notes, so retain the verified database backup.

Before deployment:

```bash
BACKUP_NAME="atlas_before_v0313_$(date +%Y%m%d_%H%M%S)"
python3 -m scripts.backup_restore backup --name "$BACKUP_NAME"
ARCHIVE="$HOME/Atlas_Backups/$BACKUP_NAME.dump"
python3 -m scripts.backup_restore verify --archive "$ARCHIVE"
python3 -m scripts.backup_restore drill --archive "$ARCHIVE"
```

Verify archive path against your local backup configuration before proceeding. After applying the patch and passing tests, rebuild all services together: `docker compose up --build -d --force-recreate web worker scheduler`. Verify `/api/ready` and that `docker compose exec -T web python -m alembic current` reports **`0018`**.

Validation commands:

```bash
python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests/test_monitoring_dashboard.py tests/test_research_monitoring.py tests/test_user_access.py tests/test_authorization_inventory.py
python3 tests/browser_monitoring_dashboard_smoke.py
python3 tests/browser_monitoring_smoke.py
```

Expected authorization inventory: **140 route/method entries**, including the 21 owner and 11 user-access endpoints. The GitHub browser job runs the new dashboard smoke test. The PostgreSQL and Docker checks must still pass on the user's environment and in CI.

## Operational limitations

The release does **not** introduce email, webhooks, OS notifications, automatic graph writes, automated claims of compromised infrastructure, arbitrary webpage fetching, or a second monitoring scheduler. Current providers remain bounded DNS A/MX/NS and vetted public GitHub/GitLab profile lookups. The alert note is a mutable *current* review note; audit records capture transitions, not a complete copy of each past note. A later collaboration release can introduce append-only review history. Retain regular backups of the monitoring data and notes.
