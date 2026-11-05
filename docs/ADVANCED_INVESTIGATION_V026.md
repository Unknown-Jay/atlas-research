# Atlas Research v0.26 — Advanced Investigation

This release extends v0.25 without changing its PostgreSQL schema, Docker service definitions, or existing provider credentials. The Blacksite UI retains the same style.

## Four workbench views

* **Cross-source search** searches *saved investigation records*: node labels/descriptions/external IDs/citations, edge labels/providers/citations/notes, and saved case source references. It is **not** an internet-wide search; the term cross-source means graph and case-source records within a project. Results are capped at 35 per category.
* **Entity candidates** suggests duplicates using exact type-qualified external IDs, conservative typed values and candidate name matches. Organization fuzzy matching is intentionally strict; identical personal names or usernames are not proof of one human identity. There is **no automatic merge** (40-result cap).
* **Evidence audit** shows missing relationship source references, missing observation timestamps, missing provider metadata, and invalid `Documented` claims lacking citations. The audit checks record completeness, **not** veracity or source reliability (100-flag display cap).
* **Bulk enrichment** executes no more than four explicitly selected, saved input entities per request using existing *public* RIPEstat, GLEIF, Bluesky, or supported Mastodon APIs. Paid providers are excluded. Each source result is staged separately in Atlas's pre-existing review panel. The analyst must approve imports. No scheduled or automatic lookups are added.

## Open the workbench

Research → **Advanced Investigation** or the Atlas Operations Console:

```
investigate search
investigate resolve
investigate evidence
investigate bulk
```

For bulk enrichment, select one to four compatible graph entities first. `Organization` → GLEIF, `IP Address` / `Dataset` containing an `AS...` number → RIPEstat, `Username` → Bluesky or Mastodon. Public API constraints still apply: the username must be compatible with the provider's exact lookup format.

All findings retain provider source metadata and enter the graph only if selected in **Review these findings → Import selected findings**. The existing graph changes are then persisted through Atlas's version-checked project API. Failed lookups return a separate error record and leave existing findings untouched.

## API endpoints

Every endpoint is project-scoped and inherits the same token protection as all other Atlas APIs:

| Method | Endpoint | Effect |
|---|---|---|
| POST | `/api/projects/{projectId}/investigation/search` | Read-only search |
| GET | `/api/projects/{projectId}/investigation/resolve` | Read-only candidate suggestions |
| GET | `/api/projects/{projectId}/investigation/evidence-audit` | Read-only metadata audit |
| POST | `/api/projects/{projectId}/investigation/bulk-preview` | Up to four bounded public API queries, read-only |

Example bulk-preview request:

```json
{
  "projectVersion": 4,
  "requests": [{"entityId": "n1", "provider": "ripestat"}]
}
```

Input node IDs must already belong to this saved investigation. The current project version is required to avoid accidental lookups against a stale editing session. The full request is validated **before any outbound lookup**. No arbitrary third-party URL is accepted; provider modules use their existing allowlisted HTTPS endpoints and configured rate limits. Request errors are sanitized to avoid leaking credentials.

## Tests

```bash
source .venv/bin/activate
python make_frontend.py --check
python -m pytest -q tests
node --check frontend/src/advanced_investigation.js
python tests/browser_advanced_investigation_smoke.py
```

The browser smoke test uses a temporary SQLite database and simulated public-provider result. It verifies actual UI navigation and approval/graph persistence. CI's PostgreSQL and Docker jobs remain unchanged.

## Limitations

No durable cross-provider batch queue, new commercial APIs, graph-wide identity deduplication, automatic merges, or probabilistic attribution scores are provided. A complete provider registry with per-provider distributed budgets and a manual merge-with-undo tool are possible future improvements.

Monitoring, background workers, case snapshots, and v0.25 commercial integrations continue unchanged. No migration is needed.
