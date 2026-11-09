# Atlas Research v0.34.3 — Threat Intelligence Enhancement

## Purpose and scope

This release **extends** existing OTX, VirusTotal and urlscan.io integrations and adds one new **GreyNoise Community** transform. It does **not** replace existing transforms, create a second enrichment panel, submit files or URLs for scanning, or change evidence/graph records automatically.

Select an existing saved `IP Address` or `Domain` node under **Research → Transform Hub**. A case editor can run one transform at a time. The existing Hub normalizes at most 25 findings, enforces provider availability and project access, returns **Unverified** observations, and requires analyst review before graph import. All four new transforms produce at most 12 review candidates and have fixed, vetted read-only HTTPS endpoints.

| Transform ID | Saved input | Data returned | Credential |
| --- | --- | --- | --- |
| `greynoise_community` | Public IPv4 | Community RIOT / noise flag, classification, provider last-seen, source URL | No key; optional `ATLAS_GREYNOISE_API_KEY` |
| `virustotal_ip_certificates` | Public IPv4 | Historical indexed TLS certificate SHA-256 fingerprints and first-seen context; first ten results only | Existing `ATLAS_VIRUSTOTAL_API_KEY` |
| `otx_pulse_chronology` | Public IPv4 | Up to 12 community pulse references and modified timestamps from the existing indicator general record | Existing `ATLAS_OTX_API_KEY` |
| `urlscan_scan_timeline` | Domain | Up to 10 archived public scan identifiers and timestamps for **exact** domain results | Existing `ATLAS_URLSCAN_API_KEY` |

**Data interpretation:** GreyNoise `noise` means observed internet scanning from an address (not that it attacked a case target); `riot` represents a known benign-service dataset. Community `malicious` is a vendor classification, not independently established behavior. VirusTotal historical associations cannot demonstrate current TLS configuration, common control or compromise. OTX pulses are community intelligence references and may contain errors. A urlscan.io archive record shows an earlier indexed scan, not what a website looks like now.

## Billing and request controls

- All four transforms use Hub classifications `public` or `keyed`, **not** `billable`. Existing Atlas global billable opt-in remains unchanged for Censys and SecurityTrails; toggling it is **not** necessary for these new transforms.
- Each use is a separate operator action making **one provider GET**, with no automatic pagination, scans, retries, or requests to provider-supplied URLs. API quota or entitlement limits may still apply.
- With migration `0027` deployed and `ATLAS_PROVIDER_USAGE_ENABLED=1`, the existing global atomic ledger records an attempted operation **before** the network request. The provider names used for limits are `greynoise`, `virustotal`, `otx`, and `urlscan`. New code does not add new tables.
- Configure per-day **Atlas attempt caps** in the existing `ATLAS_PROVIDER_DAILY_LIMITS` list, for example add `greynoise=5,otx=10` **without discarding your existing provider limits**. These counts are not vendor-reported credits or billing balances. GreyNoise Community free usage also has a **weekly** allowance which Atlas's UTC daily ledger does not directly enforce. Choose a conservative daily setting and check provider-side usage.
- An API key does not automatically provide commercial usage rights or license entitlement. Respect VirusTotal public API restrictions, provider ToS, and your organizational policy.

## Configuration

No new secret is needed for unauthenticated GreyNoise Community requests. The existing VirusTotal, OTX and urlscan.io API keys must already be available in the Atlas web container for their enhanced transforms. Optional `compose.threat_intelligence.yaml` forwards `ATLAS_GREYNOISE_API_KEY` to the **web** service from private `.env`; if omitted, the API is called without a key. Do not commit `.env` or credentials.

The four IDs appear in the existing Transform Hub catalog; no new frontend page or second menu is introduced. The generated `app/static/index.html` must still be regenerated after the version bump.

## Security and reliability invariants

- Strict input validation: no private/special-use IPv4, browser URL, IPv6, local hostname, query string or arbitrary provider route.
- `httpx` uses a timeout, `follow_redirects=False`, `trust_env=False`, HTTPS fixed hosts, bounded **750 KB** response reads, and generic provider errors. API keys appear **only in headers**.
- Provider payloads are checked for target consistency, record type and bounded identifiers; results outside the saved domain/IP are rejected or ignored. Response bodies are never reflected into API exceptions.
- No active scans, file/URL submissions, graph updates, new database migration, or automatic threat attribution. Existing permissions, audit, review and evidence processes remain unchanged.
- A 404/no result is an absence of indexed evidence, not a benign verdict. An expired or exhausted key will cause an explicit error.

## API references

- GreyNoise Community: https://docs.greynoise.io/reference/getcommunityip
- VirusTotal IP historical SSL certificates: https://docs.virustotal.com/reference/ip-object-historical-ssl-certificates
- OTX Python SDK and public indicator records: https://github.com/AlienVault-OTX/OTX-Python-SDK
- urlscan.io search instructions: https://docs.urlscan.io/pages/search-general

## Acceptance checklist

1. Complete verified backup + isolated restore drill, apply patch with `git apply --check`, and regenerate static frontend.
2. Run `tests/test_threat_intelligence_v0343.py`, adjacent provider tests, authorization inventory and `python3 -m pytest -q tests`.
3. Deploy the web, worker and scheduler services, checking `VERSION=0.34.3` and Alembic `0027 (head)`.
4. In Transform Hub, ensure all four new transforms appear and original `otx`, `virustotal`, `urlscan`, RIPEstat, Censys, SpiderFoot and SecurityTrails entries remain.
5. Try one authorized GreyNoise public IPv4 lookup; inspect its provenance and no-graph-write behavior. Use paid/keyed provider tests only if entitlement and quota allow.
6. Verify existing provider daily caps count the attempted new lookups when enabled. Commit only release files; push; confirm GitHub Actions.
