# Atlas Research v0.18 — Data Integration & Smart Layouts

This release extends **v0.17** without changing database tables. It introduces a
review-first local file ingestion engine and layout algorithms for larger investigations.

## Importing CSV data

Open **Data → Import CSV / GraphML** (or type `data import` in the Atlas console).
Choose CSV, load an **Entities CSV** and optionally a **Relationships CSV**.

Suggested entity columns:

```csv
id,type,label,citation,url,description,externalId
org1,Organization,Sample Foundation,,https://example.org,Example source,
dom1,Domain,example.org,,https://example.org,,
```

Suggested relationship columns:

```csv
id,source,target,label,confidence,citation,url,notes
edge1,org1,dom1,operates,Unverified,,,Research hypothesis
```

- `id` values must be unique within the input. Relationship `source`/`target` refer to **node IDs**.
- The entity CSV supports basic column mapping for `id`, `label`, `type`, `citation`, `url`, and `externalId`. You can use a `name` column as the label without mapping.
- Supported entity types: `Domain`, `Website`, `IP Address`, `Phone`, `Organization`, `Person`, `Place`, `Event`, `Email`, `Username`, `Document`, `Dataset`.
- Supported confidences: `Documented`, `Probable`, and `Unverified`. `Documented` without a source is downgraded to `Unverified` and reported.
- Exact matching type + case-insensitive label are reused as existing nodes, not blindly duplicated. This is **not** an identity assertion.
- If an input row is malformed, it is skipped with a review notice. Other rows may be previewed, but no changes are committed until approval.

### GraphML

Choose GraphML and load a `.graphml` file. The parser supports standard GraphML `node`, `edge`, `key`, `data`, and `attr.name` fields, such as `label`, `type`, `citation`, `confidence`, `url`, and `description`. Basic namespace-aware GraphML is supported. Advanced yEd styling, hyperedges, nested graphs, and geometry schemas are not preserved in v0.18. DTD/entity declarations are prohibited. Atlas does not dereference external GraphML links.

## Safe review and graph updates

1. The **Preview** endpoint parses the dataset and reports valid candidate entities, relationships, duplicates and issues. It does not mutate the graph.
2. Review and select candidates. Relationships require both endpoints to be present in the existing graph or selected for import.
3. The **Import** endpoint reparses the exact submitted contents and verifies the preview fingerprint and database revision (`projectVersion`).
4. Approval creates the selected graph entities and relationships in **one transaction**. The audit log records the import count. Reimporting identical data does not duplicate exact relationships.
5. If the project changed after preview, Atlas refuses import and asks you to preview again.

The importer rejects input larger than **500 KB**, more than **1,500 candidate nodes** or **4,000 candidate relationships**, and projects exceeding Atlas's existing 2,000-node/8,000-edge limits. No remote URL fetching or arbitrary plugin execution is included.

API endpoints (protected by the existing Atlas token):

- `POST /api/projects/{id}/imports/preview`
- `POST /api/projects/{id}/imports/commit`
- `GET /api/connectors`

Payloads use `format: "csv" | "graphml"`, `nodesCsv`, `edgesCsv`, `graphml` and optional `mapping`. Commits additionally send `projectVersion`, `fingerprint`, `nodeKeys`, and `edgeKeys` from the preview.

## Connector SDK and provider configuration

`app/integration_registry.py` defines `ConnectorManifest` and a typed `ConnectorAdapter` protocol. Administrator-reviewed adapters are explicitly registered in code. This release provides a **read-only provider catalog** and basic server-side connector enable/disable configuration. It does not automatically load arbitrary plugins from the web or expose API credentials in the browser.

Optional `.env` setting:

```dotenv
ATLAS_DISABLED_CONNECTORS=csv,graphml
```

The import API enforces this setting for the new file connectors. Existing transform endpoints retain their current configuration and access rules; the registry is not yet a universal provider credential manager. Add new provider code in a reviewed release and return normalized, reviewable findings rather than writing directly to the graph.

## Smart layouts

The graph's Layout dropdown and **Graph** menu now include:

- **Mind map:** breadth-first relationship levels, centered around the most connected entity of each component.
- **Web:** deterministic, force-directed springs with spatial repulsion and a collision-reduction pass.
- **Connected islands:** separate disconnected components into readable areas.

Original **Radial**, **Grid** and **Hierarchy** remain available.

Smart layouts support up to 1,500 entities, with deterministic coordinates and spatially bounded iteration. They save positions using the existing graph API and participate in graph Undo/Redo. Node symbols scale modestly with the number of incident relationships. Colors are distinct per entity type, and relationship labels are de-emphasized in dense graphs unless selected or zoomed in.

Console commands:

```text
atlas > graph layout mindmap
atlas > graph layout web
atlas > graph layout community
atlas > data import
atlas > data providers
```

These are Atlas-native commands; the console does **not** execute Bash/Zsh commands.

## Test and deployment

```bash
python3 make_frontend.py
python3 -m pytest -q tests
# Optional browser smoke test if Chromium and Playwright are available:
python3 tests/browser_data_integration_smoke.py

docker compose up --build -d web
```

Make a PostgreSQL backup before significant imports. No Alembic migration is needed for v0.18. Verify your project has saved after a layout change, and consider taking a v0.17 case snapshot before importing a particularly large dataset.

### Limitations

- CSV import expects separate entity and optional relationship files, not arbitrary spreadsheets.
- Column mapping currently covers entity fields; relationship files use standard column names.
- Preview shows a bounded number of notices and does not repair malformed records automatically.
- Semantic duplicate/entity resolution beyond exact type + normalized label remains a separate research task.
- Very dense graphs with hundreds of crossing edges may still benefit from filtering and smaller saved collections.
- Browser-rendering and JSON graph persistence are locally verified; real PostgreSQL/Docker deployment must be tested on the target host.
