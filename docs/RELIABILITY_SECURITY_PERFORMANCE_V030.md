# Atlas v0.30.0 — Reliability, Security & Performance Hardening

This is the first operational-hardening release in the v0.30 series. It extends
v0.29.5 without changing any database tables or Alembic revisions. It requires
no OpenAI API key, paid lookup, or new third-party provider.

## Request-size protection

Atlas now rejects oversized HTTP API write bodies with `413` before parsing
JSON, even if a client omits `Content-Length` and streams data. The default is
**16 MiB per request**, adjustable to between 64 KiB and 64 MiB with
`ATLAS_MAX_API_BODY_BYTES` (set in `.env`, then rebuild/recreate the web
container). An invalid override causes startup to fail rather than silently
ignoring the setting. Read-only API requests are not subject to this body
limit. Larger legitimate graph imports must be split into bounded requests or
have this ceiling raised deliberately by the operator.

This is a process-level safety limit, not an application-wide memory quota, a
reverse-proxy limit, or a substitute for network/firewall controls. It does not
change Atlas's single-operator authentication model.

The HTTP server also sets `Cross-Origin-Opener-Policy: same-origin` and
`Cross-Origin-Resource-Policy: same-origin`, in addition to its existing
no-store, frame-denial, nosniff, and referrer protections. Atlas's inline
frontend remains incompatible with a strict nonce-only CSP; this release does
not claim to provide one.

## Safe local deployment preflight

Run **before** Docker startup:

```bash
python3 -m scripts.local_preflight --env-file .env
docker compose config --quiet
docker compose up --build -d
```

The preflight checks that the configured API token and PostgreSQL password are
unique, non-placeholder values of at least 24 characters. It verifies any
API-size override and warns when unattended monitoring, billable lookups, or
an optional AI provider are enabled. It does not display secrets, change the
configuration, call external providers, or alter saved evidence. Use
`chmod 600 .env` to restrict local credential-file access. The preflight is
additive; existing local deployments remain compatible.

The Compose image name now tracks the release (`atlas-research:v0.30.0`), but
the existing named PostgreSQL volume is unchanged. **Do not use
`docker compose down -v` on a working investigation database.** Always back
up evidence before major version upgrades.

## PostgreSQL and CI

`tests/test_postgres_integration.py` compares the live `alembic_version`
value against Alembic's **current migration head**, rather than a hardcoded
revision. This avoids the obsolete expectation which caused the v0.29.3
PostgreSQL CI failure. CI still creates and migrates a disposable database
named `atlas_test`; the integration test refuses to run against any other
database name or URL.

The existing GitHub Actions Python-version matrix, synthetic graph benchmark,
SQLite migration check, PostgreSQL job, Docker readiness check, and staging
smoke remain. A new `browser-smoke` CI job installs Playwright Chromium, runs
the cross-investigation and Spacetime browser scripts, and sets per-script
execution timeouts to catch non-exiting processes. JavaScript syntax is
checked across the maintained `frontend/src/*.js` files.

## Portable Chromium and screenshots

Fourteen historical `tests/browser_*_smoke.py` scripts now share
`tests/browser_runtime.py`. To run on macOS, install Playwright Chromium:

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
python3 tests/browser_spacetime_smoke.py
python3 tests/browser_hub_bridge_smoke.py
```

The launcher checks `ATLAS_TEST_CHROMIUM`, then `CHROMIUM_PATH`, then
`ATLAS_CHROMIUM` if you want to supply a specific executable. Otherwise it
uses an available system Chromium or the Playwright-managed browser. An
invalid explicit override raises a useful error. Screenshots default to the
operating system temporary directory. Override the destination with
`ATLAS_BROWSER_SCREENSHOT_DIR` or the script's existing screenshot-specific
variable where supported. No script depends on `/mnt/data` being writable.

## Performance and deployment limitations

The existing synthetic benchmark runs in CI with 500 synthetic nodes and 1,200
edges. Its timings are measurements, **not performance guarantees** or
machine-independent pass/fail thresholds. Run it locally to compare changes:

```bash
python3 -m scripts.benchmark_graph --nodes 500 --edges 1200
```

The API body ceiling helps bound peak parser memory per request but is not a
maximum graph-size constraint. Larger production graphs still need browser
profiling, request concurrency controls, and database-specific performance
analysis. Atlas remains a **local-first, single-operator** tool; it does not
introduce TLS termination, per-user permissions, a strict CSP, or a managed
secrets vault. Do not expose port 8000 directly to the public internet.

## Local verification

```bash
python3 -m scripts.local_preflight --env-file .env
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_cross_investigation_smoke.py
python3 tests/browser_spacetime_smoke.py
python3 -m scripts.benchmark_graph --nodes 500 --edges 1200
git diff --check
```

Then run `docker compose config --quiet`, `docker compose up --build -d`, and
`curl -fsS http://127.0.0.1:8000/api/ready` on your local machine. PostgreSQL
integration requires a **separate throwaway** `atlas_test` database and runs
automatically in GitHub Actions; don't point its test variables at your
working investigation database.
