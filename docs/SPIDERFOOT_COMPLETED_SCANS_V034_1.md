# Atlas Research v0.34.1 — SpiderFoot completed-scan intelligence

## Scope

**Research → Transform Hub → SpiderFoot completed scan review** adds a read-only connector to the **self-hosted SpiderFoot 4.x open-source Web UI**. It retrieves the newest `FINISHED` scan whose target exactly matches a **saved** Atlas node of type `Domain`, `IP Address`, `Email`, or `Username`. It then retrieves scan results from SpiderFoot's documented `/scanexportjsonmulti` route and translates selected OSINT event classes to **Unverified** Atlas candidates. These candidates use Atlas's existing explicit review and optional graph-import path.

The connector never starts, stops, updates or deletes scans; never makes arbitrary user-specified HTTP requests; never schedules a scan; never writes a graph fact by itself. The analyst operates SpiderFoot *separately* and is responsible for restricting scans to authorized targets and choosing a **passive** module set. Importing the results is not evidence that a target owns an asset, a person is identified, or a report is accurate.

The v0.34.0 Shodan/InternetDB sources and existing OTX, VirusTotal, urlscan.io, Hunter and RDAP sources are unchanged. No Atlas database migration or third-party Python dependency is required. Alembic remains `0026`.

## Provider endpoints and result semantics

The OSS UI supports `GET /scanlist` (list entries include scan ID, target, completion timestamp and status) and `POST /scanexportjsonmulti` with `ids=<scan-id>` (JSON entries include `scan_target`, `data`, `event_type`, `module`, `source_data`, `false_positive`, and `last_seen`). Atlas uses **only those two routes**; its UI never contacts the SpiderFoot service directly. This is different from **SpiderFoot HX** and community forks with different REST APIs.

Safety controls: only `FINISHED` scans; exact target binding to current entity type; newest finished matching scan; maximum 500 scan-list rows; 1 MB scan-list and 4 MB export limits; 15,000 events maximum; ignore false-positive rows; supported event-type allowlist; output up to 25 distinct reviewed candidates; fixed trusted internal hosts on port 5001; no redirects, proxies or caller-supplied URL; stable per-candidate external IDs. Source citations preserve scan ID, SpiderFoot module, raw source label and locally formatted `last_seen` timestamp. The timestamp is **not** asserted to be UTC. Results are not auto-verified or treated as graph relationships.

## Optional SpiderFoot deployment (Mac Docker Desktop)

Install the official open-source source code **next to**, not inside, the Atlas repository. Upstream SpiderFoot v4.0 is the published open-source release; its Dockerfile uses older Alpine/Python packages and may require compatibility work on modern ARM Macs. Do not expose the default SpiderFoot Web UI publicly without an authenticated gateway.

```bash
cd ~/Archive/Atlas_Research/atlas-research-phase4

# Only if this sibling directory does not already exist:
git clone --branch v4.0 --depth 1 https://github.com/smicallef/spiderfoot.git ../spiderfoot

# Check the optional Compose overlay from Atlas root:
docker compose -f compose.yaml -f compose.spiderfoot.yaml --profile spiderfoot config --quiet

# Build/start the isolated SpiderFoot sidecar and recreate Atlas web with connector settings:
docker compose -f compose.yaml -f compose.spiderfoot.yaml --profile spiderfoot \
  up --build -d --force-recreate web worker scheduler spiderfoot

docker compose -f compose.yaml -f compose.spiderfoot.yaml ps
```

The overlay publishes **only** `127.0.0.1:5001:5001` for the SpiderFoot UI, uses `spiderfoot_data` volume (not the Atlas PostgreSQL volume), and passes `ATLAS_SPIDERFOOT_URL=http://spiderfoot:5001` to the **Atlas web container**. It does not start scans, supply SpiderFoot provider keys or change the worker/scheduler configuration. To keep this integration enabled after future restarts, include `-f compose.spiderfoot.yaml --profile spiderfoot` in relevant Compose commands. If you deploy to a remote server, adapt the viewer URL and access restrictions before exposing SpiderFoot.

**Alternative existing SpiderFoot host:** if SpiderFoot is already reachable from the Atlas web container at an approved internal host on port 5001, configure `ATLAS_SPIDERFOOT_URL` on `web` without using the optional sidecar. Approved hostnames are `spiderfoot`, `127.0.0.1`, `localhost`, `host.docker.internal`. The optional `ATLAS_SPIDERFOOT_VIEW_URL` controls a browser-facing source link; it defaults to `http://127.0.0.1:5001` and must refer to an appropriately access-controlled service.

For security, keep the SpiderFoot UI loopback-bound, restrict local access, and do not reuse Atlas credentials or provider keys in SpiderFoot automatically. If you enable SpiderFoot modules using their own credentials, configure those directly in SpiderFoot under your own authorization and provider terms. Its database is **not** included in Atlas's PostgreSQL backup: independently back up the `spiderfoot_data` volume if you need scan retention.

## First-run acceptance

1. Confirm `docker compose ... ps` reports web and spiderfoot running. Visit `http://127.0.0.1:5001` **from your Mac**. If the SpiderFoot container fails to build, resolve the upstream Docker compatibility first; it is not an Atlas migration failure.
2. Within SpiderFoot, manually start a permitted **passive** scan of a target you are authorized to investigate. Wait until its status becomes **FINISHED**. Active or intrusive modules must not be enabled inadvertently.
3. In Atlas, create or select an investigation and save a **Domain**, **IP Address**, **Email**, or **Username** node whose label exactly matches the SpiderFoot scan target. For a demo, use a target you own/control rather than a random third party.
4. In **Research → Transform Hub**, select that saved node, choose **SpiderFoot completed scan review**, and execute. Up to 25 candidates should appear with `Unverified` confidence, source scan URL, module citation, and an explicit review step. Executing the transform must **not** change the graph version.
5. Also test a node without a matching completed scan (empty results, explanatory notice). Check that existing Shodan, InternetDB, RDAP, OTX, VirusTotal and urlscan.io transforms still appear.

If the catalog reports **Provider credentials not configured**, the environment variable `ATLAS_SPIDERFOOT_URL` is missing from the Atlas **web** container. It is a server URL, **not an API key**. Test presence without printing secrets:

```bash
docker compose -f compose.yaml -f compose.spiderfoot.yaml exec -T web \
  python -c "import os; print('SpiderFoot URL configured:', bool(os.getenv('ATLAS_SPIDERFOOT_URL')))"
```

If a scan has the wrong target, is still running, has failed, or was aborted, Atlas intentionally returns no candidates. If the result response exceeds the configured limit, the adapter fails rather than returning partial data presented as a complete scan.

## Testing and deployment gates

```bash
python3 -m py_compile app/spiderfoot_intelligence.py app/transform_hub.py
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests/test_spiderfoot_intelligence.py tests/test_shodan_intelligence.py
python3 make_frontend.py
python3 make_frontend.py --check
python3 -m pytest -q tests

docker compose -f compose.yaml -f compose.spiderfoot.yaml exec -T web \
  python -c "from app.version import VERSION; print(VERSION)"  # 0.34.1

docker compose -f compose.yaml -f compose.spiderfoot.yaml exec -T web \
  python -m alembic current  # 0026 (head)
```

Run existing browser login/user-access/case/monitoring smokes after deployment. No new Alembic migration is introduced. The rebuilt generated frontend (`app/static/index.html`) **must** be included in the release commit because it embeds Atlas's version string.

## Known boundaries and planned follow-on

This release selects the most recently **completed** matching scan rather than an arbitrary scan ID; analysts cannot choose historical scan IDs in Atlas. It reads the OSS 4.x UI export and does not connect to SpiderFoot HX or fork-specific `/api/scans` routes. We intentionally defer optional administrator-controlled, approved passive scan jobs, scan selection, resumable/event-paginated imports, and cross-source verification until we have validated the live SpiderFoot environment and its access controls.
