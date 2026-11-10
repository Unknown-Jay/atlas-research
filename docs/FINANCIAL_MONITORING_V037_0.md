# Atlas v0.37.0 · Financial monitoring and change detection

Create monitors from **Monitoring → Research monitors → Monitors**. The target is the exact label of a saved investigation entity. Atlas pauses the monitor if that entity is removed, renamed, or changes type.

| Monitor | Saved entity | Observations |
| --- | --- | --- |
| Bitcoin confirmed address state | Dataset labeled `BTC <mainnet-address>` | Confirmed balance in satoshis and confirmed transaction count. Changes may include chain reorganizations. |
| GLEIF reported parent observations | Organization labeled `LEI: <verified LEI>` | Reported direct and ultimate accounting-consolidation parents, record IDs, dates, statuses, and coverage. Missing coverage does not establish a change in ownership. |
| OpenSanctions candidate designations | Dataset imported from company screening with its original candidate label | Newly observed or amended candidate designation records. Earlier observations are retained when absent from the bounded response. Verify current status and identity with the issuing authority. |

The first successful check establishes the baseline without an alert. Subsequent changes appear as reviewable in-app notifications. Failed requests retain the previous baseline. Financial alerts do not attribute wallet ownership, infer beneficial owners, or confirm a sanctions identity. Ethereum polling is outside this increment.

Pause disables manual and scheduled financial checks. If a check is in flight, wait for it to finish and pause again. Remove deletes the monitor, its history, and notifications. The existing monitoring dashboard and history provide source links and timestamps. This release needs no schema migration or new Compose overlay.

## Enable and bound polling

Set `ATLAS_MONITORING_ENABLED=1` in the private deployment environment for scheduled polling. Manual financial checks still require an enabled monitor. Set a positive provider cap for each monitor type you want enabled. Append `bitcoin_esplora=<limit>`, `gleif=<limit>`, or `opensanctions=<limit>` to the existing `ATLAS_PROVIDER_DAILY_LIMITS` list. Preserve any existing entries. Caps apply deployment-wide per provider per UTC day and are shared with manual transforms. One Bitcoin or OpenSanctions check uses one attempt. A GLEIF check can use up to three. Both manual and scheduled financial checks wait at least 24 hours between attempts per monitor.

Recurring OpenSanctions calls additionally require an API key, `ATLAS_ALLOW_BILLABLE_LOOKUPS=1`, `ATLAS_ALLOW_RECURRING_SANCTIONS_LOOKUPS=1`, and explicit analyst consent during creation. Use the existing corporate compliance and provider-usage overlays in the full Compose command. Keep tokens out of source and logs.

## Release checks

Target v0.36.9 at `8f59d8e77b0dac94cf4204c4d381bcd53fbacc21`. Follow the handoff's database backup and archive verification before applying the patch or rebuilding services. Run the targeted and full suites and the monitoring browser smoke check before deployment. Keep all overlays and the SpiderFoot profile.

```bash
python make_frontend.py --check
python -m pytest tests/test_research_monitoring.py tests/test_transform_hub.py tests/test_corporate_compliance_v0344.py -q --tb=short
python -m pytest tests/ -q --tb=short
python tests/browser_monitoring_dashboard_smoke.py
```
