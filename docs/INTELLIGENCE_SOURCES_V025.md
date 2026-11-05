# Atlas Research v0.25 — Intelligence Sources II

This release extends **v0.24.0** with four **optional** fixed-host HTTPS providers. The Atlas backend holds credentials, not the browser. Atlas never launches active website scans, sends recovery/login probes, or creates a graph edge without review.

| Provider | Input | API used | Creds | Optional cost |
|---|---|---|---|---|
| Hunter | Exact company domain | `GET /v2/domain-search` (up to 10 records) | Hunter account key | Domain Search consumes credits; explicit opt-in |
| Twilio Lookup | E.164 phone number | `GET /v2/PhoneNumbers/{number}` | Twilio API key SID + secret | **Basic** is free; optional Line Type Intelligence is paid |
| VirusTotal | Exact domain | `GET /api/v3/domains/{domain}` | VirusTotal Community key | Public API limited; some data/uses require commercial license |
| urlscan.io | Exact domain | `GET /api/v1/search` | urlscan API key | Historical public scans only; quotas/tier dependent |

**API contracts:** [Hunter](https://hunter.io/api-documentation), [Twilio](https://www.twilio.com/docs/lookup/v2-api), [VirusTotal](https://docs.virustotal.com/reference/public-vs-premium-api), [urlscan.io](https://docs.urlscan.io/apis/urlscan-openapi/search/searchdatasource).

## Account setup — recommended order

1. **VirusTotal**: Join [VirusTotal Community](https://www.virustotal.com/), obtain your key from your [API-key page](https://www.virustotal.com/gui/my-apikey). Public API is only for permitted noncommercial/academic use, with a documented 4/minute, 500/day cap; the Atlas adapter makes one domain-report request. Do not buy Premium without confirming your intended usage needs and license.
2. **urlscan.io**: Create an account at [urlscan.io](https://urlscan.io/), open **Settings & API**, create a key. Atlas searches existing scans; it **never posts `/api/v1/scan`**. A free account may have restricted search history and quotas.
3. **Hunter**: Create an account at [hunter.io](https://hunter.io/), open **Account → API**, create a key. Hunter documents a free plan and a `test-api-key` for dummy API responses. Domain Search uses credits; do not enable paid Atlas requests until you inspect your account credit balance and billing settings.
4. **Twilio**: Create an account at [Twilio Console](https://console.twilio.com/), open **API keys & tokens**, create a Standard (or suitable Restricted) API key and save its SID and secret immediately. Basic Lookup is free but requires authentication. Line Type Intelligence is a paid package; Atlas disables it unless separately enabled and explicitly confirmed.

**No one-time fee is required to install this release.** Do not purchase a plan without confirming provider pricing, billing method, terms and research purpose. Some offerings are subscription/usage-based rather than one-time payments.

## Secure configuration

In the project root, edit your **local** `.env` (never commit it), adding only keys you have created:

```dotenv
ATLAS_HUNTER_API_KEY=
ATLAS_TWILIO_API_KEY=
ATLAS_TWILIO_API_SECRET=
ATLAS_VIRUSTOTAL_API_KEY=
ATLAS_URLSCAN_API_KEY=
ATLAS_ALLOW_BILLABLE_LOOKUPS=0
ATLAS_TWILIO_LINE_TYPE_ENABLED=0
```

For initial integration tests, keep both flags at `0`. To use your Hunter credit allowance, change `ATLAS_ALLOW_BILLABLE_LOOKUPS=1` **after checking your account credits**. Then explicitly tick the authorization checkbox for each Hunter lookup. To use Twilio's paid line-type add-on, set **both** flags to `1` and tick the checkbox for the individual request. Standard Twilio Basic Lookup never requests `Fields`.

Apply the new environment:

```bash
docker compose up --build -d
```

Only the **web** service receives these provider secrets. The worker and scheduler continue to operate without them; optional provider lookups are not automatically enqueued. Do not put your API keys into Atlas's command console or any graph notes.

## Usage

**Research → Intelligence Sources** → select provider → type exact domain or E.164 number → optionally tick credit consent → review results → approve chosen findings for graph import.

Operations Console commands:

```text
enrich hunter example.org         # opens dialog to confirm credit use
enrich twilio +358401234567      # Basic Lookup, no paid Fields
enrich virustotal example.org   # existing domain report
enrich urlscan example.org      # archive search only
```

The existing RIPEstat, GLEIF, Bluesky and Mastodon commands remain available.

## Safety and data quality

- Provider credentials remain server-side. The backend allows only hard-coded API hosts and routes and never follows HTTP redirects.
- Queries use fixed field/value syntax; there is no URL input, file upload or remote scan submission.
- Provider output is bounded to a maximum 384 KB of JSON and a small number of findings, with 12-second timeout.
- **Client consent and a server setting** are both required for Hunter credit-using searches and optional paid Twilio line-type requests.
- The per-process budgets are conservative friction, **not global financial caps**. They reset on restart and are not coordinated across multiple web workers. Configure spending/quotas on the provider side; keep one Atlas API worker until shared request accounting is implemented.
- Real phone-number subscriber ownership, social-account registration, and physical location cannot be determined from Twilio Basic validity.
- Hunter candidate email addresses may be inferred or outdated; evidence should preserve public source URLs when provided.
- VirusTotal engine detections are reputation signals, not proof of malicious operations. Only published domain reports are fetched.
- urlscan.io results are historical, indexed observations and may not represent current website infrastructure.
- Every new graph relationship still passes through the analyst review flow. No identity merging is automatic.
- A provider can log the phone number, email domain, or domain you submit. Use lawful research purposes and minimize personal-data retention.

## Scope and verification

- No database migration and no new Python dependencies.
- Unit tests simulate external providers; they do **not** verify live API access, plan entitlements or billing.
- Chromium integration test covers provider selection, explicit paid confirmation, approval, persistence, and console dispatch.
- PostgreSQL/Docker tests must still run on your Mac and in GitHub Actions.
