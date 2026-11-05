# Atlas Research v0.27.1 — Offline map navigation

The **Spacetime → Map** workbench now supports interactive zoom and panning of the bundled offline SVG map. This is a frontend-only maintenance update based on v0.27; it does **not** modify the observation API, project graph, database schema, integrations, or imported records.

## Use the controls

1. Open the investigation containing your imported observation records.
2. Select **Spacetime → Geospatial map** from the menu, or run `geo map` in Operations.
3. Click **+** or **−** to zoom in or out (1× through 16×); use **Reset** to return to the full world map.
4. Scroll a mouse wheel or trackpad over the map to zoom around that position; double-click to zoom in at a location.
5. Drag the map to pan once zoomed in. On touch devices, one-finger drag pans and two-finger pinch changes zoom.
6. Click **Fit points** to center and zoom the viewport to the currently filtered geolocated observations.
7. For keyboard access, focus the map and press `+` / `-` to zoom, `0` to reset, and arrow keys to pan. Individual pins are reachable with Tab and can be inspected with Enter or Space.

The current map view survives switching Spacetime tabs and changing observation filters **within the same active investigation**; Reset restores the full world extent. Opening a different investigation starts with the global view. The view is browser/session state only and is not saved to the database.

**The basemap remains a simplified offline world outline.** Zooming does not download street maps, aerial imagery, satellite tiles or more detailed geography, and it never makes city-center or country-centroid coordinates more precise. Several observations may occupy exactly the same point. A pin's details now include the original observation `notes`, so mapping caveats stay visible during inspection. No third-party map requests are made.

## Upgrade an existing Atlas v0.27 installation

**Back up your project database and configuration first.** Do not replace your existing `.env`, database files or Docker volumes with a new installation. If using the patch ZIP, extract its **relative paths into the existing Atlas project root**, replacing only the listed source/build files:

```bash
# From the directory containing your existing app/, frontend/, and make_frontend.py:
unzip -o /path/to/Atlas_v0271_Map_Zoom_Patch.zip -d .
python3 make_frontend.py --check

# For installations running through local Docker Compose:
docker compose up --build -d
```

For development installations started directly with `./start.sh`, restart the server after applying the patch. For private staging, rebuild/redeploy with your existing staging compose/deployment workflow and keep its credentials, mounts, and database intact. Do not use `docker compose down -v`, which deletes named data volumes.

A complete v0.27.1 source archive is also provided for clean checkouts. It uses the same existing database migrations; running the usual startup migration procedure remains safe with a verified backup. The update does not create or import observations: existing Spacetime data will appear under the same project after upgrade.

## Validation

- `python3 make_frontend.py --check` confirms the generated `app/static/index.html` matches maintained `frontend/src` sources.
- `python3 -m pytest -q` tests backend API, data integrity, UI source contracts and staging checks.
- `python3 tests/browser_spacetime_smoke.py` exercises authenticated project creation, observations, map zoom in/out, fitting, dragging, wheel zoom, keyboard panning, reset, filter persistence, marker selection, and case comparison. Browser smoke requires Playwright and Chromium.

As with v0.27, live Docker startup and staging deploy must be verified on your own host. This patch does not add external map services or API credentials.
