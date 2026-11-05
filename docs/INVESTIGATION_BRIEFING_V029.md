# Atlas Research v0.29.0 — Source-linked Investigation Briefing

## Purpose

The **Briefing** view (Research → Advanced Investigation → Briefing, or `investigate brief`) is a deterministic, read-only summary of the *current saved investigation*. It joins graph-structure observations with existing v0.28.5 relationship evidence signals, then surfaces next verification tasks. It makes **no new external provider calls**, invokes **no AI model**, and does **not** change the investigation.

## What it displays

- **Coverage:** saved entity and relationship counts, source-referenced links, number of disconnected components, and explicit saved claim-tension counts.
- **Central network anchors:** candidates with many peripheral (degree-one) neighbors and distinct connected neighbors. Their displayed source evidence always links to the original saved relationship ID.
- **Structural connectors:** articulation points in an *undirected* projection of the saved graph. A connector can have just two links; removing it would split a connected component. These positions are **structural only**, not evidence of coordination or shared control.
- **Evidence patterns:** reused references, multiple publisher domains, and narrowly defined opposing saved directional claims, reused from the existing correlation engine. Different domains are **not** proof of independent verification.
- **Research gaps:** missing relationship citations/URLs, source-poor anchors/connectors, explicit contradictory assertions requiring context review, and disconnected subgraphs. These are **suggestions**, not conclusions.

## Reviewing evidence

Expand **Inspect saved relationship references** to view the saved relationship direction, predicate, confidence label, provider, date, citation, and source link. **Inspect relationship** or **Inspect entity** returns to the graph and selects the original saved record; it does not approve, create or merge anything. Analysis is project-scoped and checks the project version before using drill-down actions.

## Conservative limits and methodology

- Up to **8** anchor hubs, **12** connectors, **8** correlation groups, **14** research-gap cards, and **5** evidence records per display group. Totals reflect the full saved graph where noted; displayed evidence is capped.
- The existing v0.28.5 correlation result returns at most 80 relationship-review groups, and this briefing draws its detailed evidence-review entries from that bounded list.
- Graph topology is treated as undirected for structural calculations, but evidence records preserve original source/target direction. Parallel relationship records do not artificially inflate a node's distinct-neighbor count. Self-relationships are not considered connections.
- Source coverage means only **citation or source URL present**. It does **not** establish accuracy. Two separate publisher URLs might derive from one upstream claim.
- No inference of identity, ownership, threat-actor attribution, wrongdoing, geographic location or real-world alliance is made.
- The output is reproducible from saved data. Refresh after graph edits or project switches to obtain an updated briefing.

## Implementation and verification

New backend module `app/investigation_briefing.py` exposes `GET /api/projects/{project_id}/investigation/briefing`, under the same project authentication boundary as the rest of Atlas. The iterative articulation-point calculation avoids recursion-limit failure on long graphs. No provider keys, schema migrations, new runtime dependencies or changes to persistent records are required.

Validation commands from the repository root:

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_investigation_briefing_smoke.py
```

Complete Docker and local browser verification before merging to GitHub. Never use an automatically generated briefing as a substitute for examining original sources.
