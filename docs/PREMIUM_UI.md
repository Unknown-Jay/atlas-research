# Atlas Research v0.9 — Refined Intelligence UI

This release translates the approved professional cyan/violet OSINT concept into the **actual Atlas frontend**. It adds no external UI dependencies, database tables, external requests, or AI calls.

## Visual principles

- Dark navy and charcoal panels with restrained cyan (`#52d8e5`) and violet (`#bc8be6`) highlights.
- Graph-centered layout with fixed investigation navigation, a functional inspector, and a compact analytical dashboard.
- Source strength remains explicit: **Documented**, **Probable**, and **Unverified** refer to the analyst's chosen confidence category, not independent verification.
- No fabricated research metrics: all charts reflect the **current saved investigation**; activity uses actual imported transform history, otherwise says none is recorded.
- Reduced ornamentation: subtle borders, simpler nodes and buttons, minimal glow, and standard fonts. No remote font downloads.

## New interactions

- Top navigation opens the existing graph, Evidence review, AI assistant and command palette.
- Graph layouts: **Radial**, **Grid**, **Hierarchy**. These require confirmation and save new node positions to the active project. **Manual** preserves your arrangement.
- Inspector tabs: **Details**, **Evidence**, and **Connections**; the latter two are filtered to the selected entity or relationship.
- The four live dashboard cards report counts, entity-type distribution, analyst-assigned confidence and actual transform-import history.
- The interactive minimap moves into the investigation sidebar.
- Existing query transforms, evidence review, JSON/CSV, AI and token authentication are preserved.

## Install by Git patch

1. Start with the fully merged Atlas **v0.8** code on the `main` branch and a clean working tree.
2. Create `feature/refined-intelligence-ui`.
3. Put `atlas_research_ui_v0_9_git.patch` at `~/Archive/Atlas_Research/patches/` **outside** your Git repo.
4. From `~/Archive/Atlas_Research/atlas-research-phase4`, run:

   ```bash
   git apply --check ../patches/atlas_research_ui_v0_9_git.patch
   git apply ../patches/atlas_research_ui_v0_9_git.patch
   python3 make_frontend.py
   python3 -m pytest -q tests
   docker compose up --build -d web
   ```

5. Verify the version reads **v0.9**, test a saved investigation, use the layout selector, select a node and inspect its Evidence and Connections tabs.
6. Inspect `git diff`, stage the actual source files (not a ZIP), commit, push and open a pull request.

**Your PostgreSQL volume and `.env` stay unchanged.** A Docker rebuild of the `web` service is sufficient, and there is no database migration.

## Scope and limitations

- The hierarchy algorithm is a simple breadth-first arrangement, not a full professional graph layout solver.
- Responsive screens move the analytics cards below the workspace; this is not a complete native-mobile redesign.
- Larger networks may need WebGL, virtualized labels, and community detection in a future release.
- Browser smoke testing uses a local server, simulated provider results and a fictional graph. It does **not** prove live OpenAI, RDAP or Wikidata availability.
- Local single-operator security model remains unchanged; don't deploy this directly to the public internet.
