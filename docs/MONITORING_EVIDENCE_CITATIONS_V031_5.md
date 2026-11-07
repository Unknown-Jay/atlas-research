# Atlas Research v0.31.5 — Monitoring-to-Evidence Citations

## Purpose and scope

An editor may explicitly capture an **already reviewed** monitoring change into a durable, investigation-scoped **evidence citation**, containing the observed provider change, original source URL, monitor/check IDs, independent analyst limitations, exact review event and review revision, and a deterministic SHA-256 digest of the frozen JSON snapshot. This is a record of **what a source reported**, not a guarantee that the underlying claim is correct. No network request, source scraping, graph write, graph claim attribution, or Evidence Vault attachment is created. Review events in v0.31.4 remain authoritative review history.

The recorded citation persists even if its original monitor, check, alert or review events are deleted; only the parent investigation is a cascading foreign key. The stored snapshot includes all cited content needed to understand the observation without the source row. A SHA-256 digest detects accidental modification when recalculated; it is **not** a digital signature or tamper-proof audit log.

## API

- `GET /api/projects/{project_id}/monitoring/evidence?limit=30&notificationId=...` — investigation-scoped, newest-first, bounded 1–50. Assigned viewers may read, provided existing access policies authorize the case. `notificationId` is optional. With no filter, results survive monitor removal.
- `POST /api/projects/{project_id}/monitor-notifications/{notification_id}/evidence` — explicit editor action, existing users-mode mutation/CSRF policy applies. JSON `{"expectedRevision":1,"analystNote":"Observed source report, pending independent confirmation."}`. Requires currently reviewed alert and most recent event `action=reviewed`, non-empty review note, matching revision, non-baseline changed check and HTTPS source. Stale state and duplicate captures return 409; invalid/unreviewed input returns 422; missing or cross-case alert returns 404.

New route inventory: previous 141 + two methods = **143**, if there have been no other route changes. Verify against the actual application. Evidence records are immutable through the exposed API; no update/delete endpoints exist. Viewer/role restrictions and CSRF must be confirmed by the local authorization suite and browser tests before deployment.

## Database

Migration `0020` creates `monitor_evidence_citations` and a case/time lookup index. Unique `(project_id, notification_id, review_revision)` prevents repeat captures. The migration preserves `0019` review data. A `0020`→`0019` downgrade **permanently destroys captured citations**; use an independently verified backup/restore instead of casual downgrade.

## Deployment checklist

1. From `~/Archive/Atlas_Research/atlas-research-phase4`, confirm a clean release branch and migration `0019`.
2. Back up PostgreSQL, **verify the archive and run an isolated restore drill** before applying the patch or migrating.
3. `git apply --check patches/atlas_v0_31_5_monitoring_evidence_citations_git.patch`, then `git apply patches/atlas_v0_31_5_monitoring_evidence_citations_git.patch`.
4. `python3 make_frontend.py && python3 make_frontend.py --check`.
5. `python3 -m scripts.authorization_inventory` (expect 143 routes, subject to local changes).
6. `python3 -m pytest -q tests/test_monitor_evidence_citations.py tests/test_monitor_review_history.py tests/test_monitoring_dashboard.py tests/test_authorization_inventory.py`.
7. `python3 -m pytest -q tests` (avoid duplicate historical tests under nested directories).
8. `python3 tests/browser_monitoring_dashboard_smoke.py` and `python3 tests/browser_monitoring_smoke.py`.
9. After tests pass, rebuild: `docker compose up --build -d --force-recreate web worker scheduler`. Confirm readiness and Alembic `0020`.
10. Manually review a changed alert, capture evidence with source note, ensure case-only listing, correct immutable snapshot, no graph changes and surviving removal. Review Git diff, stage intended files (including generated `app/static/index.html`), then commit and push.

## Known limitations

- Not a legally certified evidence chain of custody; SHA-256 alone is not a signature or append-only database protection.
- Evidence citations are not yet Evidence Vault files or verified graph assertions; these are intentionally separate explicit transitions for a later release.
- Case ownership and authorization rely on the project's existing access middleware and `require_project`; do not deploy if owner/viewer tests show mutation rights leakage.
- Captures from legacy `read` acknowledgments (without a v0.31.4 explicit review event) are deliberately rejected.
- Existing v0.31.4 notes are not retroactively converted to evidence. Creation is manual only.
