# Atlas v0.37.1 · Transform Health & Diagnostics

Open **Transform Hub**, choose an installed transform, and inspect the diagnostics above the compatible data points. **Refresh diagnostics** reads Atlas state without contacting a provider, reserving usage, or spending provider credits.

- **Configuration** shows whether the adapter is enabled, its credentials are configured, and administrator policy permits its lookup.
- **Quota** shows the deployment-wide Atlas attempt ledger for the current UTC day. Atlas counts attempts, including failures. Vendor credit balances and upstream limits are separate. A known exhausted cap blocks Run until the status refreshes.
- **Last observed lookup** shows the latest recorded outcome for the selected transform among the investigation's 200 most recent Hub attempts. A completed result may contain zero findings. Past results do not establish present provider availability. Atlas distinguishes local quota rejection, upstream HTTP 429 when the adapter exposes it, timeout, and other provider failures.

The display uses the existing project access gate and audit log. It stores only an installed transform ID, a fixed outcome code, and the audit timestamp for new failures. It excludes provider response bodies, identifiers from the investigated entity, and credentials. Refresh runs no live health probe. Other workflows, monitoring jobs, and provider calls outside Transform Hub contribute to quota where configured. Their outcomes are outside this diagnostic history.

Apply to v0.37.0 at `cf7754d25091f2b731045cbd63fd1858716419a3`. Verify the PostgreSQL backup first and use all existing Compose overlays with the SpiderFoot profile. This patch requires no database migration or new Compose overlay.
