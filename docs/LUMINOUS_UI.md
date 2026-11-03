# Atlas v0.10 — Luminous Intelligence UI

This release implements the refined cyan/violet intelligence-workstation design in **the real Atlas frontend**. It is a UI-only change built on v0.9; no database migration or external UI dependencies are required.

## Improvements

- **Luminous graph engine:** canvas-rendered Person, Organization, Domain, Website, IP Address, Document, Email and Place symbols, with brighter selection halos, consistent label plates, and readable confidence-colored links. Existing pan, drag, zoom, layout, select, and persistence continue to work.
- **Graph context:** a subtle dotted map backdrop is purely decorative and makes **no claims about geographical locations** of entities.
- **Workspace navigation:** responsive investigation navigation and a persistent minimap in the desktop sidebar, while source and entity controls remain scrollable.
- **Inspector:** details, evidence, and connections tabs; sourced-relationship coverage; working actions for evidence review, AI analysis, editing and transforms. Advanced tools stay accessible in an expandable section rather than dominating the screen.
- **Real analytics:** entity breakdown, source coverage, analyst-assigned relationship confidence, and recorded transform history use the active project's stored data. Missing history is labeled as such.
- **Accessible behaviors:** keyboard command palette, source links with safe new-tab attributes, visible focus states, and reduced-motion support.

**Interpretation:** Documented / Probable / Unverified are analyst-assigned labels; they are not independent truth verification. Source coverage measures whether a citation or URL is recorded, not source reliability. The `Operation Nightfall` preview is an explicitly fictional design-test project and is **not automatically imported** into user databases.

## Update existing Git checkout

Make sure **v0.9 has been merged to `main`** and working directory is clean. The patch applies to the v0.9 source from our previous release:

```bash
cd ~/Archive/Atlas_Research/atlas-research-phase4
git status --short
git switch main
git pull --ff-only
git switch -c feature/luminous-intelligence-ui

git apply --check ../patches/atlas_research_v0_10_luminous_git.patch
git apply ../patches/atlas_research_v0_10_luminous_git.patch
python3 make_frontend.py
python3 -m pytest -q tests

docker compose up --build -d web
```

If `git apply --check` fails, stop and check the branch; don't force-apply. The patch contains **source files**, not a ZIP to commit.

Open `http://127.0.0.1:8000` and hard-refresh (`Cmd+Shift+R`). The header should say **v0.10**. You can then review the source diff, commit the changed source files, push, and open a pull request.

```bash
git status --short
git diff --stat
git add app/static/index.html frontend_phase8_luminous_patch.py make_frontend.py \
  tests/test_api.py tests/browser_smoke.py README.md docs/LUMINOUS_UI.md
git diff --cached --stat
git commit -m "Build luminous intelligence UI"
git push -u origin feature/luminous-intelligence-ui
```

The `.env` file, API tokens, database credentials, and PostgreSQL volume are neither modified nor required in the patch. Only rebuild the web container. Do **not** run `docker compose down -v`.

## Validation checklist

- Open an existing investigation; ensure it still loads and autosaves.
- Select a node; check icon highlighting, inspector evidence coverage, and matching related connections.
- Click a relationship; confirm its evidence remains available.
- Pan, zoom, drag nodes, fit graph and select a layout; verify the graph persists after page reload.
- Check the minimap in the sidebar; on mobile the minimap is hidden to conserve space.
- Open Evidence review and AI Assistant (if a provider is configured). Their existing backend workflows have not been changed.
- Expand **Research transforms & advanced actions** on a selected domain and run a supported passive transform.
- Export JSON for a portable project backup.

## Technical design

The frontend is still generated from the retained original HTML and successive patches. `make_frontend.py` now applies `frontend_phase8_luminous_patch.py` *after* `frontend_phase7_premium_patch.py`, preventing subsequent rebuilds from overwriting the UI work. `app/static/index.html` is committed to serve from Docker without running generation at container startup.

The graphic icons and dotted world-map background are generated locally with Canvas 2D / inline SVG, without downloading images, fonts, map tiles, or third-party JavaScript. External OSINT lookups remain explicit user actions, controlled by the existing backend.

## Limitations

- Layout algorithms remain the v0.9 radial/grid/hierarchy arrangements; graph clustering and high-performance WebGL for very large investigations are future work.
- The interface is designed primarily for desktop investigation; small-screen presentation is responsive but not a separate native app.
- Automated tests and Chromium smoke tests use local/simulated data. This release hasn't been deployed to your Docker installation or verified against your real research projects yet.
- Atlas remains a local, single-operator system; don't expose its HTTP port directly on the public internet.
