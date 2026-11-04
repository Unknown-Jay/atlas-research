# Atlas Research v0.19 — Temporal & Geospatial Intelligence

A local-first, evidence-linked chronology and coordinate-based case map. Designed for a single operator using the existing Atlas FastAPI and PostgreSQL stack.

## What is included

- **Timeline:** Combines the dates already present in graph relationships (`observedAt`), recorded transform history, registered case sources and analyst-created dated observations. Date-only values are treated as UTC calendar dates; timestamps must carry explicit offsets.
- **Offline map:** Equirectangular world view using bundled, simplified Natural Earth geographical outlines. Only manual observation records with explicit latitude and longitude are mapped. No geocoding, external map tiles, IP geolocation, phone-number location guesses, or other outbound calls are made by the map.
- **Observation register:** Create, list and delete source-linked event/observation/publication/infrastructure-change/hypothesis records. Optional time intervals, location labels, geo coordinates, confidence, notes, case-linked entity IDs and source URLs. Existing graph `x/y` coordinates are *not* latitude/longitude.
- **Historical comparison:** Compare any saved case graph snapshot with the currently saved graph; report added, removed and semantically modified entity and relationship IDs. Changes to node screen positions are excluded. This compares **saved graph states**, not the underlying truth of events or manual observation records.
- **Console/menu:** **Spacetime → Timeline / Geospatial map / Record observation / Historical comparison**. In Operations Console: `time timeline`, `time compare`, `time add`, `geo map`, `geo add`.

## Storage and migrations

New `temporal_observations` table via Alembic revision `0005`. Existing graph and case data are preserved. Delete investigation cascades to its observations. Add/delete operations require the latest project version, reject unknown linked entity IDs, and are audited.

Observation record includes: `title`, `kind`, `startAt`, optional `endAt`, optional `latitude` and `longitude`, `locationLabel`, `entityIds`, `confidence`, `citation`, `sourceUrl`, `notes`, and a server-side `recordedAt` timestamp. `recordedAt` means **when Atlas stored the record**, not when the investigated event occurred.

The API's timeline response includes the **latest 500** parseable dated entries, plus all manual observations (up to 2,000). The map plots all explicitly geolocated manual observations subject to UI date/text filters. If the timeline is truncated it displays a notice. Dates without an unambiguous ISO format are omitted from the generated timeline, but remain in the original graph/source record.

## API endpoints

All endpoints inherit the same Atlas API-token protection as project operations:

- `GET /api/projects/{project_id}/spacetime` — timeline, summary, and recorded observations.
- `POST /api/projects/{project_id}/spacetime/observations` — create a record; include current `projectVersion`.
- `POST /api/projects/{project_id}/spacetime/observations/{observation_id}/delete` — explicit, version-checked delete.
- `GET /api/projects/{project_id}/spacetime/compare/{snapshot_id}` — read-only case snapshot comparison.

Input dates: `YYYY-MM-DD` or ISO-8601 clock times with an offset, e.g. `2026-11-05T15:00:00+02:00`. Do not present a timestamp without a time zone; conversion uses UTC internally. Latitude in `[-90,90]`, longitude in `[-180,180]`, both required for a map point. `Documented` manual observations require a citation or source URL; source URLs must be HTTP(S) without embedded credentials.

### Example API input

```json
{
  "title": "Publication of a public meeting schedule",
  "kind": "Publication",
  "startAt": "2026-11-05",
  "latitude": 60.17,
  "longitude": 24.94,
  "locationLabel": "Helsinki",
  "entityIds": ["EXISTING_NODE_ID"],
  "confidence": "Documented",
  "citation": "Public schedule, page 3",
  "sourceUrl": "https://example.org/meeting",
  "notes": "Location explicitly printed in source",
  "projectVersion": 7
}
```

## Running and testing

From the Atlas project root after your `git apply`:

```bash
source .venv/bin/activate
python make_frontend.py
python -m pytest -q tests
bash scripts/backup_postgres.sh
# The next command builds the new image and applies Alembic 0005
# automatically on container startup.
docker compose up --build -d web
docker compose ps
curl -fsS http://127.0.0.1:8000/api/health
```

Open `http://127.0.0.1:8000`, hard-refresh, and use **Spacetime → Timeline**. Use a disposable project when trying new records.

Optional browser smoke test: `python tests/browser_spacetime_smoke.py` requires Playwright and Chromium on the test machine. It uses simulated local data and a temporary SQLite test database. Real PostgreSQL migration and Docker startup must still be verified in the operator's environment.

## Limitations, provenance and privacy

- Dates, locations and relationship confidence are analyst/provider observations, not automatic verification. Never interpret a phone numbering region or infrastructure address as a person's physical location.
- No IP-to-location inference, geocoding, live location, account enumeration or real-time tracking.
- The bundled basemap is for approximate geographic reference, not cadastral or navigational accuracy. The simplified outline data originates from Natural Earth, public-domain low-resolution country geometries. The geographical map is offline.
- Snapshots v0.17 are graph-only, not backups of the new manual observation table. Use a PostgreSQL backup for full disaster recovery.
- The new observation register does **not** implement geospatial spatial indexing, temporal reasoning beyond ordering, or automatic historical source retrieval.
- Event timestamps/geo coordinates may be personal data when linked to people; use an appropriate legal basis, access controls and retention rules.
