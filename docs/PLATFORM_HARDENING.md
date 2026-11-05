# Atlas v0.21 — Platform Hardening

This release does not change the graph schema or add a database migration.
Its goal is safer, repeatable development and observable deployment.

## Frontend architecture

`frontend/src/shell.html`, `frontend/src/atlas.css`, and
`frontend/src/atlas.js` are the maintained frontend sources.
Run `python make_frontend.py` to generate the deployable
`app/static/index.html`. Run `python make_frontend.py --check`
in CI or to detect a stale generated file.

Historical `frontend_phase*_patch.py` scripts are archived and no longer
executed. **Do not add new phases to them.** Future changes belong in the
maintained source. Version is defined in `app/version.py`.

The UI still uses one bundled, inline CSS/JS page for backwards compatibility.
This is not a JavaScript framework migration or strict Content Security Policy.

## Performance measurements

Run `python -m scripts.benchmark_graph --nodes 500 --edges 1200`. It generates
fictional graph data only. Results include graph index build, clustering,
shortest-path, correlation analysis and CSV import preview times. There are
no externally hosted data requests and no real investigation DB changes.
Record timings on your own Mac before and after future changes; compare
the same node/edge counts and Python version. The CI job reports numbers
without fragile timing gates. Browser frame-rate and real-world high-degree
graphs still require separate profiling.

## Reliability and diagnostics

`GET /api/health` returns the running application version (liveness).
`GET /api/ready` requires a working database and, if unattended monitoring
is enabled, a running scheduler task. Docker health checks use readiness.
`GET /api/system/build` is API-token-protected when token auth is active;
it reports the application version, frontend SHA-256 and monitoring flag.
Use it to diagnose stale Docker builds; it contains no secrets.

Validate a local PostgreSQL custom-format backup (read only):

```bash
bash scripts/backup_postgres.sh
bash scripts/verify_postgres_backup.sh backups/YOUR_BACKUP.dump
```

Catalog validation **does not prove full restoration**. Keep doing
periodic isolated full restore drills. Never run `docker compose down -v`
against your working instance.

## Integration tests

Default local test: `python -m pytest -q tests`. PostgreSQL integration tests
are skipped unless `ATLAS_TEST_DATABASE_URL` is explicitly defined.
The GitHub Actions pipeline creates an ephemeral PostgreSQL 16 database
named `atlas_test`, applies all migrations, tests API persistence and
optimistic concurrency, and tears down the disposable test environment.
A separate Docker job builds and starts both services with disposable
CI credentials, checks `/api/ready` and `/api/health`, and removes only
its isolated `atlas-ci` Compose project and volumes.

For local PostgreSQL tests, use a *separate throwaway* database named
`atlas_test`, set BOTH `DATABASE_URL` and `ATLAS_TEST_DATABASE_URL`
to its connection URL before starting Python, migrate it first, then run
`python -m pytest -q tests/test_postgres_integration.py`. The tests refuse
to run if the database name is not exactly `atlas_test`. Do not point them
at your research database.

## Limits / next steps

- In-process scheduler and in-memory rate limits still require one web worker.
- No durable queue or distributed task scheduler has been introduced.
- Frontend CSS/JS are source-separated but still bundled inline for compatibility.
- No load-test or browser FPS claim is made from these synthetic benchmarks.
- Docker and PostgreSQL runtime checks must be confirmed in the user's environment.
