# Atlas v0.12 — Blacksite Professional UI

This release is strictly a visual redesign of the v0.11 Operations Console.
It **does not** change API routes, authentication, PostgreSQL schemas, graph
storage, research transforms, or the behavior of Atlas commands.

## Style

- Near-black work surfaces and graphite panels instead of blue-heavy gradients.
- Cyan for focus, selected graph elements, and supported/documented connections.
- Desaturated violet for probable relationships and selected secondary entities.
- Standard gray typography for all ordinary controls and metadata.
- Smaller borders, sharper geometry, quieter panel chrome, and a sparse map grid.
- Contextual glow on the currently selected graph node; minimal ambient bloom elsewhere.

The visual system is authored in `ui/blacksite.css`, loaded last by
`frontend_phase10_blacksite_patch.py`. Node, edge, and graph label drawing
values are adjusted in that same final build step. **Do not edit
`app/static/index.html` directly**: regenerate it from source.

## Build and verify

```bash
python3 make_frontend.py
python3 -m pytest -q tests
# Optional browser test if Playwright + Chromium are installed:
python3 tests/browser_smoke.py
docker compose up --build -d web
```

Hard-refresh your browser after deploying. The header should say v0.12.
No Alembic migrations or environment variable changes are needed.

## Scope and accessibility

- Graph select-area, multi-drag, dock/float/expand console and menu actions
  remain those of v0.11.
- Evidence status remains determined by investigation data rather than
  purely by visual color.
- Focus outlines and reduced-motion preferences remain supported.
- The browser's local UI is styled; no research data is sent to third parties.
