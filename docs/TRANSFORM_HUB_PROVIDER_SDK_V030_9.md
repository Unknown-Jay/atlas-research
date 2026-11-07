# Atlas v0.30.9 — Extensible Transform Hub & Reviewed Provider SDK

## Purpose

Atlas's existing fixed provider adapters can now be discovered and executed through one typed, server-side transform contract. This is **not an untrusted plugin marketplace**: new Python adapters must be deliberately installed and reviewed by the Atlas operator, and there is no API endpoint for loading third-party code, entering arbitrary provider URLs, or installing packages from a web page.

The hub is available in **Research → Transform Hub · installed adapters**, or from the inspector of a selected graph entity. Choose a saved entity, review matching provider capabilities and their costs, select a transform, and select **Review public findings**. Candidate findings open in the existing Atlas source/evidence review dialog. The graph **does not change** from a lookup; only explicitly selected findings imported by the analyst are written through the normal case save path.

## Built-in transforms

The initial registry installs 14 reviewed adapters, all reusing existing provider implementations and their strict input validation, request limits and hard-coded hosts:

| Transform ID | Input type(s) | External source | Cost model |
|---|---|---|---|
| `rdap` | Domain | Public RDAP registrar | public |
| `ripestat` | IP Address, Dataset (ASN) | RIPEstat | public |
| `gleif` | Organization | GLEIF | public |
| `bluesky` | Username | Bluesky | public |
| `mastodon` | Username | Supported Mastodon instances | public |
| `username_discovery` | Username | Bounded public checks | public |
| `github`, `gitlab` | Username | Public profile APIs | public |
| `otx` | Domain, IP Address | AlienVault OTX | keyed |
| `abuseipdb` | IP Address | AbuseIPDB | keyed |
| `hunter` | Domain | Hunter | billable |
| `twilio` | Phone | Twilio Lookup | optional-paid |
| `virustotal` | Domain | Existing VirusTotal reports | keyed |
| `urlscan` | Domain | Public urlscan.io archive | keyed |

No key is needed for the public adapters. Optional keys remain in the server's private `.env`. The discovery response exposes only *boolean* enabled/configured flags, not key values, paths to secrets, or the names of private key variables. `ATLAS_DISABLED_CONNECTORS` disables matching adapters; `ATLAS_ALLOW_BILLABLE_LOOKUPS=0` prevents credit-using requests. Hunter requires both an operator setting and an explicit, per-request analyst confirmation. Twilio Basic Lookup requires credentials but not the paid toggle; paid line intelligence additionally requires `ATLAS_TWILIO_LINE_TYPE_ENABLED=1` and the billable setting. Provider-side charges and quotas remain the operator's responsibility.

## API and authorization

### `GET /api/transforms/hub`

Returns a manifest catalog with `version`, `execution`, and `transforms`. Each installed manifest declares `id`, `name`, `description`, `provider`, `inputTypes`, `outputTypes`, `cost` (`public`, `keyed`, `billable`, or `optional-paid`), `requiresCredentials`, `enabled`, `configured`, `available`, `unavailableReason`, and `reviewRequired`. This endpoint contacts no external providers. In individual-user mode, authenticated viewers can read the catalog.

### `POST /api/projects/{project_id}/transforms/hub/execute`

Example request:

```json
{
  "nodeId": "existing-entity-id",
  "transformId": "gleif",
  "projectVersion": 4,
  "allowPaid": false
}
```

The server resolves the input from the **saved entity**, rather than accepting arbitrary labels, URLs or code in the request. Requests must match the current project version and an installed transform's declared input type. The normal Atlas project authorization middleware requires the **editor** grant in individual-user mode; user sessions also require CSRF. Revocation or case edits during the provider request cause the returned result to be discarded. Legacy installations continue to enforce the configured Bearer token.

The response includes normalized, bounded `findings` (`type`, `label`, `relation`, `sourceUrl`, `citation`, `notes`, `externalId`, `confidence`), `findingCount`, `transformId`, `provider`, `subject`, `checkedAt`, `reviewRequired: true`, and `graphModified: false`. At most 25 candidate findings are returned. Unsupported entity types, invalid/malicious links and malformed fields are rejected or stripped. No lookup changes the saved graph. A minimal project audit row records the transform ID and number of candidates, not the queried label or raw provider response.

## Adapter SDK contract

`app/transform_hub.py` defines:

- An immutable `TransformManifest` describing a transform, supported entity inputs/outputs, cost category, required private environment variables, and optional disable group.
- An immutable `TransformContext` containing the authorized project and entity IDs, entity type, and per-request consent flag. **It contains no database session and no credential material.**
- A `TransformAdapter` protocol with `manifest` and `async lookup(value, *, context)` returning a plain dictionary with a `findings` list. Built-ins are represented by `InstalledAdapter` instances.
- An explicit installed registry, `ADAPTERS`, populated in backend source. It is **not remotely writable**. Server-side result normalization runs after the adapter returns.

To create another provider adapter in a later release:

1. Review the provider's terms, public-data scope, and privacy impact; choose an existing Atlas entity input type and allowed output types.
2. Implement a **bounded** HTTPS client, fixed allowlisted hosts and paths, no redirects, strict timeouts, capped response sizes, and validated input values. Prevent SSRF and never derive request URLs directly from unsanitized graph labels.
3. Return candidate findings with a specific citation and source URL. Never make unsupported identity or abuse-attribution claims, and never write graph records inside the adapter.
4. Add a `TransformManifest` and its reviewed server-side handler to the static registry; declare required secrets and costs. Do not dynamically import executable code from a user-controlled path.
5. Add negative-access, credential-absence, provider error, quota, result-validation, provenance, and browser tests. Include the new source in the explicit release patch.

This contract prepares Atlas for a fuller provider SDK, but v0.30.9 intentionally **does not** offer third-party hot-installation, sandboxed untrusted code, user-uploaded scripts, or running workflows on transform packages. Those would require a separate isolation and security design.

## Deployment and verification

This upgrade has **no database migration**; Alembic remains at **`0014`**. It adds no Python dependencies, paid requirements or new API keys. A current verified backup is still advisable before rebuilding containers.

```bash
python3 -m scripts.authorization_inventory  # 119 classified API routes on the full release
python3 make_frontend.py --check
python3 -m pytest -q tests/test_transform_hub.py tests/test_user_access.py
python3 tests/browser_transform_hub_smoke.py
python3 tests/browser_entity_resolution_smoke.py
python3 tests/browser_graph_intelligence_smoke.py
python3 -m alembic heads               # 0014 remains head
```

The new browser test uses a real temporary migrated Atlas API and a mock provider **only at the UI fetch bridge**, so CI never contacts third-party APIs. The backend tests independently exercise the real hub endpoint with isolated stub adapters and negative authorization checks.

## Limitations

- Hub execution runs on explicit analyst action, not scheduled unattended or as a general visual workflow. Existing background workflows remain unchanged.
- Provider-rate budgets inherited from older adapters are currently **per process**; larger multi-worker deployments need a shared durable quota ledger.
- Some provider responses return no importable graph findings despite returning contextual metadata. The hub retains the underlying provider implementations; advanced contextual metadata panels remain in Intelligence Sources.
- Catalog capability flags describe **current server configuration**. Availability, provider quotas, and upstream service status can change before or during execution. No result is guaranteed.
- Import uses the existing graph-edit review screen. Saved imported records retain the response's citation and observed time; the platform does not independently validate external assertions.
