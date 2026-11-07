# Atlas Research v0.31.7 — Authorized Evidence Graph References

## Release scope

Previous v0.31.6 decisions remain **review-only**. This release adds a separate execution boundary. Only a currently corroborated evidence citation attached to a separately approved proposal can be executed. An explicit authenticated editor action creates exactly two graph records: a `Document` node containing the cited observation and a **reference-only** edge from the approved existing target entity. Its confidence is deliberately `Unverified` so the edge is not mistaken for proof of a factual relationship.

This feature does **not** parse arbitrary assertion text into a graph relationship, create a source entity from a remote provider, fetch the corroborating URL, attest that the source is true, or automatically execute approved proposals.

## Contract and authorization

- `GET /api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/preview` shows target, proposed graph records, source and SHA-256 digest; never writes.
- `POST /api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/execute` accepts `{"expectedProjectVersion": 2, "confirmed": true}`. Requires an individually authenticated **editor** in `ATLAS_ACCESS_MODE=users`. Legacy bearer mode cannot execute. It rejects unapproved, stale, reassessed or tampered citations; missing or cross-investigation target entities; graph limits; and version conflicts.
- `POST /api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/undo` accepts `{"expectedProjectVersion": 3, "confirmed": true, "reason": "At least twenty characters explaining reversal"}`. Requires authenticated editor. Reversal refuses newer graph versions, modified evidence artifacts, or references created after promotion.

All endpoints are investigation-scoped through the existing access-control middleware. The execution and reversal methods additionally verify authenticated user identity rather than trusting legacy mode.

The **Graph promotions** UI also exposes the existing v0.31.6 assessment, proposal, and independent decision APIs, so analysts can complete the workflow without manual HTTP calls. A separate authenticated reviewer is still required; server-side access checks enforce that boundary.

A unique `monitor_graph_executions.proposal_id` journal enforces one execution per proposal. Retrying the first execution after a network failure returns the existing journal without writing a second node or edge; an already reversed promotion is never silently re-executed.

## Graph compatibility

The existing graph schema supports `Node.type=Document`, `Edge.confidence=Unverified`, entity IDs up to 100 characters and relationships up to 8,000. The write uses the same optimistic project-version compare-and-swap as the main graph save operation, and creates uniquely named artifacts. The original citation digest, verification ID, proposal ID and source URL are retained in graph provenance, alongside a dedicated append-only execution/reversal journal.

**Known limitation:** a manual full-graph replacement may remove a promoted node or its edge. The execution journal is retained and will not automatically recreate missing records. Conservative undo will reject such situations. Resolve unusual history manually using the existing investigation backup/snapshot process after reviewing changes.

## Migration

`0022_monitor_graph_execution.py` creates the `monitor_graph_executions` table and unique proposal constraint. Upgrade is additive. Downgrade drops the execution journal and is destructive; do not use a routine downgrade as rollback. Restore a verified backup in disaster recovery.

## Tests

Run `python3 -m pytest -q tests/test_monitor_graph_execution.py`, the existing verification/citation/access tests, the official `tests/` suite, and `tests/browser_monitoring_dashboard_smoke.py`. Run `python3 make_frontend.py` followed by `python3 make_frontend.py --check`, and ensure the generated `app/static/index.html` is committed. Verify `0022 (head)` after deployment, app readiness, and CI. Before migration perform the PostgreSQL backup, verify, and isolated restore drill.
