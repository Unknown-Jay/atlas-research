# Atlas Research v0.34.2.2 — SecurityTrails Historical DNS

## Scope

Adds four *separate* reviewed Transform Hub adapters on an existing saved **Domain** entity:

| Transform ID | Label | Candidate type | Request |
| --- | --- | --- | --- |
| `securitytrails_a_history` | SecurityTrails Historical A Records | `IP Address` (IPv4) | `GET /v1/history/{hostname}/dns/a?page=1` |
| `securitytrails_aaaa_history` | SecurityTrails Historical AAAA Records | `IP Address` (IPv6) | `GET /v1/history/{hostname}/dns/aaaa?page=1` |
| `securitytrails_mx_history` | SecurityTrails Historical MX Records | `Domain` | `GET /v1/history/{hostname}/dns/mx?page=1` |
| `securitytrails_ns_history` | SecurityTrails Historical NS Records | `Domain` | `GET /v1/history/{hostname}/dns/ns?page=1` |

Historical DNS is **not** a fresh DNS scan. SecurityTrails's recorded first/last-seen dates are observations within its own coverage, not definitive boundaries for when a record existed. Shared hosting, mail gateways and delegated nameservers do not prove common organizational ownership. Results remain **Unverified**, source-linked, and only enter the graph via the existing explicit analyst-review/import path.

### Source of the API contract

- [SecurityTrails API overview](https://docs.securitytrails.com/docs/overview)
- [DNS history endpoint and supported record types](https://docs.securitytrails.com/reference/dns-history-by-record-type-old-1)
- [APIKEY authentication](https://docs.securitytrails.com/docs/authentication)
- [Quotas and rate limits](https://docs.securitytrails.com/docs/quotas-rate-limits)

## Access and billing safety

- `ATLAS_SECURITYTRAILS_API_KEY` is read **only on the server** and sent to the fixed `api.securitytrails.com` host through the `APIKEY` **header**, never a URL query parameter. The portal/Transform Hub must not display the key.
- Every transform is `cost='billable'`, so it requires `ATLAS_ALLOW_BILLABLE_LOOKUPS=1` **and** the analyst's explicit single-action billable consent. Existing authorization, project-version, and saved-node validation remains enforced by Transform Hub.
- **A single click makes exactly one HTTPS GET, for one RR type and the first page.** No automatic retries, next-page requests, provider searches, rescans, or background polling are performed. A response is capped at 1 MB and 24 review candidates. The UI result states when other pages exist.
- No local per-provider monthly credit meter, server-wide budget or durable request ledger is introduced in this release. One request may consume provider quota even if the response cannot be parsed or a candidate is later rejected. Repeated analyst clicks may consume additional credits.
- Historical DNS endpoints may be **unavailable on free accounts** or require a SecurityTrails commercial entitlement. An API key alone does **not** guarantee access. Do not assume lack of a payment card rules out billed API use: review account subscriptions, any auto-billing settings, and vendor quota terms before enabling. Atlas cannot see or change a provider's billing account.
- To disable only this source, add `securitytrails` to `ATLAS_DISABLED_CONNECTORS` (comma-separated list). To disable all Atlas billable transforms use `ATLAS_ALLOW_BILLABLE_LOOKUPS=0`.

## Credentials and deployment

Set in a **private** `.env` file, never committed:

```dotenv
ATLAS_SECURITYTRAILS_API_KEY=<a valid private SecurityTrails API key>
ATLAS_ALLOW_BILLABLE_LOOKUPS=1
```

Include the new web-only `compose.securitytrails.yaml` overlay in your existing Docker Compose invocation. For example:

```bash
docker compose -f compose.yaml -f compose.censys.yaml -f compose.securitytrails.yaml config --quiet
docker compose -f compose.yaml -f compose.censys.yaml -f compose.securitytrails.yaml up --build -d --force-recreate web worker scheduler
```

If using SpiderFoot too, also include `-f compose.spiderfoot.yaml --profile spiderfoot` **before** `up`/`config` and list `spiderfoot` among the services if you want to recreate it. Never paste the full output of `docker compose config`; it can display interpolated secrets.

## Inputs, provenance and failure policy

Only a syntactically valid ASCII/punycode DNS hostname is accepted as a saved **Domain** node. IDs, raw URLs, wildcards, local hostnames, private IP addresses, control characters and hostnames with paths are not accepted. An upstream hostname/type mismatch is a hard 502 error. Accepted record values are normalized according to the requested RR type, with non-global IPs filtered from A/AAAA results and invalid hostname targets filtered from MX/NS results.

Each candidate includes: normalized type and label, source API endpoint **without the key**, the queried domain, RR type, observed first/last-seen dates, UTC retrieval timestamp, an interval-sensitive stable external ID, and `Unverified` confidence. The first 100 record sets / first 50 values per record are scanned, with at most 24 candidates returned. Pages after page 1 are never fetched.

404 is reported as *no accessible record* (ambiguous missing data or entitlement); 401/403 indicate authentication/authorization; 429 indicates provider quota or rate limiting; errors are sanitized and do not include secret-bearing request details. HTTPS redirects and arbitrary client-supplied destinations are not followed.

## Non-goals and existing integrations

This version does **not** add TXT/SOA history, batch searches, credit-ledger persistence, an infrastructure timeline UI, an automated diff monitor, bulk pagination, or auto-graph promotion. Existing RDAP, RIPEstat, CT, Shodan, SpiderFoot, VirusTotal, urlscan.io, OTX, and Censys transforms remain registered unchanged. A later infrastructure-monitoring release can build on reviewed history once an evidence-backed observation model and per-provider usage budgets are implemented.

## Local validation

```bash
python3 -m py_compile app/securitytrails_history.py app/transform_hub.py
python3 make_frontend.py
python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests/test_securitytrails_history.py tests/test_censys_platform.py tests/test_infrastructure_expansion.py
python3 -m pytest -q tests
```

No Alembic migration: expected revision is still `0026 (head)`.
