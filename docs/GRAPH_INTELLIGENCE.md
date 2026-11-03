# Atlas v0.15 — Graph Intelligence

Graph Intelligence is **read-only** structural analysis of a saved Atlas investigation. It does not call an AI model or OSINT provider, scrape websites, add relationships, merge accounts, or infer a person's identity. The original graph and cited relationships remain the source of record.

## Features

- **Network overview:** entity and relationship counts, distinct-neighbor degree, isolated entities, and connected components.
- **Shortest paths:** choose two entities. Atlas finds a minimum-hop path. With equally short paths, it prefers those containing more **sourced Documented** relationships. You can require *sourced Documented only*; a confidence label without a citation or URL is insufficient.
- **Shared neighbors:** compare one entity with others and inspect each underlying pair of relationship records. A shared host, username or public record does not establish shared ownership or identity.
- **Structural clusters:** deterministic asynchronous label propagation (at most 20 passes). Clusters group graph topology only; they do not represent verified communities, organizations or threat actors. Isolates remain singleton clusters.
- **Research leads:** candidate *pairs* that share one or more intermediate nodes, with up to eight supporting neighbors and original relationship IDs, labels, source citations, URLs, providers, dates and confidence labels. These are **review prompts**, not proposed fact assertions.

## Using it

Click **Network analysis** in the graph workspace, or choose **Graph → Graph intelligence**. The five tabs are Overview, Shortest path, Shared neighbors, Clusters and Research leads. Click **Highlight** or **Locate** to select the relevant graph nodes, without adding edges or modifying the stored graph. The source list of each lead can be expanded for review.

In the native Atlas command console:

```
intel overview
intel path
intel shared
intel clusters
intel candidates
graph analyze
```

The commands open the corresponding analysis view. Path and neighbor entity selection remains in the visual form. These are Atlas-native commands, not shell commands.

## REST API

All new routes use the existing Atlas API authentication and same-origin security boundary. `project_id` identifies an existing saved investigation.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/projects/{project_id}/graph-intelligence` | Summary, components, clusters, top nodes, research leads |
| POST | `/api/projects/{project_id}/graph-intelligence/path` | Shortest path between two entity IDs |
| GET | `/api/projects/{project_id}/graph-intelligence/shared?entity_id={id}&documented_only=false` | Shared neighbors |

Path request body:

```json
{"sourceId":"n1","targetId":"n2","documentedOnly":false,"maxHops":12}
```

`maxHops` must be from 1 to 12. Invalid or unknown IDs return a client error. Returned edges preserve original source/target direction, evidence and confidence. Requests cannot modify the database; version and audit events remain unchanged.

## Safety and interpretability

- Traversal regards an edge as **undirected for exploration**. This does **not** reverse the stored relation or infer any bidirectional real-world fact.
- **Documented** is an analyst-assigned label, not independently verified truth. The documented-only filter requires a traceable source field, not validation of the source's reliability.
- Two entities sharing infrastructure may be unrelated (shared hosting, public providers, public IP address reuse, historical records). A common username is not a person match.
- Clusters and top-degree entities identify structural patterns, not risk or culpability. The tool does not produce numeric identity probabilities.
- Dense hubs with more than 180 distinct neighbors are skipped for candidate generation. At most 25,000 candidate pairs are considered, with a maximum of 40 returned proposals. A `truncated` flag explains that results may be incomplete.
- Clusters and components each return at most 30 entries; the returned node IDs represent the original saved entities.
- Path queries and shared-neighbor comparisons can be filtered to source-backed Documented relationships, but the overall dashboard includes all saved edges to provide a clear picture of investigation structure.
- Analyst data is treated as untrusted text in the UI. External source links are only rendered for HTTP(S) URLs, with `noopener noreferrer`.

## Build and tests

Run:

```sh
python3 make_frontend.py
python3 -m pytest -q tests
```

Optional browser smoke test (needs Playwright and Chromium):

```sh
python3 tests/browser_graph_intelligence_smoke.py
```

The browser smoke test uses a temporary SQLite database, isolated server, fictional graph and fake sources; it does not call third-party lookup APIs. Your normal Docker + PostgreSQL deployment remains unchanged. No database migration or additional Python runtime dependency is required.

## Known limits

Atlas continues to use full-document project saves on graph changes. New analysis is read-only and does not affect this behavior. For very large graphs we should introduce incremental edits and asynchronous analysis jobs later. Named, persistent research clusters and automated relation suggestions with analyst approval are separate future features.
