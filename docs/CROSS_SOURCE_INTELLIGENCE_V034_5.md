# Atlas Research v0.34.5 — Reviewed Cross-Source Intelligence Correlation

This release extends **the existing Evidence Correlation API** (`GET /api/projects/{project_id}/investigation/correlations`) with `sourceIntelligence`. It does **not** create a separate graph, provider-lookup endpoint, merge service, or database table. It also adds a **Correlation → Cross-source intelligence** menu and a **Cross-source profile** control in the selected graph entity inspector.

## Scope and data contract

- Input is **saved graph edges and nodes** in the authenticated investigation. Transform Hub lookups that an analyst has not imported are not correlated.
- Groups use **exact directed source/target node IDs** and the exact normalized predicate. Only the established allowlist of positive/negative predicates (owns/does not own, controls/does not control, operates/does not operate, hosts/does not host, associated with/not associated with, connected to/not connected to) yields a possible explicit claim tension. Opposite-direction or merely similar claims are never merged.
- Known provider-name variants (for example, Shodan InternetDB and Shodan Host) are grouped into one provider family to avoid false diversity. Each profile reports named provider diversity, distinct publisher domains, distinct evidence references, missing references, repeated references, and evidence rows (with link, citation, observed time and confidence). Publisher/source diversity is only a **review signal**, never proof of independent corroboration.
- URL fragments are removed when counting references; paths and queries remain significant. Citations without a URL are counted as references but provide no publisher-domain evidence. Provider names alone do not substitute for source provenance.
- The digest `previewSha256` is a **deterministic display-integrity checksum** of the analyzed snapshot; it is not an immutable vault record, a signature, or an independent certification.
- Read-only, no API calls or credit usage, no automatic graph writes, no verification or source scoring, no sanctions/identity/ownership inferences. Existing entity-resolution and graph promotion protections remain unchanged.

### Limits

- Up to 5,000 saved edges examined and 2,000 saved nodes indexed per call.
- Up to 120 relationship profiles returned; up to 12 assertion details and 16 named providers per profile. Summary counts reflect all analyzed groups and the `truncated`, `assertionsTruncated`, and `providersTruncated` fields indicate caps.
- The frontend displays up to 60 profiles per opening, with a visible cap notice. It uses DOM text nodes instead of interpolating provider-supplied HTML, and validates links before opening them.
- Access control is inherited from the **existing** project-scoped investigation correlation endpoint. No new public APIs or routes are introduced.

### JSON shape (representative)

```json
{
  "sourceIntelligence": {
    "version": 1,
    "projectId": "existing-project-id",
    "projectVersion": 7,
    "summary": {
      "savedAssertionsExamined": 42,
      "relationshipProfiles": 18,
      "multiProviderProfiles": 3,
      "potentialClaimTensions": 1,
      "reusedReferenceProfiles": 2
    },
    "profiles": [{
      "source": {"id":"a","type":"Organization","label":"Example A"},
      "target": {"id":"b","type":"Domain","label":"example.org"},
      "predicate":"hosting",
      "assertionCount":2,
      "providerCount":2,
      "providers":["censys","shodan"],
      "publisherDomainCount":2,
      "referenceCount":2,
      "reusedReferenceCount":0,
      "missingReferenceCount":0,
      "potentialClaimTension":false,
      "signals":["multiple_provider_reports","multiple_publisher_domains"],
      "reviewRequired":true
    }],
    "truncated":false,
    "previewSha256":"...",
    "methodology":"..."
  }
}
```

The fields are part of the existing correlation response; all its pre-existing `groups`, `summary`, `methodology`, and `truncated` fields are retained.

## Manual acceptance

1. Save two **independently imported, source-linked** graph relationships between the same pair of entities, same directed predicate, with two different recorded provider names. Do not create claims solely to exercise testing in a real investigation; use a test project.
2. Open **Correlation → Cross-source intelligence**. Confirm the review shows the provider names, separate source references, and no verified/truth score.
3. Select an entity and use **Cross-source profile** in its inspector. It should show only profiles involving that selected node.
4. Add an explicit opposite assertion to the same directed relationship in a test project, e.g. `controls` and `does not control`; confirm it is shown as a *potential claim tension*, not an established contradiction.
5. Reuse the same source URL with different URL fragments and confirm Atlas labels it as a reused reference. Try missing citations and check the warning.
6. Confirm that opening or closing the workspace never modifies saved graph version or creates new nodes/edges. The pre-existing Evidence Correlation workbench should still operate.

## Release and compatibility

- Application `0.34.5`; Alembic stays at `0027 (head)`; no schema migration and no new credentials.
- Changes: `app/cross_source_correlation.py`, `app/evidence_correlation.py`, `app/version.py`, `frontend/src/atlas.js`, `tests/test_cross_source_correlation_v0345.py`, and this document. Regenerate `app/static/index.html` with `python3 make_frontend.py` **after applying**.
- The patch is derived from a reconstructed partial source snapshot, not your live Mac checkout. Run `git apply --check` first and stop if it fails.
