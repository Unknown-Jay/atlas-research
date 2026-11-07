# Atlas v0.31.0 — Visual Investigation Workflow Builder

## Scope

Research → **Visual Workflow Builder** designs and saves small, project-scoped directed acyclic graphs (DAGs) of the **server-installed Transform Hub** adapters. The starting node is an entity already saved in the current investigation. For every stage, select a supported transform and choose either the starting entity or a previous stage as its source. A stage may branch off a previous stage or directly off the seed. Stage outputs are filtered against the next transform's declared input types. The editor shows connected cards; it does not accept custom scripts, URL endpoints, executable manifests, or arbitrary SQL.

This initial workflow builder is **not** the existing scheduled/background workflow runner. Execution is user-initiated and synchronous within the API request; long-running, resumable, distributed workflow orchestration is a later milestone. The existing research workflow APIs remain intact.

## Safety and provenance

- **No automatic graph changes.** Execution returns read-only findings and saves a project-scoped run journal. Each finding retains `originStep`, `parentStep`, `parentType`, `parentLabel`, source URL, citation, and confidence. These are claims from external sources, not verified attribution.
- **Direct-import limitation:** only results directly derived from the original saved graph entity can be offered to Atlas's existing analyst-review and import dialog. Downstream findings have a different immediate parent; they remain visible and exportable in full execution JSON, but cannot be silently attached to the original seed. An analyst may separately investigate or import their true parent in a later research action.
- **Limits:** four stages maximum; eight transform-adapter invocations maximum; two inputs per stage; twelve findings per call; 48 findings total; ten seconds per adapter invocation. No retries. An adapter may itself make several bounded provider HTTP requests; this is an adapter invocation cap, not a guarantee of eight network requests. The runner handles unavailable providers, API failures, missing compatible results, and exhausted budgets explicitly.
- **Credit protection:** billable transforms are excluded from saved plans, and the optional-paid adapter is executed only with `allowPaid=False`; provider keys never enter browser payloads. Optional-provider availability is checked again at execution.
- **Permissions:** only editors with project grants can save, edit, delete, or execute; viewers with a project grant may inspect plans and historical evidence and validate a read-only preview with a valid CSRF token. The server revalidates permissions, project version, seed identity and workflow definition version before and after each provider request; revocation discards responses and prevents saving a run. Legacy mode preserves existing token authentication.
- **Data retention:** executions persist normalized citations and findings in `visual_workflow_runs`. Deleting an investigation cascades into its workflows and run history. A workflow with existing runs cannot be deleted through its API, protecting provenance. Inspect exports carefully before sharing: they can include sensitive investigative material.
- **Optimistic workflow edits:** updates require the current definition version; concurrent changes return HTTP 409.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/projects/{id}/visual-workflows/plan` | Validate typed DAG without calling providers; permitted for case viewers (with CSRF) |
| GET | `/api/projects/{id}/visual-workflows` | List saved definitions |
| POST | `/api/projects/{id}/visual-workflows` | Save a definition |
| PUT | `/api/projects/{id}/visual-workflows/{flow_id}` | Update using `expectedVersion` |
| DELETE | `/api/projects/{id}/visual-workflows/{flow_id}` | Delete unused definition only |
| POST | `/api/projects/{id}/visual-workflows/{flow_id}/execute` | Run bounded read-only chain using `{nodeId, projectVersion}` |
| GET | `/api/projects/{id}/visual-workflows/{flow_id}/runs` | List up to 15 prior runs |
| GET | `/api/projects/{id}/visual-workflows/{flow_id}/runs/{run_id}` | Inspect complete historical findings |

Example definition:

```json
{
  "name": "Domain registry review",
  "seedType": "Domain",
  "steps": [
    {"id": "registration", "transformId": "rdap", "source": "seed"},
    {"id": "legal", "transformId": "gleif", "source": "registration"},
    {"id": "alternate", "transformId": "rdap", "source": "seed"}
  ]
}
```

The second stage examines supported Organization findings produced by the first; the third is an independent branch from the original Domain. If no compatible findings exist, that stage is skipped. More advanced conditional predicates, scheduling and a drag-and-drop canvas are not yet included.

## Safe upgrade

v0.31.0 introduces **Alembic migration `0015`**, creating the `visual_workflows` and `visual_workflow_runs` tables. It does not rewrite pre-existing investigation graphs or transform history. Before deployment, run the existing v0.30.2 backup, verify, and isolated restore drill. In Docker, rebuild and recreate web, worker and scheduler together so all services run the same code and `ATLAS_ACCESS_MODE`. After startup, verify `/api/ready` and `docker compose exec -T web python -m alembic current` (expected `0015`). Do not use destructive database volume commands.

## Verification

```bash
python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests/test_visual_workflows.py tests/test_authorization_inventory.py
python3 tests/browser_visual_workflow_smoke.py
python3 -m pytest -q tests
```

The browser smoke uses a migrated disposable SQLite database and mocks only the external provider-execution response. Unit/API tests use deterministic fake providers to exercise true backend traversal and provenance. GitHub PostgreSQL integration and live local Docker migration checks remain required before merging.
