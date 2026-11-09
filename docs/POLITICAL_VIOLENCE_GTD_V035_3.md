# Atlas v0.35.3 — Terrorism & Political Violence Research

**Release:** 0.35.3 · **Alembic:** stays `0027` · **Access:** read-only Transform Hub, authenticated investigators · **Review:** Unverified candidates only.

## New additions, without duplicating v0.35.2

1. **UCDP GED one-sided violence:** one authenticated and version-pinned `gedevents/26.1` query with `TypeOfViolence=3`, country and dates. Only entries with matching source-coded class and country are surfaced. The label describes intentional violence against civilians *as defined by UCDP*; it is **not** a terrorism finding.
2. **ACLED violence against civilians:** one authenticated exact-country query filtered to the ACLED `Violence against civilians` event type, with a 90-day date window. Actor and casualty fields remain *ACLED-coded claims*, not established perpetrator responsibility.
3. **GTD licensed historical incident archive:** optional read-only lookup against a **locally owned, lawfully obtained CSV export** of the START Global Terrorism Database workbook. The GTD corpus is historical, ending in 2020 with a partial 2021 dataset; Atlas does not fetch or bundle it. The adapter returns at most 15 country-filtered, recent incidents with source attribution, coding uncertainty and an event ID. It **never** calls third-party sites or downloads the archive.

All three transforms use saved **Place** entities, only return `Event` candidates, and inherit Atlas provider-usage accounting, access controls, and analyst graph-import review. Neither the production API nor the graph schema changes; no migration is needed.

A single first-page result is an incomplete sample, not a comprehensive incident timeline. Classifications across UCDP, ACLED and GTD use different inclusion rules; do not treat them as interchangeable or legally determinative. GTD excludes state terrorism in its own methodology; preserve this limitation when comparing datasets.

## Required settings

- UCDP: already supported `ATLAS_UCDP_API_TOKEN`, `ATLAS_UCDP_START_DATE`, `ATLAS_UCDP_END_DATE`; leave unavailable without a valid token.
- ACLED: already supported `ATLAS_ACLED_ACCESS_TOKEN` from myACLED OAuth; expires and needs external renewal.
- GTD: optional `ATLAS_GTD_CSV_PATH=/app/private_gtd/gtd.csv`. Without a mounted file, leave unset; Atlas does not download or supply one.
- Provider usage limits: existing `ucdp` and `acled` counters also govern the new transforms; optionally append `gtd_local=10` to `ATLAS_PROVIDER_DAILY_LIMITS`. These count Atlas operations, not paid provider credits.

## Obtaining a GTD dataset (optional and separate)

1. Review START's terms and download the workbook through its authorized form: https://www.start.umd.edu/download-global-terrorism-database . The download is not a public API and must not be redistributed as raw data.
2. If your rights permit the use, export the original GTD workbook's main data sheet as UTF-8 CSV (e.g. Excel/Numbers); retain these original columns: `eventid`, `iyear`, `imonth`, `iday`, `country_txt`, `city`, `attacktype1_txt`, `targtype1_txt`, `gname`, `nkill`, `doubtterr`.
3. Store the resulting `gtd.csv` **outside** the Atlas repository, backup archives and image-build context. Don't commit it, upload it, attach it to CI artifacts, or put it in a web-accessible directory.
4. Mount **only this file**, read-only, to `/app/private_gtd/gtd.csv` in the Atlas **web** container. In a private, untracked overlay named `compose.gtd.local.yaml`, put:

   ```yaml
   services:
     web:
       environment:
         ATLAS_GTD_CSV_PATH: /app/private_gtd/gtd.csv
       volumes:
         - type: bind
           source: /absolute/path/outside/Atlas/gtd.csv
           target: /app/private_gtd/gtd.csv
           read_only: true
   ```

   Replace the host source path with the absolute path to your lawful, privately stored CSV. Ensure the file is readable by the non-root Atlas web service. Keep the private overlay **untracked** and use `-f compose.gtd.local.yaml` for the optional extra Compose layer.
5. Confirm the version, provider availability and country names; then use **Research → Transform Hub → GTD licensed historical incident archive** on a saved Place such as `Ukraine`.

The GTD reader accepts only the precise `/app/private_gtd/gtd.csv` location, rejects symlinks and incompatible schemas, parses up to 400,000 records from at most 650 MB, and emits only 15 bounded summaries. No raw row export, bulk API or automatic graph write is added. If your licensed file is XLSX-only, CSV conversion is performed **outside** Atlas; this release does not depend on Excel libraries inside the Docker image.

## Evidence / ethics safeguards

- Preserve codebook definitions, incident ID and historical coverage date; the provider download page is a dataset-level citation, not an individual incident permalink.
- Unknown month/day values are labelled as partial dates rather than invented days.
- Record labels, reported groups, and fatalities remain provider-coded and Unverified.
- An event's presence in GTD, UCDP or ACLED does not establish legal guilt, designated organization status or a causal explanation.
- The GTD dataset's license remains the analyst's responsibility. Do not redistribute the raw dataset or publish bulk derived replicas without obtaining permission.

## Official references

- [UCDP API, versioned GED and TypeOfViolence filter](https://ucdp.uu.se/apidocs/)
- [ACLED API filters and event coding](https://acleddata.com/api-documentation/acled-endpoint)
- [START GTD official download](https://www.start.umd.edu/download-global-terrorism-database)
- [START GTD methodology / terms FAQ](https://www.start.umd.edu/gtd-faqs)
