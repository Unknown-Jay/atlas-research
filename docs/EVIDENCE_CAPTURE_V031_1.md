# Atlas Research v0.31.1 — Evidence Capture & Source Preservation

## Scope and limitations

This is an **analyst-supplied, upload-only evidence vault**. Atlas does not visit, crawl, scrape, fetch, archive or screenshot any external URL. Analysts paste captured UTF-8 page content or import text/HTML/PNG/JPEG files they have lawfully collected. The source URL is metadata only. Original bytes remain in PostgreSQL and are not executed or displayed as HTML on Atlas's origin. Downloaded content must be treated as untrusted.

Atlas records the server's receipt time in UTC, the analyst's submitted publication/reference URL, optional original filename, linked registered-source ID, and frozen entity ID/type/label references. `observedAt` from a case source is distinct from the server receipt time. A saved record cannot be edited or deleted through the Evidence Vault API (deleting an entire investigation still deletes its archived data). Entity merges do not rewrite historical capture associations; frozen entity references describe the original reviewed context. A separate retention-policy feature is planned.

**Integrity is not authenticity.** SHA-256 detects differences from the values saved in Atlas. The digest and content are held in the same local database, so a sufficiently privileged database attacker can change both. Receipt time is the Atlas server clock, not trusted timestamping. A screenshot or HTML supplied by an analyst does not prove that the source webpage actually displayed it. Preserve a separate trusted copy for legal or forensic use when appropriate.

## Safety limits

| Item | Policy |
|---|---|
| Text/plain or text/html | Strict UTF-8, 1–524,288 bytes |
| Screenshot | PNG or JPEG, 1–2,097,152 bytes; simple file-header signature checked |
| Total records | 50 per investigation |
| Allowed source URL | HTTP(S) without embedded credentials; no outbound fetch |
| No support | SVG, PDFs, scripts, executable plugins, remote scraping, active HTML previews |
| Download | Authenticated project read, `application/octet-stream`, attachment disposition, `nosniff`, sandbox CSP |
| New write | Project editor grant in individual-user mode, CSRF/session checks, current graph version |
| Legacy mode | Existing Atlas shared bearer-token behavior remains unchanged |

Uploads are processed through the existing bounded API-body middleware (16 MiB by default); the stricter evidence limits apply after base64 decoding. The vault consumes PostgreSQL storage and is included in custom-format database backups.

## User instructions

1. Open a saved investigation; choose **Cases → Evidence Vault · preserved sources**.
2. Enter a descriptive title, reference URL, optional registered-source record, linked saved entity and citation.
3. For page text or HTML, select text/HTML and paste the content. For screenshots or saved text/HTML files, select the matching type and **Uploaded original file**.
4. Click **Preserve evidence**. Atlas returns a SHA-256 digest and server receipt time. No graph edge is created.
5. Use **Verify SHA-256** to recompute checksums from current database bytes and frozen metadata.
6. Use **Download original** to export exactly the captured bytes, or **Export SHA-256 manifest** for a canonical metadata digest list. Original HTML is downloaded, never rendered inline.
7. The standard case report lists preserved records and stored hashes. **Cases → Evidence provenance** includes capture rows in new checkpoints. Existing checkpoints retain their original canonical hash until a new capture is added.

## Endpoints (all project-scoped)

- `GET /api/projects/{id}/evidence-captures` — metadata listing (no file bytes)
- `POST /api/projects/{id}/evidence-captures` — append a reviewed original with `projectVersion`, title, `mediaType`, `collectionMethod`, base64 content, optional `sourceId`, `entityIds`, citation, URL and notes
- `GET /api/projects/{id}/evidence-captures/manifest` — canonical metadata digest list
- `GET /api/projects/{id}/evidence-captures/{capture_id}/verify` — rehash stored bytes and metadata
- `GET /api/projects/{id}/evidence-captures/{capture_id}/content` — authenticated original-byte attachment, fails closed on a hash mismatch

In individual-user mode, a viewer with an explicit project grant can list, verify and download the case's captures. Only editors can submit new captures. Revoking an investigation grant removes all these privileges. There is no cross-investigation evidence lookup or bulk download bypass.

## Upgrade / rollback

Upgrade from v0.31.0 (including its Visual Workflow browser-validation hotfix). **Migration `0016`** creates `evidence_captures`. It does not rewrite existing graph, source, or checkpoint rows.

From repository root, on your v0.31.1 branch:

```bash
# FIRST: create, verify, and restore-drill a private backup.
BACKUP_NAME="atlas_before_v0311_$(date +%Y%m%d_%H%M%S)"
python3 -m scripts.backup_restore backup --name "$BACKUP_NAME"
ARCHIVE="$HOME/Atlas_Backups/$BACKUP_NAME.dump"
python3 -m scripts.backup_restore verify --archive "$ARCHIVE"
python3 -m scripts.backup_restore drill --archive "$ARCHIVE"

python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests/test_evidence_capture.py
python3 tests/browser_evidence_capture_smoke.py
python3 -m scripts.local_preflight --env-file .env
docker compose config --quiet
docker compose up --build -d --force-recreate web worker scheduler
docker compose exec -T web python -m alembic current   # should report 0016
curl -fsS http://127.0.0.1:8000/api/ready
```

Do not manually downgrade a live database after capturing records: Alembic's downgrade of `0016` drops the vault table **and stored bytes**. Roll back by restoring the previously verified backup and the matching source code, following the recovery runbook. Keep `.env` and PostgreSQL archives out of GitHub. This feature changes no worker or scheduler behavior.

## Security / test coverage

Tests verify exact byte retention, UTF-8 and image-header checks, size ceilings, invalid paths and URL schemes, source/entity reference isolation, read-only viewer and revoked case grants, CSRF enforcement, hash tampering, attachment-only downloads, case report and provenance integration, and historical manifest compatibility. A Chromium smoke test operates on a disposable migrated SQLite database, exercises the actual UI and checks an exact-byte browser download. PostgreSQL integration, Docker and backup drill remain deployment/CI checks.

## Planned additions

Automatic webpage capture must first implement network egress isolation, DNS rebinding and SSRF protection, safe redirect handling, bounded browser rendering, and an explicit collection policy. Trusted timestamping, externally signed manifests, PDF snapshot support and retention controls are also deferred.
