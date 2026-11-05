# Atlas v0.20 — Research Monitoring

Atlas v0.20 introduces *explicit, passive, public-record monitoring* that runs separately from graph enrichment. It has no access to local command execution or target account login flows. The data returned by a provider is a source observation, not an attribution or proof of ownership.

## Capabilities

- **Domains:** DNS A, MX and NS public records through the existing fixed Google DNS-over-HTTPS provider.
- **Usernames:** exact public GitHub or GitLab account metadata through the existing fixed provider APIs. Only stable account ID, username, public display name and profile URL are compared. It does **not** discover private registrations or correlate identities automatically.
- **Check history:** immutable check records in PostgreSQL with baseline, unchanged, changed or error statuses and their provider links.
- **Change notifications:** source-delta notices requiring acknowledgement inside Atlas. There is no email, webhook, SMS or push delivery.
- **Schedule:** optional embedded scheduler, disabled by default. Manual **Check now** works without enabling the scheduler.
- **Limits:** maximum 20 monitors per project, minimum 60-minute scheduled interval, 60-second manual cooldown, three checks per polling cycle, single web worker.

A first successful check only establishes a baseline. Subsequent differences generate an alert. DNS values are sorted and deduplicated so reordering does not cause false positives. Provider errors and missing public profile responses do not erase the baseline or create account-deletion claims. Renaming a monitored entity automatically pauses that monitor to avoid silently changing its target. Paused monitors may be checked manually; pausing disables unattended checks only.

## Enable unattended checks explicitly

With `docker compose` set this in **your local**, untracked `.env`:

```dotenv
ATLAS_MONITORING_ENABLED=1
```

Then run `docker compose up --build -d web`. For a manual-only system leave it at `0` (the default). A restart is required after changing this flag.

**Important:** the current embedded scheduler is intended for the existing single-operator, **one Uvicorn worker** deployment. There is no external queue, distributed lock, or automatic resumption of in-flight network requests. On restart, an interrupted check is marked as such and waits before retrying. Persistent monitors, last-good snapshots, notifications and history survive restarts in PostgreSQL. Checks are only scheduled while the web service is running.

The web container must be able to make outbound HTTPS requests to the fixed provider endpoints. DNS and account provider terms/quotas still apply. Providers may log the identifier queried, even though the target itself is not actively probed. Use appropriate privacy and authorization practices, especially for personal usernames.

## User workflow

1. Open **Monitoring → Research monitors** or run `monitor open` in the Operations Console.
2. Select an existing Domain or Username entity, provider and interval (1 h, 6 h, 24 h, 7 d).
3. Click **Create monitor** and **Check now** to establish a baseline.
4. Enable scheduling in `.env` to run future checks without manual interaction, or continue manually.
5. Visit **Monitoring → Change notifications** and **Check history** for evidence-linked comparisons.
6. Review any difference. If it's relevant, add an observation or graph relationship through the existing analyst review/creation UI. Monitoring never writes to the graph.

CLI inside Atlas: `monitor open`, `monitor list`, `monitor notifications`, `monitor history`. These are Atlas commands, not Bash/Zsh commands.

## Data and schema

Alembic migration `0006` introduces `research_monitors`, `monitor_checks`, and `monitor_notifications`, all project-scoped with `ON DELETE CASCADE` foreign keys. Monitor configuration is stored in PostgreSQL, not browser local storage. A check stores a restricted public-data snapshot and a small delta of added, removed or changed fields; no raw provider responses, account bios, private emails or credentials. Deleting a monitor removes its check history and notices. Deleting an investigation also removes its monitors.

The graph's `projects.version` is **not** incremented by monitoring results. Graph snapshots are also unaffected. `/api/health` identifies `0.20.0`.

## API

- `GET /api/monitoring/catalog`
- `GET /api/projects/{project_id}/monitors`
- `POST /api/projects/{project_id}/monitors` with `entityId`, `kind`, `intervalMinutes`, `projectVersion`
- `POST /api/projects/{project_id}/monitors/{monitor_id}/state` with `enabled`
- `POST /api/projects/{project_id}/monitors/{monitor_id}/run`
- `GET /api/projects/{project_id}/monitors/{monitor_id}/history`
- `DELETE /api/projects/{project_id}/monitors/{monitor_id}`
- `GET /api/projects/{project_id}/monitor-notifications`
- `POST /api/projects/{project_id}/monitor-notifications/{notification_id}/read`

All routes except `/api/health` and `/api/ready` remain behind the existing Atlas token protection when enabled. No per-user RBAC is provided by the current single-operator auth system.

## Verification

`python -m pytest -q tests` includes provider normalization, API isolation, baseline/changed/error handling, acknowledgement, no graph mutation, record persistence, pause/resume, rename guard and deletion cleanup. `python tests/browser_monitoring_smoke.py` runs the actual UI with a simulated provider and an authenticated test database. The tests do not make real provider calls; test live connectivity separately on your own Docker deployment.

**Deployment:** Back up PostgreSQL, apply the patch against the committed v0.19 source, run the frontend builder and tests, then rebuild the web container. The existing Compose startup applies `alembic upgrade head` automatically. Do not delete the database volume.

If an in-flight manual request is interrupted by a process crash while automatic scheduling is off, its check lease may appear as `running` for up to five minutes. A subsequent manual check safely recovers an expired lease; it does not silently duplicate a still-active provider call.
