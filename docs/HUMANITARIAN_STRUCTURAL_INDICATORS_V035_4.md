# Atlas v0.35.4 — Humanitarian and Structural Indicators

Three **analyst-initiated** review-only transforms for saved `Place` graph entities:

1. `worldbank_structural_indicators` — public World Bank WDI: population, GDP per capita, and annual inflation, with country, year, indicator and numeric value. Single call for three fixed indicators, no key.
2. `hdx_humanitarian_needs` — HDX HAPI country-scoped first page of OCHA humanitarian needs observations; requires `ATLAS_HDX_APP_IDENTIFIER` generated from [HDX HAPI](https://hdx-hapi.readthedocs.io/en/latest/getting-started/). Only one bounded request. Returned counts **must not be added together** across overlapping sectors, statuses, population groups, age groups or areas.
3. `unhcr_refugee_population` — a manually triggered, first-page UNHCR `PopStatsOfficial` view for country of asylum and `REF_UNHCR` category; no key. Not total displaced people or all refugees. **Do not use for automated monitoring**: the UNHCR API is designed for research/occasional queries, not a production backend. [UNHCR terms and query examples](https://refugeedata.unhcr.org/en/documentation/technical-reference/api/).

Input matching is deliberately strict: save a Place with an exact recognized country name (for example `Ukraine`, `Sudan`, `Mali`, `South Sudan`, `Afghanistan`), or use the explicit ISO3 syntax `ISO3 UKR`, `ISO3 SDN`, etc. No fuzzy/geocoding assumptions. Source-coded population or economic figures are data points, not evidence of causation, conflict responsibility or future outcomes.

All findings are represented as source-record `Document` candidates, not conflict `Event` claims; they retain `sourceUrl`, `externalId`, `citation`, `notes`, `confidence='Unverified'`, and retrieval timestamps in their transform response. Findings are limited to 12, with no automatic page walking, graph writes, file downloads, or provider API credential exposure in URLs. The existing Transform Hub limits, authorization, review and graph-approval pathways remain authoritative.

**Not included:** ACLED API access (can remain denied); full refugee series; automated UNHCR polling; unrestricted World Bank indicator selection; SIPRI scraping or redistribution. SIPRI arms-transfer records can later be integrated only through a permitted export/import with the applicable licence. See [SIPRI data policy](https://www.sipri.org/databases/armstransfers).

**No Alembic migration.** Existing revision `0027` remains the head. No new dependency; `httpx` and `fastapi` are already used in Atlas.
