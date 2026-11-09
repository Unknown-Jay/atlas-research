# Atlas Research v0.34.4 — Corporate & Compliance Intelligence

## Scope

This is a **read-only Transform Hub enhancement** for an existing saved `Organization` entity. The pre-existing **GLEIF legal-entity search** is retained and is **not duplicated**. It adds two optional independently confirmed, one-request transforms:

| Transform ID | Provider | Input | Output | Required credential |
| --- | --- | --- | --- | --- |
| `opencorporates_company_search` | OpenCorporates | Organization legal name | Reviewable Organization *registry candidates*, with jurisdiction, registration number, provider status, incorporation date, and registry source URL | `ATLAS_OPENCORPORATES_API_TOKEN` |
| `opensanctions_company_screen` | OpenSanctions | Organization name | Reviewable **Dataset** records representing sanctions-topic *potential company matches*, with provider score, topics, dataset IDs, and source URLs | `ATLAS_OPENSANCTIONS_API_KEY` |

These are candidates for **analyst review**: they do **not** automatically establish a corporate identity, beneficial ownership, control, legal status, or any wrongdoing. An OpenSanctions score is a model similarity score, **not a probability of guilt**. An empty screen is **not sanctions clearance**. For compliance decisions, verify the current primary sanctions authority record (EU, OFAC, UK, etc.) and relevant entity identifiers. These transforms exclude `Person` entities and do not implement PEP screening.

## Provider contracts and billing

- OpenCorporates: one HTTPS `GET https://api.opencorporates.com/v0.4/companies/search` with `q`, `order=score`, `per_page=8`, and the API token **only** in `X-API-TOKEN` header (never the URL). Its name search is intentionally permissive. Atlas displays up to eight distinct candidates with fixed-format registry URLs. Review company number and jurisdiction before import. API licensing depends on your account and intended use; account quotas vary. [Official authentication docs](https://knowledge.opencorporates.com/knowledge-base/api-authentication-authorisation/) · [Search API](https://api.opencorporates.com/documentation/API-Reference)
- OpenSanctions: one HTTPS `POST https://api.opensanctions.org/match/default?topics=sanction&limit=5` with `Authorization: ApiKey ...` header and a *Company* name query in the request **body**. It uses the sanctions topic only (not general PEP/criminal/political records) and returns at most five provider candidate records. OpenSanctions offers free keys for qualifying public-interest work, but commercial API calls use prepaid credits and licensing; check whether auto-recharge is enabled. [Matching docs](https://www.opensanctions.org/docs/api/matching/) · [Licensing](https://www.opensanctions.org/docs/api/)
- Both transforms have `cost='billable'`, **even if your personal API keys are free-tier**. They require `ATLAS_ALLOW_BILLABLE_LOOKUPS=1` **and** explicit `allowPaid` confirmation from an authorized case editor on each lookup. No request is made if the key or consent is missing. This setting is global: other configured billable Atlas adapters become eligible for individually confirmed lookups too.
- With v0.34.2.3's database migration **0027** installed, setting `ATLAS_PROVIDER_USAGE_ENABLED=1` and e.g. appending `opencorporates=3,opensanctions=2` to `ATLAS_PROVIDER_DAILY_LIMITS` enforces an atomic UTC daily operation-attempt limit across Atlas workers. **Do not replace the existing limits list**. Limits are *not* vendor credit or financial balances, and are no guarantee against charges. No automatic retries, bulk screening, or pagination occur.

## Security, privacy and review

- No browser-supplied URLs, API keys, network destinations, arbitrary country scopes or code execution. HTTPS hosts are fixed and no redirects are followed. `trust_env=False` avoids proxy/environment surprises.
- Responses are streamed and strictly bounded at 600 KB; timeouts and provider errors return generic status without exposing credentials or bodies. Provider-source URLs are constructed using validated safe identifiers rather than trusting returned URLs.
- OpenSanctions sends the selected saved **organization name** off-site for screening; analyst consent is required, and the provider may have its own data processing terms. Don't submit confidential or personal subjects through this company-only transform.
- No automatic import, person screening, proactive monitoring, new graph relationships, schema changes, or migration. Existing case grants, CSRF, provider quota ledger, audit, and explicit evidence-import workflows remain in control.
- Atlas does not independently confirm whether any provider record is current; first-page results and name-only matching have coverage/identity limitations.

## Deployment

Add the two optional variables to your private `.env` (omit those for which you have no authorized key):

```dotenv
ATLAS_OPENCORPORATES_API_TOKEN=
ATLAS_OPENSANCTIONS_API_KEY=
ATLAS_ALLOW_BILLABLE_LOOKUPS=1
```

Apply `compose.corporate_compliance.yaml` alongside your existing Censys, SecurityTrails, provider-usage and threat-intelligence overlays. Remember that `docker compose config` without `--quiet` may print resolved secret values.

No new database migration: PostgreSQL remains at `0027 (head)`. Rebuild the generated frontend after applying the patch (`python3 make_frontend.py`) because `app/version.py` changes.

## Verification

```bash
python3 -m pytest -q tests/test_corporate_compliance_v0344.py
python3 -m pytest -q tests
python3 make_frontend.py --check
```

In **Research → Transform Hub**, choose a saved `Organization`. With credentials and both paid-lookups switches enabled, select a provider transform and confirm the request; examine resulting **Unverified** candidates and sources. Check existing `gleif`, RDAP, RIPEstat, VirusTotal, Censys, Shodan, SpiderFoot and SecurityTrails transforms still appear.
