# Atlas Research v0.35.1 — Official Documents & Humanitarian Reports

This release extends **Research → Transform Hub** with **read-only, analyst-reviewed discovery** of UN Digital Library bibliographic records and ReliefWeb humanitarian report metadata. It does not change graph or evidence automatically and does not fetch report files, full text, or attachments.

## New transforms

| ID | Source | Saved input type | Output type | Requests | Configuration |
|---|---|---|---|---|---|
| `un_digital_library_documents` | UN Digital Library | Organization, Place, Event, Document | Document | One public search | No key |
| `reliefweb_humanitarian_reports` | ReliefWeb API v2 | Organization, Place, Event, Document | Document | One search | **Pre-approved `ATLAS_RELIEFWEB_APPNAME`** |

Both searches use the selected saved entity's label, not an arbitrary URL or uploaded query code. They return up to **12 candidates**, all **Unverified**. Source links point to a UN Digital Library record or ReliefWeb report page and require explicit analyst review for any later import. No full-text validation or document hash is claimed. The absence of results is not evidence that no document exists.

UN Digital Library uses its documented `GET https://digitallibrary.un.org/search` endpoint with `of=xm` MARCXML and a small fixed result count. Records may be metadata-only with no downloadable document. Atlas preserves available record identifier, document symbol, creator, and publication-date metadata, when provided. It does not claim a particular record is an authoritative policy position merely because it appears in a search result.

ReliefWeb uses the documented `POST https://api.reliefweb.int/v2/reports?appname=...`, with `profile=list`, a single result page, and fixed query limits. ReliefWeb requires every API request to use a **pre-approved appname** even for read-only searches. Request approval from https://apidoc.reliefweb.int/ . **Do not invent or use an unapproved name.** The integration is displayed as unavailable until the approved name is configured and passed to the Atlas web container via `compose.official_documents.yaml`. The appname is an identifier sent in query parameters, not a payment method or API secret. Report source organization and original publication date are preserved when available; ReliefWeb is an aggregator, not necessarily the report's author.

### Usage accounting

The new transforms reuse Atlas's v0.34.2.3 provider operation ledger, in which one transform invocation is one Atlas-accounted operation regardless of provider HTTP internals. Example operator caps: append `un_digital_library=12,reliefweb=6` to your existing `ATLAS_PROVIDER_DAILY_LIMITS` value. These caps are not a guarantee of provider quotas or cost; other code paths may be outside the ledger. Both new transforms are non-billable in Atlas, and neither needs `ATLAS_ALLOW_BILLABLE_LOOKUPS=1`.

### Security boundaries

- Static fixed HTTPS provider endpoints: no target-domain fetching, open redirect following, arbitrary SSRF endpoint, HTML rendering, PDF download, file ingestion, or graph write.
- Network timeout, response byte cap (350 KB), no proxy trust, explicit response schema checks, bounded returned record count (12), and whitelist-generated source links.
- No inference that a search hit corroborates a claim; all hits remain **Unverified**, even when they refer to official documents.
- Provider indexing, licensing and publisher rights still apply to any separate analyst access or reuse of a linked report.
- Case-scoped authenticated Transform Hub route and existing concurrency/usage limits remain in force. No new route or permissions are introduced.

## Acceptance testing

1. Select a saved **Place**, **Event**, **Organization**, or **Document** entity in an authorized investigation. Open **Research → Transform Hub**.
2. Run **UN Digital Library document search** and confirm that result links lead to `https://digitallibrary.un.org/record/{id}` and document symbols, dates and creators appear only when supplied by metadata.
3. Without an approved ReliefWeb appname, verify the ReliefWeb transform appears as unavailable. If you have an approved name, configure it privately, deploy `compose.official_documents.yaml`, and run **ReliefWeb humanitarian report search**.
4. Confirm each report has a `reliefweb.int/node/{id}` source link, publisher/date metadata when present, `Unverified` status, and **no automatic import or graph modification**.
5. Confirm the previous Wayback, Common Crawl, GLEIF, RIPEstat, Shodan, SpiderFoot, Censys, SecurityTrails, threat, corporate and monitoring features are unchanged.

## Release contract

Application version **`0.35.1`**; Alembic remains **`0027 (head)`**. No migration, provider subscription, or new Python package is required beyond Atlas's existing `httpx`/FastAPI dependencies.

Release files: `app/official_documents_intelligence.py`, `app/transform_hub.py`, `app/version.py`, `compose.official_documents.yaml`, `docs/OFFICIAL_DOCUMENTS_HUMANITARIAN_V035_1.md`, `tests/test_official_documents_v0351.py`, and regenerated `app/static/index.html` (generated locally, not in patch).

Official documentation: https://digitallibrary.un.org/help/search-engine-api?ln=en ; https://apidoc.reliefweb.int/ ; https://apidoc.reliefweb.int/read/resources/reports/ .
