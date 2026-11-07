# Atlas v0.31.2 — Advanced Search, Filters & Saved Graph Views

## What this adds

Open **Graph → Advanced Search · Saved Views** in a loaded investigation. Search entity labels, descriptions, citations, external IDs, and recorded URLs; optionally search relationship labels, citations, notes, and provider names. Select one or multiple entity types and restrict relationship evidence to:

- **All relationships:** no minimum citation requirement.
- **Source-backed:** relationships with a citation or recorded source URL. A source field is not itself proof of reliability.
- **Documented + source-backed:** the above plus the explicitly recorded `Documented` confidence flag. This reflects analyst-supplied graph metadata, not an independent verification.

Graph results appear as a read-only SVG preview with clickable entities and a relationship-evidence list. Clicking a preview entity selects/focuses it in the main graph. No new entity, relationship, evidence, provider request, or source attribution is created by search.

### Search semantics and resource limits

- Entity text uses a literal, case-insensitive substring search; `%`, `_`, and `\` have no SQL wildcard semantics.
- If **relationship text is empty**, the search starts with entity records, in saved graph order, then displays relationships whose **both endpoints** are in that selected entity set. A lone entity match can have zero displayed relationships. This is intentional.
- If **relationship text is provided**, the search starts with matching relationships (including matches outside the earliest 200 entities), then includes their endpoints. If entity text is also present, at least one endpoint must match it. When entity types are selected, **both** endpoints must match one of the selected types.
- Each query returns at most **200 nodes and 300 edges**, with smaller adjustable defaults of **100 nodes and 150 edges**. A `truncated` flag warns that the result is incomplete because of a node/edge limit. Narrow the filters rather than treating a capped result as exhaustive.
- SQL statements use typed, parameter-bound conditions. The backend never executes arbitrary SQL from analyst input. All queries are scoped to exactly one authorized investigation.
- Requests supply the active `projectVersion` and return HTTP 409 after a graph revision change. Graph revision checks occur before and after each search. Reload and retry if the case changed.

## Reusable views

A saved view is **only a versioned search definition**, containing the name, filters, and limits. Atlas does not create a second graph copy. Saved views automatically use current investigation evidence on each reopening; **they are not historical snapshots**. Use Atlas's case snapshots and Evidence Vault when you need to preserve past state or original files.

- **Save new view:** stores filters in the investigation (maximum 40 named views per project).
- **Update selected:** requires the last known saved-view version; conflicting edits are rejected with HTTP 409.
- **Delete selected:** also requires the current view version. Deletion removes only the saved filter definition, not investigation data.
- **Inspect results:** available through the browser dialog or the authenticated read-only API.
- The saved views are deleted when the containing project is deleted.

## API contract

`POST /api/projects/{project_id}/graph-search/query` (read-only query, POST because inputs are structured):

```json
{
  "projectVersion": 3,
  "entityText": "example.org",
  "relationshipText": "owns",
  "entityTypes": ["Domain", "Organization"],
  "evidence": "source-backed",
  "maxNodes": 100,
  "maxEdges": 150
}
```

Other routes:

- `GET /api/projects/{project_id}/graph-views` — list names and versioned filter definitions
- `POST /api/projects/{project_id}/graph-views` — create with `{ "name": "...", "filters": { ... } }`
- `PUT /api/projects/{project_id}/graph-views/{view_id}` — update with `name`, `filters`, `expectedVersion`
- `DELETE /api/projects/{project_id}/graph-views/{view_id}?expectedVersion=...`
- `GET /api/projects/{project_id}/graph-views/{view_id}/results?projectVersion=...` — re-run a saved filter against current graph revision

Search returns node/edge arrays, counts, `projectVersion`, `truncated`, `graphModified: false`, and an investigative-caveat notice.

## Permissions and safety

- Individual-user mode: project-assigned viewers may run filtered searches and read saved views. An authenticated user **must supply a valid CSRF token** for the read-only POST. Project editors can create, edit, and delete named views. Unassigned investigations return 404 even when the caller guesses an ID. Legacy mode retains its existing token configuration.
- All saved-view writes generate minimal case audit events without storing private filter text in audit details.
- Queries are local database operations. No third-party requests, additional API credentials, AI services, or paid lookups are needed.
- Saving/deleting views does **not** increment the investigation graph version; it changes only the view-definition version.
- HTML labels and descriptions are rendered as plain text, not injected as executable markup.

## Installation and verification

**Migration `0017`** adds `saved_graph_views`, a project foreign key, and a supporting index. Existing graph data is untouched by migration, but downgrading from `0017` drops saved view definitions. Take a database backup, verify it, and complete the isolated restore drill **before applying this migration**.

```bash
python3 -m scripts.authorization_inventory
python3 make_frontend.py --check
python3 -m pytest -q tests/test_graph_views.py tests/test_user_access.py tests/test_authorization_inventory.py
python3 tests/browser_graph_views_smoke.py
```

The expected classification count is **138 API routes** on the v0.31.2 baseline, assuming owner and access routers are registered. Run the complete pytest suite and existing browser smoke tests before committing. Rebuild all application services together (`web`, `worker`, `scheduler`) using the existing Docker Compose deployment procedure. Verify Alembic revision **`0017`** and readiness after deployment.

## Known limitations

This release does not implement cross-case federated search, natural-language search, graph community clustering, snapshot-based historical views, or arbitrary unbounded pagination. Searching a relationship term returns matching relationships and their endpoints; it does not infer direct associations beyond the saved graph evidence. The read-only SVG is a concise exploration view rather than a replacement for the main editable canvas.
