# Atlas v0.23 — Large-Graph Performance

## Scope

A **frontend-only** rendering release built on v0.22's worker/scheduler platform. No database migration, API-schema change, graph-format change, or background-job behavior change is introduced. The v0.22 Blacksite visual styling and graph tools (selection, group move, Undo, layouts, minimap, Case Management) remain supported.

## What changed

- Replaced the historical nested edge→node linear scans in the active graph renderer with per-frame `Map` indexes (O(nodes + edges) to build). The minimap uses the same principle.
- Coalesces rapid pan, scroll and drag redraws using `requestAnimationFrame` (at most one scheduled paint per animation frame).
- Culls node and link drawings outside the current canvas view, including long line-segment crossings.
- Uses three visual levels of detail: **Auto** (selected by default), **Detailed**, and **Overview (fast)**. Distant zooms use small circles and suppress most labels and badges. Detailed shows all connections within the viewport; label collisions are still suppressed for readability.
- At distant zooms, large visible link sets are deterministically **sampled in the display only**. The interface shows displayed vs. eligible link counts and provides a tooltip explaining this; no graph records are deleted or modified. Zoom in or select Detailed to render all viewable links.
- **Focus selection** shows one-hop links of the currently selected entity and dims unrelated nodes. This is a visual filter; no data is edited.
- Distinguishes parallel relationships with gently curved Bézier lines. Edge selection follows the curve rather than the old straight-line hit test.
- Improves node hit testing with spatial grid buckets and throttles minimap redraws during continuous movement.
- Exposes read-only local diagnostics at `window.atlasGraphPerformance.stats()` (total and rendered nodes/edges, detail mode, render frame count and frame durations).

## Performance controls

In the graph canvas, choose **Adaptive detail**, **Detailed**, or **Overview (fast)**. The focus checkbox appears alongside them. Select an entity in the graph or sidebar, then turn on **Focus selection** to isolate its direct neighborhood. The old radial, grid, hierarchy, mind map, web and connected-islands layouts remain unchanged.

The visible/available link count can be lower than the number of edges stored because off-screen links are culled and distant-view links are sampled. Selected links and their recorded citations remain in the source graph. Review evidence in the inspector rather than inferring from line visibility.

## Automated and browser tests

Run the maintained frontend builder and full unit suite:

```bash
source .venv/bin/activate
python make_frontend.py --check
python -m pytest -q tests
```

Optional browser integration and large synthetic dataset regression (requires Chromium and `playwright` installed separately):

```bash
python tests/browser_large_graph_smoke.py
# For a near-maximum dataset:
ATLAS_V023_NODES=1900 ATLAS_V023_EDGES=7600 python tests/browser_large_graph_smoke.py
```

The browser test creates a disposable SQLite database and uses fictional nodes/edges. It does **not** connect to any public OSINT provider and does not touch the user's real Atlas database. Numbers printed by the test are local sample measurements, not guaranteed FPS or a cross-device benchmark.

## Known limits / next performance milestone

- Atlas still loads a project graph as one JSON document, limited by the existing backend to **2,000 nodes / 8,000 relationships**. This release does not implement server-side pagination or progressive data transfer.
- The existing Web layout calculation is still synchronous and supports at most 1,500 nodes; very large layout changes can briefly block the UI. Worker-based layout computation is a future improvement.
- The entity list and statistics panels still render all project entries at once. Virtualized lists and incremental project mutation APIs are appropriate follow-on work.
- Frame time depends on density, display resolution, GPU/CPU, browser and zoom. This release improves the complexity of common paint operations but does not promise a fixed frame rate.

## Installation

Use the `atlas_v0_22_to_v0_23_large_graph_performance.patch` file **only on a clean v0.22 source tree**. Run `git apply --check` before `git apply`. Rebuild the web service with Docker Compose while preserving the existing PostgreSQL volume. No Alembic migration is required. See the installation guide included with the ZIP.
