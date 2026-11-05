# Atlas Research v0.28.4 — Bounded multi-step infrastructure research

This release extends Atlas's **existing** workflow engine and durable job queue. It does not install a second worker, add a database migration, or enable unattended provider requests by default.

## Workflow: Domain → IP → ASN / Threat

1. Select an existing **Domain** node (a real, fully qualified public domain; not a URL, localhost or a test suffix).
2. Right-click the node, or select **Run entity transforms → Domain → IP → ASN / Threat**. Alternatively, open **Workflows** and choose **Domain → IP → ASN / Threat**.
3. Inspect the template and press **Run workflow**. Merely opening the menu performs no lookup.
4. Atlas resolves public DNS **A** and **AAAA** records and retains no more than **two distinct, globally routable IP addresses per input domain**. Invalid, private, loopback, link-local, and otherwise non-global IP answers are discarded. This is a *snapshot* of DNS, not a historical claim.
5. For those public IPs, Atlas performs read-only RIPEstat routing checks, OTX pulse-reference checks and AbuseIPDB reported-abuse checks, using the bounded adapters already installed in v0.28.2.
6. Inspect the persisted run's step statuses, citations, timestamps and findings. All findings are unchecked by default. When selecting an IP-dependent finding, the DNS parent is also visibly selected for review. The backend refuses an IP-dependent import without approval of its parent IP finding.
7. Approve selected findings to add **Domain → IP** and **IP → observed ASN / threat-reference / network-provider** edges, or dismiss the run. Changes are version-checked and auditable. Existing graphs are **never changed during lookup**.

## Boundaries and reliability

- All network calls use Atlas's **fixed, allowlisted public endpoints**, not user-provided URLs. There is no port scanning, authentication testing, account probing or subscriber identification.
- Maximum 4 domain entities per run, 2 public IPs per domain, and 80 staged findings across a run. Active workflows, quotas, retries, cancellation, background leases and stale-version checks reuse the existing workflow engine.
- Two server-side API keys are **optional and independently gated**: `ATLAS_OTX_API_KEY` and `ATLAS_ABUSEIPDB_API_KEY` from v0.28.2. If not configured or disabled by the administrator, the relevant phase fails with a visible status and no fabricated findings; DNS and RIPEstat can still run. Keys never appear in responses.
- DNS A/AAAA results and RIPEstat routing responses are *documented observations at lookup time*, not proof of control. OTX pulses and AbuseIPDB reports are *unverified community claims* and are never promoted into attribution. A common hosting provider or IP does not establish organizational identity.
- The existing workflow worker persists steps and findings in the workflow database. On external-worker installations, job leasing continues to be controlled by the existing queue; restarting during an active run can cause an external call to be retried, but does not import evidence automatically.
- Findings are deduplicated per source entity, parent IP, label, relation and source URL. All results remain independent per observed IP: two identical OTX pulse references on two IPs are still distinct evidence paths.
- A failed provider does not silently produce a negative reputation finding. No results mean **no supported finding observed**, not that the target is safe.

## Local verification

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 tests/browser_research_chain_smoke.py
python3 tests/browser_contextual_transforms_smoke.py

docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:8000/api/ready
```

Use a disposable investigation with a public domain you are authorized to research. Review a returned DNS/IP association and confirm that the graph does not change before approval, then verify that the two-hop source/target edges survive a refresh. Test cancellation, disabled/missing API keys and the existing workflow templates as well.

**No new keys or database migrations are required** beyond v0.28.2, and Docker Compose volumes should be preserved (do not use `docker compose down -v`).
