# Atlas v0.17 — Evidence & Case Management

This release builds on v0.16 and adds case organization plus two confirmed deletion operations. **The existing Blacksite UI, OSINT transforms, graph editing, workflow engine and API-token protection are retained.**

## User workflows

**Open:** `Cases → Manage case` (or `Investigation → Manage case`). The docked Operations Console also supports `case open`, `case snapshots`, `case collections`, `case sources`, `case report`, and `case delete`. These open the same interface and do **not** execute arbitrary OS shell commands.

**Delete an investigation:** Export JSON and/or back up PostgreSQL first. Open `Investigation → Delete investigation…` or `Cases → Manage case → Investigation → Delete investigation…`. Type the *exact* project name and confirm again. Atlas checks the current project revision and refuses to delete a project with an active workflow. Deletion removes project-specific graph data, snapshots, collections, case source records and workflow-run history. A minimal deletion audit event is retained. **Permanent project deletion cannot be undone inside Atlas.**

**Bulk-delete selected nodes:** Shift-click nodes, use Select area, or Select all. Click **Delete selected**, choose `Edit → Delete selected entities…`, or type `graph delete selected` in the command center. Atlas displays the number of affected entities and links, requires confirmation, creates a recovery snapshot, then atomically removes the nodes and all incident links. Existing collections and source-register link IDs are pruned. The API uses optimistic project version checks.

**Snapshots:** Open `Cases → Snapshots` to create a named point-in-time copy of the graph, including evidence and transform history. Restore requires confirmation and creates a second snapshot of the current graph before overwriting it. Note that snapshots cover the **graph**, not external systems, detached attachments, case-source-register records, or provider API responses outside the graph.

**Collections:** Select nodes on the graph, then open `Cases → Collections` and save as a named collection. Selecting an existing collection highlights its still-existing nodes; deleting the collection leaves the underlying nodes untouched. Collections store entity IDs, not duplicate copies of entities.

**Source register:** `Cases → Sources` lets analysts record bibliographic citations, HTTP(S) source URLs, context notes and links to selected entities. These records appear in reports. Existing graph-edge citations continue to be handled independently; source records do not automatically validate graph claims.

**Professional reports:** `Cases → Report` produces an exportable, printable HTML report of saved entity and relationship records, citations, confidence labels, observed timestamps and case source records. Use the browser's Print / Save as PDF to produce a PDF. The report is deterministic and contains no AI-generated conclusions. It explicitly warns that source coverage does not equal truth.

## API

All `/api/projects/**` endpoints use the existing authentication boundary and same-origin write protection.

| Method | Route | Notes |
|---|---|---|
| `DELETE` | `/api/projects/{id}` | Requires `{ "title": "exact name", "projectVersion": n }`; refuses active workflows |
| `POST` | `/api/projects/{id}/nodes/bulk-delete` | Requires `{ "ids": ["..."], "projectVersion": n }`; recovery snapshot; removes incident edges |
| `GET/POST` | `/api/projects/{id}/snapshots` | List or create named graph snapshot |
| `POST` | `/api/projects/{id}/snapshots/{sid}/restore` | Requires `projectVersion`; backs up current state first |
| `GET/POST` | `/api/projects/{id}/collections` | List or create named entity-ID collections |
| `DELETE` | `/api/projects/{id}/collections/{cid}` | Deletes only the collection |
| `GET/POST` | `/api/projects/{id}/sources` | Source register |
| `GET` | `/api/projects/{id}/report` | Returns report metadata and escaped printable HTML |

Response codes: `401` for missing configured token, `404` for missing project/collection/snapshot, `409` for stale revisions or live workflows, `422` for bad input or incorrect confirmation.

## Database migration and backups

**Migration:** `0004_case_management` adds three tables: `case_snapshots`, `case_collections`, and `case_sources`. No existing tables or project graph records are dropped.

Back up before deploying the migration:

```bash
bash scripts/backup_postgres.sh
python3 -m pytest -q tests
python3 make_frontend.py
docker compose up --build -d web
docker compose logs --tail=50 web
```

The project's Docker startup invokes Alembic migrations. Validate the backup restore process separately before trusting it as disaster recovery. **Never run `docker compose down -v` unless intentionally deleting database volumes.**

## Security and limitations

- Intended for the local single-operator deployment. This is not role-based access control; any authenticated operator can permanently delete a project.
- The snapshot restore action replaces the graph. Source register and collections persist, but restored graph entities may not have the same membership as when those records were created.
- HTML report values are escaped and hyperlinks are limited to HTTP(S); reports can still contain personal data and should be handled confidentially.
- Project deletions are not recoverable through snapshots after the project has been deleted. Export JSON and retain a database backup before confirming.
- Live PostgreSQL/Docker deployment still requires verification on the user's installation. Local tests use SQLite and mocked transport for browser integration.
