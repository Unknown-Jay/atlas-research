# Atlas Research v0.34.2.3 — Infrastructure Monitoring & Provider Usage Controls

## Scope

Extends the existing **Monitoring** screen, persisted monitor-check history, alerts,
review workflow, citations, monitoring policies and immutable digests. The existing
`dns-a`, `dns-mx`, `dns-ns`, GitHub and GitLab monitors are unchanged. There is **no
new scheduler or automatic graph promotion**.

Three new passive monitor kinds are available for *saved* Atlas entities:

| Monitor kind | Entity | Snapshot / meaning |
| --- | --- | --- |
| `dns-aaaa` | Domain | Public DNS AAAA (IPv6) records; same DNS provider and delta semantics as existing A/MX/NS monitors |
| `ct-issuance` | Domain | New certificate IDs observed in capped crt.sh issuance search; records remain cumulative so disappearance from a rolling search does not imply revocation |
| `rpki-origin` | Public IP Address | RIPEstat's current observed prefix/origin ASN RPKI state (`valid`, `invalid_asn`, `invalid_length`, `unknown`) |

CT and RPKI require an interval of **at least six hours** (360 minutes),
configurable to 7 days. Their input validators reject arbitrary URLs and private
IP addresses. CT results use a *cumulative* ID set capped at 250 per monitor; on
cap exhaustion the monitor records a failed check, preserves its baseline and
requires analyst review. A CT observation is **not** proof of deployment or
ownership. RPKI `invalid_*` and `unknown` states are **not** evidence of
malicious intent or a confirmed routing hijack. Both are subject to provider
coverage and data freshness.

Existing first-check baselines, retries/backoff, authenticated ownership, alert
triage and independent verification remain intact. Failed provider checks do not
erase the last successful baseline.

## Provider request-attempt accounting

A new table, `provider_usage_days`, records **attempted operations** per provider
and UTC calendar day, across all cases and worker processes. This is a global
limit, not a per-case limit. SQL conditional updates enforce configured ceilings
atomically under concurrent requests.

**Not billed credits:** One operation may cause more than one vendor HTTP call
(e.g., an RPKI lookup retrieves network information then multiple origin
validations), and providers differ in how they charge. Even failed operations are
counted conservatively, because a provider may already have consumed a credit.
Atlas does not read vendor credit balances, invoice totals, or payments. Do not
interpret a counter as a financial limit or a guarantee against charges.

By default **accounting is off** for backwards compatibility. Enable the guard
after applying migration **0027** by setting either:

```dotenv
ATLAS_PROVIDER_USAGE_ENABLED=1
ATLAS_PROVIDER_DAILY_LIMITS=censys=3,securitytrails=2,shodan_host=10,crtsh=12,ripestat=12,dns=24,virustotal=20,urlscan=20,hunter=10
```

Or enable the optional `compose.provider_usage.yaml` overlay, which forwards
these variables to `web`, `worker` and `scheduler` with the illustrative defaults
above. **Review the numbers before deployment**; they are conservative local
attempt caps, not published allowances from any provider.

- `provider=0` disables new operations for that provider.
- Providers not listed are *counted but not capped* when accounting is enabled.
- A provider limit is **global across all Atlas users and cases**, reset at UTC midnight.
- Oversubscribed operations are rejected **before** the provider is contacted
  (`HTTP 429` in Transform Hub; failed monitoring check with preserved baseline).
- Invalid limit configuration refuses requests (`HTTP 503`).
- If the accounting table is unavailable with accounting enabled, provider
  operations fail closed; run Alembic migration `0027` first.
- All new Monitor kind requests and Transform Hub operations are guarded when
  enabled. Other **legacy direct enrichment endpoints** may not go through this
  shared ledger; continue to use their existing restrictions and vendor limits.

The authenticated `GET /api/transforms/hub` catalog returns `usage` with daily
attempts, configured limits and remaining allowances (no credentials or case
identifiers). The existing **Monitoring → Monitors** panel displays this summary.
The release does not add an interface for editing deployment secrets or budgets.

## Explicitly out of scope

No billable/background SecurityTrails or Censys monitoring; no HTTP-based
continuous scanning; no new ownership inference, threat scoring, automated graph
writes, or billing integrations. Historical DNS remains an explicitly confirmed
Transform Hub operation, not an unattended paid subscription.

## Release safety

Alembic revision **0027**, following `0026`. Back up, verify, and perform the
isolated restore drill before applying. No destructive downgrade; it deletes
local accounting history. Run `python3 make_frontend.py` after applying and
stage the generated `app/static/index.html`. Verify the Docker image migration,
then enable the usage overlay. User sessions, existing monitoring policies,
alert reviews, graph approvals and report editions must remain unchanged.
