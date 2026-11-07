# Atlas v0.31.4 — Analyst Collaboration & Review History

## Scope

Add **append-only alert review history** to the existing v0.31.3 monitoring dashboard. Every successful alert review, reopen, or legacy mark-read transition creates a `monitor_review_events` row in the same database transaction as the alert status update. Each event includes a monotonic per-alert revision, reviewer ID, timestamp, the submitted note, action, and before/after review states. Existing review endpoints and the legacy `.../read` response remain compatible; current notes can still change, but historical events are never updated or deleted through the API.

The new **Review history** button expands a text-rendered per-alert timeline in both the dashboard and notifications list. The per-alert history API is read-only, investigation-scoped, and capped at 50 events. The UI loads 30. No external provider requests or graph writes are added. This feature does not introduce real-time presence, assignments, chat, or notifications; those can be separate milestones.

## APIs

- `GET /api/projects/{project_id}/monitor-notifications/{notification_id}/reviews?limit=30` — newest first, bounded 1–50. Assigned viewers may read; unauthorized cases and alerts return 404 under existing access policy.
- `POST /api/projects/{project_id}/monitor-notifications/{notification_id}/review` — existing `reviewed`, `expectedReviewed`, `note` request, plus optional non-negative `expectedRevision`. New clients send `expectedRevision` from the alert's `reviewRevision` field. Stale versions return HTTP 409 (including review→reopen→review ABA). Editors remain required; users-mode CSRF policy is unchanged.
- `POST /api/projects/{project_id}/monitor-notifications/{notification_id}/read` — idempotent compatibility action. Only the first successful transition creates a history event; duplicate acknowledgements return `{id,read:true}` without another event.

`notice_dict` now includes `reviewRevision` (initially zero). Example history entry:

```json
{"id":"<event-id>","notificationId":"<alert-id>","revision":1,
 "action":"reviewed","note":"Verified independently","reviewerId":"<analyst-id>",
 "fromReviewed":false,"toReviewed":true,"createdAt":"<UTC timestamp>"}
```

## Data migration

Alembic `0019` adds `monitor_notifications.review_revision` (integer, non-null, default 0), and creates `monitor_review_events` with a unique `(notification_id, revision)` constraint and an investigation-scoped lookup index. The table is append-only at the application API layer, not tamper-proof at the database-administrator level. Historical v0.31.3 review notes stay intact as **current** state; no earlier events are synthesized. Monitor deletion continues to cascade dependent notices and review events.

**Before deploying a migration**, take a PostgreSQL backup, verify the archive, and run an isolated restore drill. An `0019`→`0018` downgrade **drops the entire event history** and revision numbers, so downgrade is destructive and should only follow a verified backup.

## Installation and checks

From the root of the known v0.31.3 checkout:

```bash
# See your currently configured archive path; review before proceeding.
BACKUP_NAME="atlas_before_v0314_$(date +%Y%m%d_%H%M%S)"
python3 -m scripts.backup_restore backup --name "$BACKUP_NAME"
ARCHIVE="$HOME/Atlas_Backups/$BACKUP_NAME.dump"
test -s "$ARCHIVE"
python3 -m scripts.backup_restore verify --archive "$ARCHIVE"
python3 -m scripts.backup_restore drill --archive "$ARCHIVE"

# After applying v0.31.4 patch, generate the tracked static bundle from frontend source.
python3 make_frontend.py
python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests/test_monitor_review_history.py tests/test_monitoring_dashboard.py \
  tests/test_research_monitoring.py tests/test_user_access.py tests/test_authorization_inventory.py
python3 tests/browser_monitoring_dashboard_smoke.py
python3 tests/browser_monitoring_smoke.py

# Only then deploy services under the documented migration/startup policy.
docker compose up --build -d --force-recreate web worker scheduler
docker compose exec -T web python -m alembic current
# Expect 0019; also verify /api/ready and review-history UI.
```

Since the new GET endpoint adds one method, authorization inventory should now contain **141 route/method entries** if no other routes have changed. Check this against the local inventory before finalizing tests and release. Stage the generated `app/static/index.html` together with frontend source and backend files. Do not blindly stage unrelated local files.

## Validation and caveats

- Earlier notes stored in the mutable v0.31.3 field cannot be reconstructed into a true history. Timeline begins with transitions after `0019`.
- Prior `expectedReviewed` clients are supported, but only new `expectedRevision` clients detect an ABA change that occurred entirely between their earlier GET and subsequent POST.
- Review events are recorded atomically with status transitions; duplicate legacy acknowledgements do not add events.
- Existing authorization, CSRF, provider allowlisting, no graph mutation, bounded data, and scheduling-off defaults should remain unchanged.
- An application-level append-only API cannot prevent a privileged database operator from changing stored rows. Add audit retention, integrity digests, and external log shipping in a later hardening milestone if required.
