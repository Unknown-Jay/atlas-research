# Atlas Research v0.31.6 — Evidence Verification & Graph Promotion Approval Gate

This release extends immutable v0.31.5 monitoring evidence citations. It is a **verification and approval gate, not an automatic graph writer**. It never makes outbound HTTP calls, does not change existing graph nodes/edges or Evidence Vault assets, and never presents source-reported changes as independently verified facts.

## Workflow

1. An editor captures a v0.31.5 citation from an explicit monitoring review.
2. An analyst records an append-only assessment: `corroborated`, `disputed`, or `inconclusive`; notes (20–1000 characters) are mandatory. A `corroborated` decision additionally requires an HTTPS secondary reference with a hostname different from the citation's original hostname. Different hostnames are **not proof** of true independence: the analyst must evaluate the reference.
3. The immutable citation snapshot is SHA-256-checked again when it is assessed or proposed for promotion. This detects a mismatch, but is not a digital signature.
4. A current corroborated assessment can support **one graph-promotion proposal**; analysts enter an existing graph entity ID and a proposed assertion. This is unverified target metadata in the proposal queue, not a foreign-key-validated graph entity and not a graph change.
5. Another **authenticated** analyst (different from the proposer) may approve/reject. Review is blocked if the citation has a newer/non-corroborated assessment. Legacy/anonymous actors cannot approve. Approved proposals are review records only; the actual graph write requires Atlas's separate authorized and evidence-aware graph workflow, once explicitly integrated and reviewed.

## API (case-scoped)

- `GET /api/projects/{project_id}/monitoring/evidence/{citation_id}/verifications?limit=30` — bounded newest-first assessment list.
- `POST /api/projects/{project_id}/monitoring/evidence/{citation_id}/verifications` — `{"expectedRevision":0,"assessment":"corroborated","independentSourceUrl":"https://independent.example/reference","note":"Rationale with at least twenty characters."}`.
- `GET /api/projects/{project_id}/monitoring/promotion-proposals?limit=30` — bounded newest-first case queue.
- `POST /api/projects/{project_id}/monitoring/evidence/{citation_id}/promotion-proposals` — `{"verificationId":"<latest-assessment-id>","targetEntityId":"<existing-entity-id>","proposedAssertion":"Suggested graph assertion supported by the observation."}`.
- `POST /api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/decision` — `{"decision":"approved","note":"Independent reviewer rationale explaining the approval."}`. A different authenticated reviewer is mandatory.

The existing access middleware, authorization inventory, CSRF enforcement and `require_project` apply to these endpoints. The local repository's *users-mode* authorization tests must confirm no viewer can submit POST actions. An approval response explicitly includes `"graphWritePerformed": false`.

## Database and risks

Alembic revision `0021` (down-revision `0020`) adds `monitor_evidence_verifications` and `monitor_graph_promotion_proposals`. Verification events are append-only through the exposed API; proposals are immutable except for a one-time approve/reject decision with reviewer identity and rationale. SQLite test compatibility is included. **Downgrading 0021 permanently deletes the verification/proposal history.** Production recovery should restore a verified backup, not casually downgrade.

## Release gates

- Ensure the base checkout includes committed v0.31.5 (migration `0020`) and that the working tree has no local changes in integration targets.
- Perform PostgreSQL backup, archive verification, and isolated restore drill **before migration**.
- `python3 patches/atlas_v0_31_6_full_repo_compat.py --check` validates full-source integration anchors. The separately distributed Git patch adds new modules, tests, docs, and updates README/version; the helper edits app/main.py, frontend/src/atlas.js, frontend/src/atlas.css and tests/browser_monitoring_dashboard_smoke.py.
- `git apply --check patches/atlas_v0_31_6_evidence_verification_promotion_git.patch`, apply, and then `python3 patches/atlas_v0_31_6_full_repo_compat.py --apply`.
- `python3 make_frontend.py && python3 make_frontend.py --check`, authorization inventory (expected **148** route/method entries if the previous inventory is 143), targeted `pytest` and full `pytest -q tests`.
- Deploy web/worker/scheduler only after tests pass. Verify `/api/ready`, Alembic `0021`, and browser smoke tests.
- Manually test independent analyst approvals, viewer denial, cross-case denial, evidence integrity guard, and no graph changes. Then stage only release files, review diff, commit and push.

## Limitations and next integration step

This version does **not** validate the target graph entity against the existing graph tables, verify external reference truth, digitally sign evidence, or execute graph writes. The approval ledger is a safe preparatory step; integrating it with the actual graph mutation API requires inspection of current entity/edge schemas, provenance semantics, and authorization tests in the complete checkout. Claims of full graph promotion would be inaccurate until that integration is implemented.
