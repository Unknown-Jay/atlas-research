# Atlas Research v0.34.0 — Shodan and InternetDB reviewed IP enrichment

## Scope

This release **adds two transforms** to the pre-existing server-installed **Research → Transform Hub** catalog. It does not replace the already-installed RDAP, OTX, Hunter, VirusTotal, or urlscan.io integrations, nor does it create a second enrichment interface.

- **Shodan InternetDB IP lookup** (`shodan_internetdb`): public, unauthenticated read-only indexed IPv4 observations: ports, CPEs, indexed hostnames, tags, and unverified CVE associations. Endpoint: `https://internetdb.shodan.io/{public-ip}`.
- **Shodan Host Intelligence** (`shodan_host`): keyed, read-only *minified* existing host report via `https://api.shodan.io/shodan/host/{public-ip}?key=...&minify=true`. Requires `ATLAS_SHODAN_API_KEY`, an appropriate Shodan account entitlement, and acceptance of Shodan's terms.

Both transforms accept only a selected, saved **IP Address** graph entity. They use the existing case-scoped, editor-authorized, rate-limited Transform Hub route. No domain enumeration, arbitrary user-supplied URL, background task, bulk internet scan, Shodan search, or active Shodan `/scan` request is supported.

## Provider access and configuration

InternetDB requires no API key. It is still a third-party web request and should be used only if your organization's usage and commercial license permit it. An administrator can disable either transform with `ATLAS_DISABLED_CONNECTORS=shodan_internetdb,shodan_host` (comma-separated, preserving other disabled connector IDs).

To enable the keyed host lookup, store the key in your private `.env` / deployment secret source, **never** in source code, browser JavaScript, URL links, test fixtures using real credentials, or logs:

```dotenv
ATLAS_SHODAN_API_KEY=<your-shodan-key>
```

Docker Compose must explicitly pass this key to the `web` service if Compose does not otherwise inject it. Do not add the credential to Git. Confirm the key is provisioned without printing its value:

```bash
# The catalog's shodan_host.available field should become true only when configured.
# Do not print or log ATLAS_SHODAN_API_KEY.
```

`ATLAS_ALLOW_BILLABLE_LOOKUPS` remains available for transforms that actually require billable confirmation; these new endpoints do not submit scans or execute searches and do not consume Atlas-managed scan credits. Shodan account entitlements may still restrict access. Consult the provider's terms for commercial use.

## Safe use and findings

Select an **IP Address** node and choose a new Shodan transform in Research → Transform Hub. Confirm the lookup, review the returned **Unverified** dataset and hostname candidates, and explicitly import individual candidates if justified. The report includes source URL, collection time, a bounded ports/CPE/tags/CVE summary, and a warning that the information is indexed, not live. CVE IDs may be inferred from products or banners and **are not confirmed vulnerabilities**. An observed host or hostname does not establish ownership, attribution, or identity.

The provider code restricts requests to globally routable IPv4 addresses; uses fixed HTTPS provider hosts, no redirects and bounded timeouts; validates returned JSON and IP identity; caps response size and candidate count; and never returns a real API key in a response or exception. It never persists raw Shodan JSON, modifies an investigation graph or creates alerts. Existing analyst review, case access checks, and auditable graph import paths remain unchanged.

## Test and release gates

1. Database backup, manifest verification, isolated restore drill (even though this is schema-free).
2. `git apply --check` then apply patch; `python3 make_frontend.py --check`.
3. `python3 -m pytest -q tests/test_shodan_intelligence.py`; then `python3 -m pytest -q tests`.
4. Authorization inventory; Docker rebuild; version `0.34.0`; Alembic remains at `0026`.
5. In user mode: viewer must not execute, editor can execute, cross-case entity and stale graph version rejected, no automatic node/edge creation. Check API-key missing/forbidden responses do not expose secrets. In a permitted environment, test a single authorized public-IP lookup, not real company/target scanning.
6. Stage only the intended files; commit/push and verify GitHub Actions.

Next planned release: v0.34.1 controlled SpiderFoot result imports and limited scan management, with an explicit passive/active module separation and no automatic graph writes.
