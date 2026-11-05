# Atlas v0.23.1 — Graph and workspace usability patch

This is a targeted frontend-only maintenance release on top of v0.23.0. It does
not alter the database schema, API endpoints, saved node positions, evidence,
OSINT transforms, or theme.

## Changes

- **Network analysis** is placed above the performance/Focus selection toolbar,
  instead of being covered by it.
- The saved-project picker and database synchronization state occupy distinct
  rows. Longer labels can wrap in the narrow sidebar.
- The **Entity types** heading has a deliberate gap below **All entity types**.
- The zoom floor for mouse wheel, header minus, and canvas minus is lowered to
  `0.003` from `0.25`. **Fit graph** calculates the graph-wide bounding box
  without the previous 25% minimum, so a large imported network can be shown in
  one view. The minimap always continues to depict the entire graph.
- **Clear** now removes the focused primary node as well as multi-selection.
  Clicking empty canvas space or making an empty new selection likewise exits
  the focused network view. **Focus selection** remains checked and ready for
  the next entity; click an entity to focus that one.
- Node hit-testing uses the visible node/label footprint rather than a large
  rectangular area around each node, preventing accidental selection in blank
  areas. Selecting a label remains supported.

## Development verification

```bash
source .venv/bin/activate
python make_frontend.py --check
python -m pytest -q tests
# Optional (requires Playwright + Chromium):
python tests/browser_graph_usability_smoke.py
```

In Atlas: open any project, select a node, enable Focus selection, and click a
blank spot. The full network should return; the focus checkbox stays checked.
Press Clear for the same effect. Try Fit graph and zoom out repeatedly with a
wide imported dataset to view the full spatial extent.

Docker deployment: `docker compose up --build -d`. No migration required.
