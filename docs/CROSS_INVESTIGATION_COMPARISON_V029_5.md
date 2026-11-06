# Atlas v0.29.5 — Cross-Investigation Identifier Comparison

This release adds **Cases → Compare** and `case compare` to review shared public identifiers between **two explicitly selected saved investigations**. Comparison is deterministic, local, read-only and uses the *current saved* graph from each investigation. It does not launch providers, scan all projects, infer identities, or merge data.

## How to use

1. Open the source investigation and save any pending changes.
2. Choose **Cases → Compare investigations** (or **Cases → Compare** / `case compare`).
3. Select one other saved investigation in the same Atlas instance.
4. Optionally enable **Include exact username-text candidates**; this is off by default.
5. Click **Compare saved investigations**. Review each matched entity alongside saved citations, source URLs, and up to three neighboring relationship assertions per side.
6. Use **Inspect current entity** to return to the source graph, or **Switch & inspect compared entity** to deliberately switch to the second project. Neither action merges records.
7. Optionally download the result as a human-readable `.txt` file. Review that file before sharing it, because it can contain investigation names, entity labels, citations and source URLs.

## Matching rules

| Match key | Normalization | Interpretation |
|---|---|---|
| Public Domain | Lowercase, IDNA/punycode, strip terminal dot, validate hostname syntax | Same canonical domain **identifier**, not common operator |
| Public IP Address | Canonical IPv4/IPv6 text; only globally routable addresses | Shared infrastructure indicator, **not** attribution |
| Wikidata `externalId` | Exact `Q` identifier, uppercase, validated format | Same explicit knowledge-base reference recorded in both graphs; may be entered incorrectly |
| Username (opt-in only) | Strip leading `@`, lowercase; bounded public-handle syntax | **Review candidate only**: same handle text does not establish the same account, platform, or person |

Private/reserved IPs, invalid domains, arbitrary names, person labels, phone numbers and email strings are excluded. There is **no fuzzy identity matching**, no cross-project relationship import, and no automated linking or deduplication. The existing graph type schema does not include an ASN entity type.

### Scope and limits

- The source is the active saved investigation. The target is **one** project chosen by the operator. The endpoint refuses self-comparison and missing projects.
- The `/api/projects/{sourceProjectId}/investigation/compare` endpoint takes a `POST` body containing `targetProjectId`, optional `includeHandleCandidates` (default false) and `limit` (1–150, default 75). The UI displays up to 100 pairs.
- Duplicate labels may produce multiple pairs. The response reports the total number of matched entity pairs, the number shown and whether results were truncated. Match groups are sorted for stable output.
- Each returned match carries limited saved source/citation metadata and at most three neighboring relationship records on either side; those records are **assertions** and may be wrong or dated.
- Results are never stored in another investigation. Comparison requests make **zero external network requests** and do not touch the graph, case source register, checkpoints or history. Their presence in an output is not evidence that the corresponding sources remain available.
- Comparison uses **current saved graph states only**, not historical snapshots. Saved snapshots remain available via Spacetime → Historical Intelligence.

## Access boundary — important

Atlas v0.29.5 remains a **local-first, single-operator application**. With `ATLAS_API_TOKEN` enabled, the existing global token protects API access, but **Atlas does not yet implement user accounts, role-based access, or per-project authorization**. This feature only compares two deliberately selected projects and does not automatically enumerate matches across every project, but that is **not equivalent to a permission boundary** between operators. Do not use this release for multi-user isolation of confidential cases. For shared deployments, continue to restrict access at the host, reverse proxy and infrastructure layers.

## Reproducible verification

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_cross_investigation_smoke.py
python3 tests/browser_historical_intelligence_smoke.py
python3 tests/browser_evidence_provenance_smoke.py
python3 tests/browser_structured_reports_smoke.py
git diff --check
```

The browser smoke creates a disposable SQLite database and local authenticated server, checks an explicit A/B comparison, weak-handle opt-in, `.txt` download, deliberate target-project navigation, and unchanged saved records. No credentials or provider calls are required. Browser selection uses Playwright-managed Chromium on macOS or a discovered system Chromium on Linux.

**No new API keys, database migration, or runtime Python dependency** is introduced by this release.
