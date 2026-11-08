# Atlas Research v0.34.2 — Certificate Issuance & RPKI Context

## Existing sources retained

Atlas **already has** RIPEstat (`ripestat` in the reviewed Transform Hub; earlier Intelligence Sources implementation and Domain → IP → ASN / Threat workflow), RDAP and Certificate Transparency subdomain lookups (`CT subdomains`, `/api/transforms/ct`). These are **not replaced**. Shodan/InternetDB, SpiderFoot, OTX, VirusTotal, Hunter and urlscan.io are unchanged.

## What is new

Two additional, server-installed transforms appear in **Research → Transform Hub** for a selected saved investigation entity:

- `ct_issuance_context` / **CT certificate issuance context**, input **Domain**: read-only indexed crt.sh certificate records with bounded certificate IDs, issuer names, recorded validity periods, and in-scope SAN/CN hostnames. Returned Dataset records are specifically certificate *listing* observations. Domain names only appear as `Unverified` candidate entities when explicitly named on matching certificate records. A wildcard identity is not treated as a concrete hostname. Max 8 certificate observations + 15 hostname candidates. This **adds certificate metadata** beyond the existing CT subdomain action.
- `rpki_origin_validation` / **RIPEstat RPKI origin validation**, input **IP Address**: first retrieves the observed containing prefix and limited origin ASNs from RIPEstat `network-info`, then checks each against `rpki-validation`. Max 3 origin ASNs and 4 public requests. Returns `Unverified` Dataset candidates with source links, the observed prefix, ASN and the RPKI state (`valid`, `invalid_asn`, `invalid_length`, `unknown`). This **adds RPKI origin authorization** rather than duplicating the existing general RIPEstat routing transform.

Both use the existing case access, editor role, graph version, rate limiting, manual review and import contract provided by `app/transform_hub.py` and its API. No direct database access, background scheduling, scan execution, state changes, or auto-generated graph nodes/edges happen in the provider adapters. Their graph relationship text describes *observed listing* and *observed route-origin validation*, not ownership or attribution.

## Operational and interpretive cautions

- crt.sh's `output=json` query is a **best-effort public search interface**, not a guaranteed production API. Large or slow searches may time out or exceed the safe response limit; a failure should be reported, not interpreted as an absence of certificates. Do not poll it at high frequency. See https://crt.sh/ and CT background https://certificate.transparency.dev/.
- RIPEstat endpoints: https://stat.ripe.net/docs/data-api/api-endpoints/network-info and https://stat.ripe.net/docs/data-api/api-endpoints/rpki-validation. Follow its terms, concurrency guidance, and commercial-use conditions. The adapter sets `sourceapp=atlas-research`.
- CT name appearance doesn't prove that a host resolves, is currently deployed, or shares ownership. The issuer name identifies a CA, not the organization controlling the domain. A certificate's listed dates do not establish its current validity or revocation status.
- RPKI `unknown` means no covering authorization was observed, **not** that the route is malicious. `invalid_asn`/`invalid_length` warrants investigation, **not** a proven hijack. Observation timestamps, source links, and exact resource identities must be retained.
- Requests use fixed HTTPS destinations, disable redirects and environment proxy inheritance, set timeouts, cap decompressed response data, validate domain/public IP inputs and bound output candidate counts. No API keys are needed. Disable individually via e.g. `ATLAS_DISABLED_CONNECTORS=ct_issuance_context,rpki_origin_validation`; keep any existing disabled connectors in that comma-separated setting.

## Deployment & tests

No Alembic migration. Expected app `VERSION == 0.34.2`; database `0026 (head)`.

1. Back up/verify/isolated restore drill with `scripts.backup_restore` before patching.
2. `git apply --check` before `git apply`. If `app/transform_hub.py` differs, do not use a force apply; request a compatibility patch against the live source.
3. `python3 make_frontend.py` (version changes the generated HTML), `python3 make_frontend.py --check`.
4. `python3 -m scripts.authorization_inventory`, `python3 -m pytest -q tests/test_infrastructure_expansion.py`, then `python3 -m pytest -q tests`.
5. Rebuild `web worker scheduler`, check version and Alembic; browser smoke tests and an authorized saved-domain/saved-public-IP review.
6. Verify no graph changes before explicitly importing approved candidates; check previous RIPEstat, Shodan, SpiderFoot, RDAP and CT actions remain visible. Stage and commit only version, module, registry, docs, test and generated HTML.

## Planned follow-ups

v0.34.2.1: optional Censys Platform API enrichment using configured credentials; v0.34.2.2: optional SecurityTrails passive historical DNS; v0.34.2.3: monitored infrastructure-change history with explicit policy and rate budgets. No automatic active target scanning or cross-provider ownership inference.
