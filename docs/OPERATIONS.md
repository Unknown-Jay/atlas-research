# Atlas Research v0.5 — Operations and security notes

## Threat model and operating boundary

This is a local-first single-operator educational app, not a public SaaS. It
stores potentially sensitive research entities, relationship evidence and
external provider results. Risks include unauthorized API use, browser XSS,
leaked backups/tokens, inaccurate OSINT inference, malicious remote responses,
local-device compromise, and loss or corruption of storage.

Safeguards implemented:

- API token (when configured), checked with constant-time comparison.
  `ATLAS_REQUIRE_TOKEN=1` fails startup without a token of at least 24 chars.
- No cross-origin write requests unless their origins are explicitly allowed;
  no automatic cookies, and no permissive CORS middleware.
- `TrustedHostMiddleware`: allows `127.0.0.1`, `localhost`, `testserver` by
  default. Set `ATLAS_ALLOWED_HOSTS` explicitly for a private reverse proxy.
- Security headers: no MIME sniffing, framing denied, no referrer, restricted
  camera/microphone/geolocation permissions; API responses are not cached.
- One JSON log per HTTP request with path template (not raw URL), status,
  time, and random request ID. No research query terms or tokens in logs.
- In-process rate limiting on passive provider calls; bounded provider response
  sizes; strict domain validation; no arbitrary user-controlled URL fetches.
- Container running as non-root with read-only application filesystem, no
  extra capabilities, `no-new-privileges`, and loopback-only port publishing.
- Transactional database saves, optimistic version checks, and integrity-checked
  SQLite backups.

**Important limitations:**

- There is no per-user login, RBAC, or durable user activity identity; a shared
  token is single-operator access control only. A token is not a replacement for
  an authentication service in a public deployment.
- The browser's original inline JS/CSS architecture prevents a strict CSP.
  The API token in sessionStorage remains at risk if the page has an XSS bug.
  Do not display this app on an untrusted origin or expose it to other users.
- HTTP on localhost is acceptable for development, but remote transport must
  use a properly configured TLS reverse proxy and stronger identity controls.
  This guide does **not** offer an internet-ready proxy deployment.
- The provider request limiter is in-memory, not shared or durable.
- There are no automated token rotations, scheduled backups, offsite backups,
  live alerting rules, or audited recovery drills.
- Avoid placing secrets, research data, or backups in Git or screenshots.

## Operational commands

| Task | Command |
|---|---|
| Start local SQLite | `./start.sh` |
| Start PostgreSQL stack | `docker compose up --build -d` |
| Inspect stack | `docker compose ps` |
| Read API logs | `docker compose logs --tail=100 web` |
| Inspect liveness | `curl http://127.0.0.1:8000/api/health` |
| Inspect readiness | `curl http://127.0.0.1:8000/api/ready` |
| View private metrics | `curl -H "Authorization: Bearer $ATLAS_API_TOKEN" http://127.0.0.1:8000/api/metrics` |
| View audit events | `curl -H "Authorization: Bearer $ATLAS_API_TOKEN" http://127.0.0.1:8000/api/audit` |
| SQLite backup | `python scripts/backup_sqlite.py` |
| PostgreSQL backup | `bash scripts/backup_postgres.sh` |
| Stop stack (retain data) | `docker compose down` |

## Restoration playbooks

### SQLite

1. Stop Atlas and copy the current database and any sidecars to a private
   rollback directory.
2. Run `python scripts/restore_sqlite.py <backup.sqlite3> restored.db`.
3. Start Atlas with `DATABASE_URL` pointed at the restored file, migrate if
   necessary, and validate `/api/ready`, project counts and evidence.
4. Only replace the original database after validating recovery. Stop Atlas
   before swapping; the script blocks overwrite if SQLite WAL/SHM sidecars
   still exist.

### PostgreSQL via Docker Compose

1. Ensure a verified `.dump` backup is stored outside the Docker volumes.
2. Stop **web writes**, e.g. `docker compose stop web` (leave `db` running).
3. Make an additional safety backup of the current live DB before restoration.
4. Restore carefully; the next command **replaces matching database objects**:

   ```bash
   cat backups/atlas-pg-YYYYMMDDTHHMMSSZ.dump | \
     docker compose exec -T db pg_restore -U atlas -d atlas \
       --clean --if-exists --no-owner --no-privileges
   ```

5. Confirm successful exit status; restart the web app (`docker compose up -d
   web`) and check readiness, project counts and citations.

`pg_restore` can warn about owners or dependencies; inspect its exit code and
output rather than assuming success. This procedure was documented but **not
integration-tested against a running Docker/PostgreSQL stack here**.

## Change management and monitoring

GitHub Actions (`.github/workflows/ci.yml`) runs unit tests, rebuild checks,
migrations and an image build on pushes and pull requests. It **does not deploy
or publish an image**. For planned upgrades, backup first, run CI/tests, inspect
schema changes and apply migrations. Keep a copy of the previous application
and a tested rollback plan.

The `/api/metrics` endpoint exposes HTTP request counters and a latency
histogram in Prometheus format. It requires a bearer token (when enabled).
Configure a trusted scraper with authorization; do not expose the metrics port
publicly. No Grafana dashboard, alert rules or remote monitoring service is
included yet. Health endpoints are available for local health checks.
