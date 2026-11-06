# Atlas Research v0.30.7 — Advanced Graph Pathfinding

## Purpose

Atlas can now compare up to five **distinct, loop-free entity paths** between two saved entities in a single investigation. The analysis is read-only and deterministic. It is **not** entity resolution, ownership attribution, or proof of wrongdoing. Shared IPs/domains can reflect shared infrastructure unrelated to identity.

## Investigation workflow

1. Open a saved investigation in the Graph workspace, then select **Network analysis → Shortest path**.
2. Choose **From entity** and **To entity**. Atlas explores *saved graph records*, not live external providers.
3. Choose up to five routes, a hop ceiling (1–12 in API, preset options in UI), and direction:
   - **Either direction (explore):** treats the graph as undirected *for discovery*, while preserving the actual stored source/target fields in each supporting record.
   - **Stored direction only:** follows the original `source → target` of each saved relationship. This does not establish causality.
4. Choose the evidence criterion:
   - **All:** include any saved relationship, even those without source attribution.
   - **Source-backed:** every path step must have a nonempty citation or source URL field.
   - **Source-backed documented:** every path step must also have the `Documented` confidence category.
5. Optionally select an **Avoid intermediary** entity (API supports up to 50 distinct excluded node IDs). This hides it **from the search only**; it does not remove or edit it in the project.
6. Inspect individual path evidence, its confidence categories, and originating relationship direction. **Highlight path** selects its entities in the canvas without changing or importing relationships.

## API

`POST /api/projects/{project_id}/graph-intelligence/paths/explore`

```json
{
  "sourceId": "entity-a",
  "targetId": "entity-b",
  "evidence": "sourced",
  "direction": "undirected",
  "maxHops": 8,
  "maxPaths": 3,
  "excludeNodeIds": ["shared-host-1"]
}
```

Response includes `projectId`, `projectVersion`, `found`, `paths`, `truncated`, `maxPathsReached`, `expandedStates`, `filters`, and `notice`. Each path includes `rank`, `hops`, ordered `nodes`, original `steps`, `documentedSteps`, and `sourcedSteps`. Every step retains original evidence metadata: `id`, `source`, `target`, `confidence`, `citation`, `url`, `provider`, and `observedAt`.

Inputs are validated: at most five paths, at most 12 hops, at most 50 unique exclusions, and only known entity IDs. Unknown source/target IDs return 404; exclusion of an endpoint or unknown exclusion returns 422. Queries have **no persistence side effects** and never contact external providers.

### Authorization

Both legacy Bearer-token mode and individual-user mode retain their established authentication boundaries. In individual-user mode, an assigned viewer or editor can run **this read-only graph-analysis POST** with a valid CSRF token; an unassigned project is masked as 404. Read-only exceptions are limited to the existing single-path query and the new exploration query. Other project-changing POSTs still require editor permission. Revoking the project grant immediately revokes access to these endpoints.

### Ranking and computational bounds

Atlas uses a deterministic variant of Yen's loopless K-shortest paths algorithm. Paths are ranked by:

1. Fewest traversed entity-to-entity relationships (hops);
2. Fewest steps lacking documented **and source-backed** evidence;
3. Fewest steps lacking any source attribution;
4. Lexicographic entity ID sequence for stable ties.

Parallel graph records on the same directed or exploratory connection are represented by the best permitted evidence record, without inventing additional links; alternate *paths* therefore mean distinct **entity sequences**, not alternate citations for the same sequence.

Search is bounded to 50,000 expanded states per request; reaching the limit returns `truncated=true` and an explicit warning. Previously found paths remain valid, but more or better-ranked paths may exist after a truncated search. `maxPathsReached=true` means the requested cap was filled, **not** a claim that there are no further paths. No query edits or saves project records.

## Compatibility and deployment

- v0.30.7 upgrades application code and frontend only. **No new Alembic migration**; the current migration head remains `0013`.
- The existing `POST /graph-intelligence/path` continues to work for older clients.
- No API keys, AI model configuration, internet services, or new Python dependencies are required.
- Run `python3 make_frontend.py --check`, `python3 -m scripts.authorization_inventory`, `python3 -m pytest -q tests/test_path_exploration.py tests/test_graph_intelligence.py tests/test_user_access.py`, and `python3 tests/browser_graph_intelligence_smoke.py`.
- Before deployment, verify a current backup and use the normal clean Git branch, targeted staging, and GitHub PR checks. Rebuild the `web` container to serve the new frontend and backend; worker and scheduler code is unchanged.

## Limitations

This release does not perform automatic entity resolution, timeline-specific weighting, geospatial routing, statistical confidence calculation, cross-investigation graph traversal, or dynamic graph rewrites. Paths are based entirely on stored relationships and their existing analyst/provider metadata. Source-backed records may still be wrong or outdated. Large or dense graphs may hit the search budget. The canvas highlighting selects path **entities**, not an isolated editable subgraph.
