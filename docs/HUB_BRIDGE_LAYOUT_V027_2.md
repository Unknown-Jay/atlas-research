# Atlas v0.27.2 — Hub & Bridge Network Layout

## Purpose

**Hub & bridge network** is a new optional investigation-graph *layout*. It uses the **connections** in the existing graph to place relatively independent, locally connected neighborhoods around hub entities. Intermediate nodes with separate paths toward more than one hub are placed between neighborhoods, including entities with only two relationships. It does **not** cluster by entity type, infer common ownership, assert coordinated action, hide nodes, or merge entities.

Examples: two actors with largely distinct contacts connected through a low-degree intermediary; or multiple central events with overlapping supporting records.

## Using the layout

1. Open a saved investigation and choose **Layout → Hub & bridge network**, or open **Graph → Hub & bridge network**. Confirm the operation.
2. Inspect the placement and relationship evidence. Every node and edge remains in the graph; all original metadata, citation, and confidence values are preserved.
3. To make an otherwise low-degree entity a primary anchor, first **select the entity** in the graph or use `entity focus <id/name>`. Choose **Hub & bridge (selected anchor)** from Layout or Graph, or run `graph layout hubs focus` in the Atlas command center.
4. Use **Graph → Undo** (or `graph undo`) to restore prior node positions. Existing Save/Redo and server revision handling apply.

Command-center shortcut: `graph layout hubs` uses automatically selected hubs. An anchor from a *selected relationship* does not qualify; select a node first.

## Layout model and boundaries

- Treats relationships as an **undirected** graph *for placement only*. Original directed relationships remain unchanged.
- Counts **distinct neighbors**, ignoring parallel edges, self-links, and dangling endpoints for hub identification.
- Scores hub candidates with extra weight for neighbors with one or two relationships. Separates strong hubs with largely independent neighborhoods and gives analysts an explicit focus override.
- Uses nearest-hub shortest-path distances to assign local members. A potential bridge must have **different immediate next steps** toward two hubs; merely sharing a distant component is insufficient.
- Positions hubs and their satellites apart, inserts bridge nodes between their hubs, and applies the existing label-spacing collision pass. Disconnected components are packed in bounded rows.
- Deterministic for an unchanged graph and focus setting; does not request network access or use AI or entity categories. Limits layouts to 1,500 nodes, matching the existing smart-layout guard.

These are **structural heuristics**, not formal social-community detection, true betweenness-centrality ranking, or proof of real-world affiliation. Layout geometry and physical coordinates are unrelated; Spacetime Map remains unchanged. Dense networks can still contain crossing lines, and rare complex topologies may require manual edits after layout.

## Integration and tests

Files changed: maintained `frontend/src/atlas.js`, synchronized `ui/smart_layout.js`, generated `app/static/index.html`, `app/version.py`, README, this guide, and algorithm tests. No backend API changes, database migrations, dependencies, or new services.

From the repository root after applying the Git patch:

```bash
python3 make_frontend.py --check
node --check frontend/src/atlas.js
python3 -m pytest -q tests/test_smart_layout.py tests/test_hub_bridge_layout.py
python3 -m pytest -q tests
# Optional Chromium/Playwright smoke test:
python3 tests/browser_hub_bridge_smoke.py
# Use your normal local Docker environment (do not delete volumes):
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Open local Atlas, test both new layout modes, inspect a relationship that crosses hub neighborhoods, save/reload, and test Undo/Redo. Only commit and push after your actual Docker/browser checks pass. Do not run `docker compose down -v`.
