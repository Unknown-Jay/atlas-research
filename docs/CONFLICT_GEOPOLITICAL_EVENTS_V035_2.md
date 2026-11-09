# Atlas Research v0.35.2 — Conflict Event & Geopolitical Discovery

This release adds three **review-only** server-installed Transform Hub adapters. They use fixed HTTPS provider endpoints, bounded first-page requests, and the existing authenticated Transform Hub execution route and provider-usage ledger. There are **no direct graph mutations, background collection jobs, new database tables, event alerts, or automatic claims of verification**.

## Distinct source types

| Adapter | Required saved entity | Source | Access | Returned candidates |
| --- | --- | --- | --- | --- |
| `ucdp_ged_country_events` | Place: `Ukraine`, `Russia`, or `UCDP Country 369` style identifier | Version-pinned UCDP Georeferenced Event Dataset (GED **26.1**) | UCDP API access token, free by request | Coded `Event` candidates; category, dyad, event dates, best fatality estimate, UCDP ID |
| `acled_country_events` | Place with exact country name (e.g. `Ukraine`) | ACLED political violence, protests and strategic events | myACLED OAuth access token; licence-dependent | Coded `Event` candidates; country, date, type, actors, fatalities, source |
| `gdelt_news_coverage` | Place, Organization or Event with a valid search label | GDELT DOC 2.0 ArticleList (14-day window) | Public, no key | `Document` candidates: publisher article, title, observation date; **not an incident dataset** |

The UCDP GED API's Country field requires a numeric **Gleditsch–Ward country code**. Atlas recognizes `Ukraine` → `369` and `Russia` → `365`, as verified in the UCDP API documentation. For other countries, save a separate Place entity with the label `UCDP Country <number>` using its verified UCDP code. Atlas deliberately does not guess national codes from names. Do not confuse this special Place label with a verified administrative identifier or attribute ownership to a coded actor automatically.

## Contract and safeguards

- UCDP endpoint: `https://ucdpapi.pcr.uu.se/api/gedevents/26.1`. The `x-ucdp-access-token` header is required; dataset version is pinned for reproducibility. Filters: Country, StartDate, EndDate, pagesize=15, page=1. Default dataset window **2025-01-01 through 2025-12-31**, configurable for this same version with `ATLAS_UCDP_START_DATE` and `ATLAS_UCDP_END_DATE`. UCDP does **not** guarantee chronological ordering; first page is a sample, not a historical timeline or full country total.
- ACLED endpoint: `https://acleddata.com/api/acled/read`; bearer token in Authorization header. One first-page exact-country request covering the previous 90 days, limit=15, no automatic pagination or token refresh. The **OAuth token expires after approximately 24 hours**; refresh it outside Atlas using myACLED's documented OAuth flow and restart the web service with a fresh token. Never put account passwords into Atlas configuration or Git. Access and redistribution are governed by the ACLED account terms.
- GDELT endpoint: `https://api.gdeltproject.org/api/v2/doc/doc`; one ArticleList query with `maxrecords=15`, `timespan=14d`, no API key. Its indexed articles may refer to alleged, fictional, outdated, unrelated, or repeatedly reported events. They are classified as **news coverage**, not factual conflict incidents.
- All adapters reject provider-supplied redirects, use a hard-coded HTTPS destination, disable inherited proxy settings, cap streamed responses at 550 KB, and suppress secrets from URLs and user-visible findings.
- All findings are marked **Unverified**, retain provider name, stable ID or URL, citation, source type, and notes about uncertainty. UCDP and ACLED candidate source links point to their official dataset portals rather than falsely claiming to be direct event permalinks.
- The existing `provider_usage.reserve(...)` applies to provider IDs `ucdp`, `acled`, and `gdelt`. To cap attempts, append `ucdp=5,acled=5,gdelt=5` to the existing `ATLAS_PROVIDER_DAILY_LIMITS`. These are *Atlas attempted operations*, not vendor quota or payment guarantees.
- No evidence or graph data is changed until an analyst explicitly reviews and imports a candidate. Matching reports from two datasets do **not** automatically corroborate the same incident.

## Provider setup

Request a UCDP API token from the contact given in [official API instructions](https://ucdp.uu.se/apidocs/index.html). Keep the token in your local, private `.env` as `ATLAS_UCDP_API_TOKEN`.

For ACLED, register via [myACLED and official API instructions](https://acleddata.com/api-documentation/getting-started). Generate a bearer **access token** through the documented OAuth workflow. Store only the temporary access token in the private environment variable `ATLAS_ACLED_ACCESS_TOKEN`. Note that approved scopes and access tiers vary. Do not commit tokens, cookies or passwords. Never send them to GitHub Actions logs.

The optional `compose.conflict_events.yaml` overlay passes these values to Atlas's web container. If either is unset, its respective transform is unavailable; the public GDELT discovery remains available.

## Rollout / limitations

This is an initial collection-and-review increment, not a complete conflict database, automatic event deduplication engine, fatality trend chart or forecast. For temporal analysis or estimates of counts, later releases must implement bounded pagination, coverage metadata, consistent temporal aggregation, cross-dataset ontology and spatial precision. Treat historical data revisions and dataset updates as new sources, never overwrites.

No Alembic migration is required; schema head remains `0027`. Application version `0.35.2`.

Provider docs: [UCDP API](https://ucdp.uu.se/apidocs/index.html), [ACLED](https://acleddata.com/api-documentation/getting-started), [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/).
