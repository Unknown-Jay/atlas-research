# Atlas v0.8 · Neon Operations UI

This is a **frontend-only** release built on v0.7's AI/evidence APIs. It keeps the existing FastAPI endpoints, PostgreSQL schema, authentication, and source provenance unchanged.

## What's new

- **Neon Operations visual system**: charcoal/navy panels, restrained cyan highlights, amber warnings, legible system UI text and monospaced technical labels. Colors, typography, and contrast prioritize readable investigations over decorative effects.
- **Minimap**: miniature overview of the graph. Click a location to pan the main canvas. Hidden in narrow/mobile layout to leave room for the graph.
- **Entity-type filter**: filter the left-hand navigation list by Domain, IP Address, Organization, etc. It does *not* delete or hide entities in the saved graph. Search works together with the filter.
- **Evidence confidence legend**: documented, probable, and unverified relationships get distinct line treatments. Unverified links are dashed; selected links are emphasized.
- **Evidence coverage widget**: shows the percentage of relationships containing at least one citation or source URL. This is a documentation-completeness indicator, **not** an assertion that a relationship is correct.
- **Command palette**: quick access to navigation, graph editing, evidence review, AI assistant, backup export, and import.
- **Sidebar-to-graph navigation**: selecting an entity in the list pans the graph to that node.
- **Responsive layout**: graph-first view on narrow screens. For larger investigations, the desktop viewport remains the recommended workspace.

## Keyboard shortcuts

| Keys | Action |
| --- | --- |
| `⌘ K` (Mac) / `Ctrl K` | Open or close command palette |
| `/` | Focus entity search, unless already typing in a field |
| `F` | Fit graph, unless already typing in a field |
| `Esc` | Close command palette / dialogs |
| `⌘ S` / `Ctrl S` | Existing JSON export shortcut |

## Developer notes

`make_frontend.py` rebuilds `app/static/index.html` from legacy sources and patches. **Never modify only the generated HTML**, because the next build will overwrite it. Source for this release lives in `frontend_phase6_ui_patch.py`, executed after the v0.7 AI patch.

The UI uses no external fonts, JS frameworks, or CSS CDNs. No new API secrets or database migrations are required.

The interactive canvas is not fully keyboard-operable: use the accessible entity list and inspector for keyboard-driven entity navigation. Future enhancements could introduce graph virtualization, density controls, and explicit entity-clustering tools.

## Local verification

```bash
python3 make_frontend.py
python3 -m pytest -q tests
python3 tests/browser_smoke.py  # requires Playwright + Chromium, optional

docker compose up --build -d web
```

Use a clean branch created from the merged v0.7 version before applying this upgrade. Save the Git patch **outside the repository** to avoid accidentally committing it.
