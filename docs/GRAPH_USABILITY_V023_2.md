# Atlas v0.23.2 — Focus & Sidebar Corrections

Maintenance-only patch from v0.23.1. No API, database, or Docker services change.

## Focus interaction

- Activate **Focus selection** while a node is selected; that node and its directly connected neighbors are emphasized.
- Clicking empty canvas, dragging to pan, using the scroll wheel, or drawing an empty selection rectangle **does not dismiss the focus**.
- Inspecting a relationship can change inspector selection without releasing the pinned focused node.
- Choosing another node changes the focused node.
- **Clear** explicitly clears the pinned node while leaving Focus selection checked for the next selection.
- Unchecking **Focus selection** returns the full network view.
- Switching projects releases the previous project's pinned focus.

## Project picker and sidebar

- The selected project's complete title now wraps visibly while a keyboard-accessible native `<select>` remains the underlying control.
- Status and help text wrap within the left rail, avoiding horizontal scroll and clipped letters.
- The existing graph toolbar positions and expanded zoom range are unchanged.

## Verification

Run `python make_frontend.py --check`, `python -m pytest -q tests`, and (when available) `python tests/browser_graph_usability_smoke.py`. The browser test uses a disposable isolated database and checks focus, zoom, layout containment, and long project names at three viewport sizes.
