# Atlas Research v0.16 — Research Workflow Engine

## Scope

Workflows execute **bounded, passive, public-data transforms** against entities already
saved in a project. This is a local, single-operator execution engine, **not** a
multi-worker production queue or a monitoring service.

The execution engine never adds nodes or edges by itself. Results are staged as
observations in the `workflow_runs` table. A separate analyst action selects
which findings to import. This is guarded by a project revision check.

### Built-in workflow templates

| Template | Accepted input | Steps | Interpretation |
| --- | --- | --- | --- |
| `domain-footprint` | Domain | RDAP → DNS NS → DNS MX → certificate transparency | Historical and public domain infrastructure; **not ownership** |
| `username-profiles` | Username | Exact GitHub → exact GitLab lookup | Independent candidate public profiles; **not identity proof** |
| `email-infrastructure` | Email | Email structure + public MX | Domain-level signals; **not mailbox existence** |
| `phone-metadata` | Phone | Offline numbering metadata | Numbering allocation; **not location or subscriber identity** |

Up to **four saved source entities** of the required type per run. At most two
active workflows per investigation. New jobs cannot be created with arbitrary URLs,
free-form usernames or phone numbers: add and save an entity first. External providers
are fixed and have bounded requests and response sizes in existing provider modules.

Each transform has at most **two automatic retries** for transient HTTP 429/502/503/504
failures. Retry delay is short and bounded. Jobs use per-provider in-process serial
execution and a budget of **10 calls/minute per provider per process**. When exhausted,
Atlas records a rate-limit status rather than silently making more calls.

## Using the application

1. Select an investigation with saved Domain, Username, Email or Phone nodes.
2. Open **Workflows → Open workflow engine** or type `workflow open` in the command console.
3. Choose a workflow template, select up to four existing entities and a retry limit.
4. Start. View progress and provider errors; cancel if necessary.
5. When the run shows **Awaiting review**, inspect each staged finding and explicitly
   select the ones to import. Checkboxes are **unchecked by default**.
6. Click **Import approved findings**. Atlas verifies the current project version and
   atomically creates approved sourced nodes/edges in PostgreSQL. Or choose **Dismiss**.

Commands: `workflow open`, `workflow list`, `workflow run domain-footprint`,
`workflow run username-profiles`, `workflow run email-infrastructure`,
`workflow run phone-metadata`. `workflow run` opens the panel for confirmation,
not an unattended execution path. No system-shell access is exposed.

## API

All endpoints use Atlas's existing authentication middleware. Calls assume the
single-operator API token is configured when required.

- `GET /api/workflows/catalog` — templates.
- `GET /api/projects/{pid}/workflows` — recent runs.
- `POST /api/projects/{pid}/workflows` — start with `{ "template":"domain-footprint", "entityIds":["saved-node-id"], "maxRetries":1 }`.
- `GET /api/projects/{pid}/workflows/{rid}` — steps, errors and staged findings.
- `POST /api/projects/{pid}/workflows/{rid}/cancel` — request cancellation.
- `POST /api/projects/{pid}/workflows/{rid}/retry` — clone a failed/interrupted/cancelled run.
- `POST /api/projects/{pid}/workflows/{rid}/approve` — `{ "indices":[0,2], "projectVersion":7 }`; empty indices dismiss all.

HTTP 409 indicates the investigation changed or the run is no longer awaiting
review. Reload the project rather than overriding newer graph data. Successful
approval increments the project revision and writes an audit entry.

## Database changes

An **Alembic 0003 migration** creates `workflow_runs`. Existing investigation
entities and edges are not changed by the migration. The Docker entrypoint already
runs `alembic upgrade head`; for local development use:

```bash
python3 -m alembic upgrade head
```

Always take a PostgreSQL backup before deploying a schema migration.

## Operational limitations and safeguards

- **In-process jobs are not durable workers.** Restarting the FastAPI process can
  interrupt jobs. When a stale run is opened, Atlas labels it `interrupted` and
  allows an analyst to retry it. It does not resume automatically.
- **Not suitable for horizontal scaling.** The provider budget, cancellation and
  task registry are per process. Use one Uvicorn worker as in the supplied Compose
  configuration. A durable job queue and distributed quotas are future work.
- Provider rate limits still apply on top of Atlas's local caps. No private account
  enumeration, password recovery probing, SMTP verification or broad username sweeps.
- Some providers may log the queried domain, handle, email or phone number.
  Comply with their terms and applicable privacy law; retain only necessary data.
- Staged findings are versioned observations. A current lookup does not prove that
  historical infrastructure is active, nor do public handles establish identity.
- Never store API keys or real case data in Git. Workflows do not need new credentials.
- No automatic repeat/scheduled monitoring is included in v0.16.

## Testing

```bash
python3 -m pytest -q tests
python3 make_frontend.py
git diff --exit-code -- app/static/index.html
python3 tests/browser_workflow_smoke.py  # optional Chromium/Playwright smoke test
```

The tests stub public providers and use fictional source data. They check batch
limits, retries, cancellation, explicit approval, graph-version conflicts, and
browser-to-API persistence. Verify live provider connectivity separately on your Mac.
