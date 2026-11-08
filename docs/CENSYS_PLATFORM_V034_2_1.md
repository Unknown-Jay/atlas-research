# Atlas Research v0.34.2.1 — Censys Platform API

## Scope and existing capabilities

Two server-installed, **read-only Censys Platform v3** transforms extend the existing **Research → Transform Hub**. They do not replace RDAP, RIPEstat routing, RIPEstat RPKI validation, crt.sh CT subdomain/issuance, Shodan/InternetDB, SpiderFoot, OTX, VirusTotal or urlscan.io. No new endpoint, migration, database schema, background task, scan execution, or graph write is introduced.

- **Censys Platform Host Intelligence** (`censys_host`), for a saved **IP Address** entity (public IPv4/IPv6). One lookup of `GET https://api.platform.censys.io/v3/global/asset/host/{IP}`; produces bounded, unverified Dataset observations for the host and indexed services, concrete reported DNS-name candidates, and TLS SHA-256 certificate fingerprint Dataset candidates. Observations are not current live scans, vulnerability confirmation, or ownership attribution.
- **Censys Platform Certificate Lookup** (`censys_certificate`), for a saved **Dataset** entity whose label is an **exact 64-hex-character SHA-256 certificate fingerprint**. One lookup of `GET https://api.platform.censys.io/v3/global/asset/certificate/{SHA256}`; produces an unverified certificate summary plus explicitly named, syntactically valid, non-wildcard Domain candidates. An indexed certificate name does not prove that a hostname resolves or belongs to a particular entity.

**Important:** Neither new transform can look up a domain by itself. Host lookup is keyed by public IP, certificate lookup by certificate SHA-256. Atlas's existing certificate transparency lookups support domains. Domain-wide Censys search, host history, web-property search and live rescans are *not* part of this release.

## Authentication, credits and billing controls

The API uses a **Censys Platform Personal Access Token (PAT)** sent only from the Atlas backend using an HTTPS `Authorization: Bearer` header. Legacy Censys Search API ID/secret pairs are not compatible. Generate a PAT at https://platform.censys.io/ → user icon → **API Access**. The official references are https://docs.censys.com/reference/get-started and https://docs.censys.com/reference/v3-globaldata-asset-host.

The Free Censys tier permits direct host/certificate lookup with a PAT, but API lookups **consume Censys credits**. For organizations on a paid tier, an optional `X-Organization-ID` header ensures the request uses the intended organization's entitlements; omitting it may use the user's **Free credit wallet**. Censys account tiers, rate limits and credit rules can change; check the Censys dashboard first.

Configuration in private project `.env` (NOT committed):

```dotenv
ATLAS_CENSYS_API_TOKEN=YOUR_CENSYS_PERSONAL_ACCESS_TOKEN
# Optional for Censys Starter/Search/Core; leave empty for Free accounts.
ATLAS_CENSYS_ORGANIZATION_ID=
# Atlas's existing administrator-controlled global billable provider switch.
ATLAS_ALLOW_BILLABLE_LOOKUPS=1
```

Use the provided **`compose.censys.yaml`** overlay to forward these variables into the *web* service. This avoids modifying existing `compose.yaml` or the Shodan/SpiderFoot setup. Important: setting `ATLAS_ALLOW_BILLABLE_LOOKUPS=1` also enables **other configured billable Atlas providers**, subject to each individual analyst's paid-action confirmation. Leave it `0` if no credit-bearing calls should be possible. Each Censys lookup requires **both** the global administrator switch and the analyst's **Allow paid/billable** confirmation in the Transform Hub. Atlas issues **at most one Censys request per execution**, with no retry. The billing controls do not enforce or guarantee account-level Censys credit caps; configure those with Censys.

Example start without optional SpiderFoot service:

```bash
docker compose -f compose.yaml -f compose.censys.yaml up --build -d --force-recreate web worker scheduler
```

With previously installed SpiderFoot overlay, if used:

```bash
docker compose -f compose.yaml -f compose.spiderfoot.yaml -f compose.censys.yaml --profile spiderfoot up --build -d --force-recreate web worker scheduler spiderfoot
```

Never print the full container environment or run `docker compose config` without `--quiet` when the token is present, because interpolated secrets may appear in output. Do not put the token in your frontend or source code. Rotating the token requires recreating `web` with the Censys overlay.

## Safety and evidence contract

- The only destinations are the fixed HTTPS Censys Platform **host** and **certificate** asset endpoints. All lookup IDs are validated and derived from authenticated, saved Atlas entity labels. No user-supplied URLs, client-specified API commands, redirect following, external proxy inheritance, retries, network scans or active targeting.
- Reject private, loopback, reserved/non-global IPs, invalid SHA-256 fingerprints, malformed optional organization IDs, mismatched upstream identity and malformed JSON. Upstream errors are sanitized to avoid leaking PATs.
- Bound the decompressed response body to **2 MB**, host services to 12, hostnames to 6, host TLS fingerprints to 4 and certificate names to 10. The Transform Hub further limits imported candidates to 25.
- Each finding retains a source URL, external ID, citation and observation context and is marked **Unverified**. An analyst must review and explicitly import a candidate; importing does not automatically establish ownership or attribution. Existing case authorization, project version checks and review workflow remain unchanged.
- HTTP 404 may mean not indexed **or** inaccessible due to entitlement. Report this ambiguity rather than claiming a confirmed absence of an asset. HTTP 429/503 are surfaced without retries. Results are best-effort snapshots of Censys's index.

## First-run acceptance

1. Complete Atlas's database backup, SHA-256 verification and isolated drill **before** applying this release. Check `git apply --check` and confirm pre-migration head remains **0026**.
2. `python3 make_frontend.py`, then `python3 make_frontend.py --check`. Run `python3 -m scripts.authorization_inventory`, `python3 -m pytest -q tests/test_censys_platform.py` and the full `python3 -m pytest -q tests` suite.
3. Deploy the **web** container with `-f compose.censys.yaml` (the token is not automatically present merely because it is stored in `.env`). Run `docker compose ... exec -T web python -c 'from app.version import VERSION; print(VERSION)'` and verify version `0.34.2.1`.
4. In **Research → Transform Hub**, select a saved public IP entity. Confirm **Censys Platform Host Intelligence** appears and requires the paid-action acknowledgment. With a valid PAT, make **one explicitly authorized lookup**. Verify that results are unverified, source-linked and do not alter the graph without analyst action.
5. For the certificate transform, save an exact 64-hex SHA-256 certificate fingerprint as a **Dataset** node. Run **Censys Platform Certificate Lookup** with explicit paid confirmation; verify only listed concrete names are emitted.
6. Confirm existing CT, RIPEstat, RPKI, Shodan and SpiderFoot providers are still present. Verify enabled/disabled state and billing control. Check browser login, user access and Transform Hub flows, then commit only release files and generated HTML.

## Future expansion

v0.34.2.2: optional SecurityTrails historical DNS. Future Censys work may include paid-tier host history, explicit port-bound web-property lookups, broader search, diffing and monitoring — only with independent budget/permission controls. Do not infer infrastructure ownership merely from shared DNS, IP, certificates, ASN or cloud hosting.
