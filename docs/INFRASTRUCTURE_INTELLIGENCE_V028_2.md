# Atlas Research v0.28.2 — Public infrastructure intelligence

This release adds read-only infrastructure enrichment to the existing **Research → Intelligence Sources** dialog and Operations Console. It requires no database migration and introduces no new Python runtime dependency.

## What is included

| Provider | Input | Returns | Credentials |
|---|---|---|---|
| AlienVault OTX | Public IPv4, IPv6, or DNS domain | Community pulse count; up to five cited pulse references | Free OTX API key |
| AbuseIPDB API v2 | Public IPv4 or IPv6 | Community report count (past 90 days), confidence score, observed network provider | Free AbuseIPDB API key |
| RDAP (expanded) | DNS domain | Existing registrar/nameserver findings plus public registry event dates and statuses | No key |

All results are **research observations**, not assertions of maliciousness, attribution or identity. A pulse mention does not establish a verified compromise. Shared IP hosting and AbuseIPDB's ISP metadata do not identify an operator or prove common control. A domain's registrar is not its registrant. Only explicitly approved findings become graph relationships, marked **Unverified** where applicable. Metadata such as an abuse score remains in the review panel and is not automatically converted into a graph edge.

## Register and configure keys

1. **OTX:** Register at https://otx.alienvault.com/; retrieve the OTX DirectConnect API key from the account's API Integration page (documentation: https://otx.alienvault.com/api).
2. **AbuseIPDB:** Register for the free plan at https://www.abuseipdb.com/register, then obtain the API key from Account → API Settings (documentation: https://docs.abuseipdb.com/).
3. Add the keys to your existing private `.env` (not `.env.example`):

   ```dotenv
   ATLAS_OTX_API_KEY=your_private_otx_key
   ATLAS_ABUSEIPDB_API_KEY=your_private_abuseipdb_key
   ```

4. Run `docker compose up --build -d` from the repository root. The `web` service reads those values at startup; they are not sent to the browser. Confirm availability in **Research → Intelligence Sources**.

Neither key is required to start Atlas; the corresponding provider remains disabled until configured. Neither provider needs the `ATLAS_ALLOW_BILLABLE_LOOKUPS` toggle: only read-only/free-tier endpoints are used. Atlas does **not** submit reports to AbuseIPDB, initiate OTX pulse updates, upload files, trigger URL scans, or scan ports.

## Usage

In the interface, choose **Research → Intelligence Sources**, select OTX, AbuseIPDB or RDAP, enter one exact public address or domain, and review the returned source data. From the command center:

```text
enrich rdap example.org
enrich otx example.org
enrich otx 8.8.8.8
enrich abuseipdb 8.8.8.8
```

For key-based sources, console commands open the credential-aware dialog rather than issuing a request when the provider is not configured. To disable providers on a particular Atlas instance, set `ATLAS_DISABLED_CONNECTORS=otx,abuseipdb` (or `infrastructure_intel` to disable all three). API tokens are server environment variables; do not paste them into Atlas's browser console or send them to other people.

The provider results are intentionally bounded: one exact HTTPS request, redirects disabled, fixed provider URLs, no client-supplied arbitrary URL, 12-second timeout, 256 KB maximum JSON response, and a local in-process budget of 60 OTX lookups/hour and 100 AbuseIPDB checks/day. **These budgets are per-process**, not shared across replicated services; upstream provider quotas remain authoritative. This is a cautious operating limit below the free AbuseIPDB individual allowance, not a guarantee of unlimited access.

Network requests expose queried indicators to the configured provider; use only approved public IPs/domains and follow your organization's privacy and data governance rules.

## Troubleshooting

- **Provider disabled / missing credentials:** add the correct key to `.env`, then rebuild/restart `web`.
- **HTTP 429:** provider quota or Atlas's conservative local budget reached. Do not repeatedly retry.
- **HTTP 503:** the provider rejected authentication or the key is missing.
- **HTTP 502:** provider error, unexpected content or connection failure. This is not evidence that an indicator is safe or malicious.
- **No findings but provider metadata shown:** this is valid. For instance, a score of 0 is not proof of safety. A valid RDAP record may not expose nameservers or registrar names.

## Release verification

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_infrastructure_intel_smoke.py
git diff --check
docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8000/api/ready
```

The browser smoke uses a disposable SQLite database and mocked provider responses; it makes **no live provider calls**. For local browser verification, confirm the menus, statuses, and review/import workflow, then optionally make one real lookup against each provider using your own keys. Verify Hub & Bridge and Spacetime are unaffected. Commit and push only after these checks pass.

Useful provider references: https://docs.abuseipdb.com/ and https://otx.alienvault.com/api; ICANN RDAP guidance: https://www.icann.org/en/contracted-parties/registry-operators/registration-data-access-protocol/information-for-rdap-users-31-08-2018-en .
