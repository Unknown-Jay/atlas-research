# Atlas Research v0.35.0 — Historical Web Intelligence

This release starts the Conflict & Geopolitical Intelligence phase with **archived URL-index discovery** in the **existing** Research → Transform Hub. It does not add a separate archive-scanning engine or repeat existing enrichment providers.

## Installed transforms

| Transform | Saved input types | Result type | Network activity |
|---|---|---|---|
| `wayback_capture_history` — Wayback Machine capture history | Domain, Website | Website | One bounded GET to Internet Archive's CDX capture index |
| `commoncrawl_capture_index` — Common Crawl historical URL index | Domain, Website | Dataset | One bounded GET to the public collections catalog, then one GET to the latest supported collection's URL index |

Both transforms are **public/no key** and pass through the existing authenticated, case-scoped, version-checked Transform Hub execution route and provider-operation ledger. The operator can cap their Atlas operations using `wayback=N,commoncrawl=N` in `ATLAS_PROVIDER_DAILY_LIMITS`. These values count **Atlas operations**, not individual HTTP calls or provider bills. All returned items remain **Unverified** and are imported only after explicit analyst review. The source URL and provider retrieval/capture timestamps are preserved in the reviewed result.

## Evidence and analytical semantics

- Wayback returns at most **18** selected successful HTML/XHTML capture records, in chronological display order. The index query uses an exact URL match, a month-level timestamp collapse, and an upper request limit. A domain is interpreted as the `https://domain/` **homepage**, not every page on that domain. A Website uses the exact saved URL path (without query parameters).
- Source links point to the **Wayback replay URL** for a specific capture. Provider-supplied original URLs must match the exact saved target hostname and path before inclusion.
- Where the Wayback index returns digests, the adapter notes whether a listed capture's provider-reported digest differs from that of the preceding listed capture. **This is not a text diff, evidence-vault hash, integrity seal, indication of intent, or proof of a material change.** HTML content is not downloaded in this release.
- Common Crawl looks in the **latest supported public index** only. Its rows reference indexed historical crawls and link to the **index search**, **not** a replayed page. It does not retrieve WARC records or search earlier collections. A no-results finding cannot exclude captures in other collections.
- Neither source's capture date is necessarily the original publication date. Missing captures do not establish that material never existed, nor that a page was deleted.
- Both adapters use static allowlisted HTTPS provider endpoints, no redirects, no environment-proxy trust, bounded response size (400 KB), fixed timeouts, and public-host input validation. No target site is contacted directly. There is no archive creation, bulk crawl, arbitrary user-specified index endpoint, active scan, privileged URL fetch, or automatic graph modification.

## Privacy and constraints

Saved Website inputs must be HTTP(S) URLs without credentials, query parameters, fragments, or non-default ports. Domain inputs must be public DNS names. IP literals, localhost, internal/test domains, and control characters are rejected. These restrictions reduce inadvertent transmission of internal targets or URL tokens to archive operators, but do not substitute for internal data-classification and provider policy review. Archive metadata and outbound lookup targets leave your Atlas deployment only when an analyst explicitly invokes a transform.

Provider outages (including Internet Archive CDX unavailability), provider throttling, deleted/blocked captures, and index coverage limitations are surfaced as controlled errors or no results. A delayed/denied CDX lookup should not be bypassed by scraping the archive.

## Existing functionality and release contract

- No new route, authorization bypass, database table, Alembic migration, or credential is introduced.
- Existing Shodan, SpiderFoot, Censys, RIPEstat, CT, SecurityTrails, OTX, VirusTotal, urlscan.io, OpenCorporates, OpenSanctions, GLEIF, monitoring, evidence vault, correlation, and analyst approval workflows are not modified.
- The existing Transform Hub renders the new choices from the server-side catalog; `frontend/src/atlas.js` does not need a fragile menu patch. Regenerate `app/static/index.html` after the version bump.
- Updated version: **0.35.0**. Database revision stays **0027 (head)**.
- Files: `app/historical_web_intelligence.py`, `app/transform_hub.py`, `app/version.py`, `tests/test_historical_web_v0350.py`, this documentation, plus locally generated `app/static/index.html`.

## First-run acceptance in a test investigation

1. Select or save a **Domain** entity for a public website (e.g. `example.org`), open **Research → Transform Hub**, and find **Wayback Machine capture history** and **Common Crawl historical URL index**.
2. Run Wayback. Check that dated capture candidates have Wayback source links, a source/retrieval timestamp, and `Unverified` status. If the provider is unavailable, confirm Atlas shows a provider failure instead of inventing captures.
3. Run Common Crawl. Check that index metadata is clearly distinguished from archived web-page content. The newest collection might not contain the target; this is not evidence of absence.
4. Use a saved public **Website** entity to test exact-path matching. A source with a different hostname/path must never be accepted as that entity's captured page.
5. Confirm only explicitly selected findings enter the investigation; no graph changes should occur on lookup alone.
6. Confirm other Transform Hub sources remain present and daily operation caps apply to `wayback` and `commoncrawl` if configured.

## Next planned iterations

- **v0.35.1**: UN Digital Library and ReliefWeb official-document discovery, tied to the same evidence-review workflow.
- Later historical-source enhancement: controlled retrieval of archived page bodies, content-type verification, extraction and reproducible textual diffs with capture-body SHA-256 and explicit analyst approval. That feature is **not present in v0.35.0**.

## Provider documentation

- Internet Archive Wayback CDX: https://github.com/internetarchive/wayback/tree/master/wayback-cdx-server
- Internet Archive Availability API (separate, closest snapshot only): https://archive.org/wayback/available?url=example.org
- Common Crawl index: https://index.commoncrawl.org/
- Common Crawl data access: https://commoncrawl.org/get-started
