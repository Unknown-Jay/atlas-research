# Atlas Research v0.33.1 — Background Service Reliability & Recovery

## Scope and guarantees

The external `worker` and `scheduler` run background loops, **not HTTP servers**. A web-image readiness health check against `127.0.0.1:8000` therefore always fails in those containers. This release replaces the v0.32.1.1 temporary `healthcheck: test: ["NONE"]` overrides with a **database heartbeat probe** for each role. It is intentionally failure-detecting, not a substitute for service-level job-delivery guarantees.

The operator's local `compose.yaml` is updated by an included, validation-first helper. The implementation does not change the web or database health checks and does not require an Alembic migration (database remains at `0025`).

A role probe exits successfully only if the database `service_heartbeats` record for that role is present and recent (no older than 180 seconds, no more than 30 seconds in the future). A DB error, absent heartbeat or stale heartbeat causes an unhealthy status. The health check itself does not publish new heartbeats, restart containers, requeue work, contact external sources or alter the graph.

**Operational caution:** Docker Compose `restart: unless-stopped` does **not** restart a container merely because its health changes to `unhealthy`. Operators should investigate the worker/scheduler logs, heartbeat records and job leases and use established recovery procedures. Stale leases are not automatically treated as safely retryable: an external request could have succeeded before the worker lost its lease.

## Read-only per-case recovery metrics

The existing **Monitoring → Operations & trends** screen now displays additional counters for the selected investigation's `monitor` jobs only:

| Counter | Meaning |
|---|---|
| Ready queued | Queued jobs whose `available_at` time is due |
| Overdue queued | Queued jobs more than five minutes past their `available_at` time |
| Delayed retries | Queued jobs with `attempts > 0` and a future `available_at` time |
| Active leases | Leased/running jobs with a nonexpired lease deadline |
| Expired leases | Leased/running jobs with a lease deadline in the past |

These are *point-in-time indicators*, not conclusions about provider results or a demand to reissue requests. The endpoint already requires the caller's case grant; it returns counts, **not** job identifiers, errors, instance IDs, credentials, or provider data. No automatic retry, cancellation, requeue, graph mutation, or alert suppression is introduced.

## Local Compose change

After applying the Git patch, run from the Atlas checkout:

```bash
python3 scripts/atlas_background_health_compose.py --check
python3 scripts/atlas_background_health_compose.py --apply
docker compose config --quiet
```

The helper operates only on `services.worker` and `services.scheduler`; it recognizes a temporary `["NONE"]` override or an absent override and refuses to replace an unfamiliar custom check. It verifies the candidate using `docker compose config --quiet` **before** writing the tracked file. Its output must be reviewed (`git diff -- compose.yaml`) and the generated `compose.yaml` included in the release commit. The same commands are idempotent on rerun. The helper does not modify `deploy/compose.staging.yaml`; review production/staging Compose roles independently before adopting this probe there.

A healthy configuration contains a role-specific check like:

```yaml
  worker:
    healthcheck:
      test: ["CMD", "python", "-m", "app.background_healthcheck", "--role", "worker"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 120s
```

The scheduler uses the corresponding `--role scheduler` argument. If either container remains unhealthy, inspect:

```bash
docker compose logs --tail=100 worker
docker compose logs --tail=100 scheduler
docker compose exec -T worker python -m app.background_healthcheck --role worker
docker compose exec -T scheduler python -m app.background_healthcheck --role scheduler
```

Only continue after confirming a fresh heartbeat is emitted by each role. Do **not** disable the probes to make CI green. If the background loop does not write heartbeats in your exact deployment configuration, stop and inspect the background-services implementation before proceeding.

## Verification and recovery drill

The regression tests exercise: missing/fresh/stale/future-dated heartbeats, correct role selection, refusal on DB errors, SQL-level per-case isolation, queued/overdue/retry/lease counters, read-only behavior, Compose update idempotency and rejection of nonstandard health checks. They intentionally do not simulate a live provider being called a second time.

For operational validation, with appropriate authorization and within an isolated test environment only:

1. Observe both role probes reporting healthy after background loops start; verify the `Monitoring → Operations & trends` status is `current`.
2. Inspect a test job whose `available_at` is in the past and confirm the overdue counter increments without changing job rows.
3. Stop one role in an isolated staging stack, confirm that it stops accepting work, and confirm its last heartbeat ages beyond 180 seconds on the operations dashboard. Do not stop the live production worker just to exercise the health probe.
4. Review existing job-queue lease/reclaim and idempotency safeguards before requeuing any job; require explicit operator sign-off for any external provider replay.

## Limitations

- A recent heartbeat means the loop recently wrote to the database. It does **not** prove that every job is progressing or that external providers are reachable.
- No automated container restart, queue replay, alert notification, migration, or new data retention policy is included.
- Docker health results can briefly be `starting` after a recreation; do not interpret that as failure before the configured start period.
- `ATLAS_BACKGROUND_MODE=external` and normal service/database connectivity are necessary for these role-specific probes. Embedded mode uses the existing web process instead.
