# Atlas v0.24 — Intelligence Sources I

This is a **passive, local-first, evidence-first** source expansion built on v0.23.2. No database migration, payment, API key, new runtime Python dependency, or new Docker service is required. Requests are made to public HTTPS endpoints by the Atlas backend, not directly by the browser.

## Providers and usage

| Adapter | Input | Source | Output to analyst review | Credentials | Limitations |
|---|---|---|---|---|---|
| RIPEstat | Public routable IP such as `8.8.8.8`, or ASN such as `AS3333` | RIPE NCC Data API (`network-info`, `as-overview`, `announced-prefixes`) | BGP announcing ASN, routed prefix and registry-holder-name observations | None for these public endpoints | Snapshots of routing data, not domain ownership, physical location or threat attribution. |
| GLEIF | Legal organization name | GLEIF LEI Data API | Candidate LEI record with stable identifier and record URL | None for public record search | Similar names are ambiguous; inspect identifier, legal jurisdiction and registry dates before linking. |
| Bluesky | Exact handle `example.bsky.social` | Public AppView `app.bsky.actor.getProfile` | Public profile URL with stable DID | None for public profile reads | Handle is mutable, DID is an account identifier and does not authenticate a real-world person. |
| Mastodon | Exact `user@instance`, with instance in fixed allowlist | Public `/api/v2/search?type=accounts` | Matching *local* public account URL and instance-local account ID | None where the selected server permits anonymous account search | Initial supported hosts: `mastodon.social`, `mastodon.online`, `hachyderm.io`. Other instances not queried. Profile visibility and search policy vary. |

No payments or registrations are needed for v0.24's default integrations. Public API access can be rate limited, restricted, or change over time; no unlimited-use promise is made. **Don't purchase any subscriptions for this version.** If/when we add paid Hunter/Twilio/VirusTotal integrations later, compare access tiers and free quotas before buying; fees may be recurring or usage-based rather than one-time.

## Operating the interface

Navigate to **Research → Intelligence Sources**. Choose a provider and enter one exact value. If an appropriate source node doesn't already exist, submitting explicitly creates an *analyst-entered lead* to attach the research to; that lead is not independently verified. Atlas requests the public data through its authenticated backend and displays reviewable source-attributed candidate nodes.

Approve only the findings that are justified. The existing transform review screen imports the chosen nodes/edges and then saves through Atlas's normal graph persistence. Results marked `Unverified` remain unverified after import. The server **does not auto-merge identities, and no transform directly writes to the graph**.

In the entity inspector, compatible nodes offer **Enrich** shortcuts. The Operations Console supports:

```text
enrich open
enrich ripestat 8.8.8.8
enrich ripestat AS3333
enrich gleif Example Corporation
enrich bluesky example.bsky.social
enrich mastodon example@mastodon.social
```

Use quotes in console input if the organization name contains special spacing or otherwise ambiguous syntax.

## Data model and evidence quality

Atlas's v0.23.2 graph schema does not have dedicated `ASN`, `IP Prefix`, or `LEI Record` entity types. To preserve compatibility, IP-prefix and ASN **routing records** are represented by `Dataset` nodes with stable `externalId` values; registry-holder names are represented as `Organization` nodes. Legal entity candidates use `Organization`, and public account URLs use `Website` nodes attached to `Username` leads.

- RIPEstat observations are `Documented` *as published source observations*; they do not establish ownership or threat attribution.
- GLEIF legal-entity name candidates are imported `Unverified` until the analyst reconciles legal identifiers.
- Bluesky and Mastodon account associations are `Unverified` for attribution; an exact public account record is not proof of account ownership by a named person.
- Source URL, citation, provider, and observation time travel into each imported relationship. User-entered source nodes are explicitly marked as leads.
- These are **third-party queries**. Query identifiers may be logged by the provider. Do not submit private or sensitive identifiers without an appropriate lawful purpose and permissions.

## Security and provider controls

The providers are fixed server-side. Arbitrary URLs, redirects, localhost/private IPs for RIPEstat, arbitrary Mastodon instance addresses, login recovery and private profile scraping are not supported. Responses are size-limited, time-bounded and parsed as JSON. Server-wide, the existing `rate_limit` is applied to `/api/transforms/intelligence`; external-provider-specific limits still apply.

To disable a provider, set the following locally in `.env` (this list is an example) and recreate the containers:

```dotenv
ATLAS_DISABLED_CONNECTORS=gleif,mastodon
```

Then:

```bash
docker compose up --build -d
```

Do not commit `.env` or other credentials to GitHub. A provider listed as disabled is rejected at the API endpoint even if someone bypasses the frontend selector.

## Verification

```bash
source .venv/bin/activate
python make_frontend.py --check
python -m pytest -q tests
# Optional, requires Playwright + Chromium:
python tests/browser_intelligence_sources_smoke.py
```

The mocked-response tests exercise validation, result parsing, API routing, review/import, persistence and Operations Console behavior **without live external queries**. Real provider availability and Docker/PostgreSQL deployment still need verification in your local environment. Keep the project private; Atlas remains a single-operator application, not an internet-hardened multi-user service.

## Official references

- RIPEstat Data API: https://stat.ripe.net/docs/data-api/ripestat-data-api
- RIPEstat Network Info: https://stat.ripe.net/docs/data-api/api-endpoints/network-info.html
- RIPEstat AS Overview: https://stat.ripe.net/docs/data-api/api-endpoints/as-overview
- GLEIF API: https://www.gleif.org/en/lei-data/gleif-api/
- Bluesky public profile endpoint: https://bsky.network/docs/bluesky-api/profiles/
- Mastodon search endpoint: https://docs.joinmastodon.org/methods/search/
