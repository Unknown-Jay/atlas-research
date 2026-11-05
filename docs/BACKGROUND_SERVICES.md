# Atlas v0.22 — Background Services & Durable Research Jobs

This release separates the **web/API**, **research worker**, and **monitor scheduler**. It does not add new data providers or change how analysts approve graph imports.

## Deployment

For the Docker deployment, three application services use the same versioned image:

- `web` handles authenticated requests and stages queued work in PostgreSQL. It does **not** execute scheduled checks or workflows.
- `worker` leases and executes persisted workflow and monitor jobs, saves reviewable results, and never imports findings automatically.
- `scheduler` enqueues due, enabled monitoring checks only when `ATLAS_MONITORING_ENABLED=1`.

**Start all services:** `docker compose up --build -d`, **not** `docker compose up -d web` (which leaves workflows waiting). `docker compose ps` should list `db`, `web`, `worker`, and `scheduler`. To view logs: `docker compose logs --tail=100 worker scheduler`. API status: `GET /api/system/background` (requires your normal API authentication). Status shows service heartbeats; it reports missing or stale processes without leaking research identifiers.

PostgreSQL migration **0007** adds `background_jobs` and `service_heartbeats` only. Back up PostgreSQL before running the migration. A single worker replica and a single scheduler replica are recommended: the HTTP-provider budgets are not yet globally distributed among workers. Both external services must use the same `DATABASE_URL` as the web service.

## Execution and safety

1. API validates a saved project entity and creates a `WorkflowRun` and a `BackgroundJob` in the same transaction.
2. Worker atomically claims a queued job, assigning a random fencing token and two-minute lease.
3. Worker refreshes the lease during long-running work. The next worker can reclaim a job only after the lease expires.
4. Transient process interruptions may cause a provider lookup to execute **more than once** (at-least-once delivery). Once the retry budget is exhausted, jobs stop and the workflow is marked interrupted.
5. Provider results are *staged*. Only an explicit, revision-checked `approve` action can modify a graph.
6. Cancelling a queued workflow prevents execution; cancelling a running one is checked by the worker, with an expected delay up to the provider's timeout or the next cancellation poll.
7. Monitoring checks establish and update baselines, change records and in-app notifications. A provider failure is never interpreted as a record deletion. A stale worker cannot publish a result after losing its lease.

**Not yet provided:** exactly-once external API calls, distributed provider-rate budgets, manual per-job reprioritization, multiple independent worker replicas, and a resumable individual workflow step cursor. On reclaim, the entire workflow may execute again and overwrite its *unapproved staged findings*. Approved graph data remains protected by the existing API revision checks.

## Local development and tests

Local SQLite test runs retain `ATLAS_BACKGROUND_MODE=embedded` so existing tests continue to work. Docker Compose sets `ATLAS_BACKGROUND_MODE=external`; the latter requires PostgreSQL. Use `python -m pytest -q tests` for unit/regression checks, and the GitHub Actions PostgreSQL job for migrations + real database behavior. Docker cannot be verified from every environment; validate `docker compose ps` and the background status endpoint on your Mac.

## Deployment checklist

1. Merge the tested release branch and back up PostgreSQL with `bash scripts/backup_postgres.sh`.
2. Verify `ATLAS_MONITORING_ENABLED=0` initially unless unattended checks are desired.
3. Apply patch, run `python make_frontend.py --check` and `python -m pytest -q tests` in `.venv`.
4. Run `docker compose up --build -d` so `worker` and `scheduler` start alongside `web` and `db`.
5. Verify API `/api/health` reports v0.22.0 and `/api/system/background` reports recent worker/scheduler heartbeats. A brief startup delay is normal.
6. Run a disposable workflow, confirm `queued → running → awaiting_review`, review one finding, approve it, restart the worker and confirm previously approved graph data is intact.
7. Enable monitoring only when desired and ensure a scheduled baseline is created before expecting change alerts.

### Rollback

Rollback application code only after considering the database migration. New queue tables are additive; **do not delete the PostgreSQL volume**. If reverting to v0.21, first disable external worker/scheduler and stop the extra Compose services; v0.21 does not consume v0.22 queue jobs. Retain a backup and do not run migration downgrades on important production data without rehearsal.
