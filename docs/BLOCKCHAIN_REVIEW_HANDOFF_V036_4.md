# Atlas Research v0.36.4 — Blockchain review handoff contract

This release introduces `prepare_review_handoff(result, selected_ids, acknowledged_ids)`
as a pure, offline integration boundary for the existing authenticated analyst review
workflow. Callers must explicitly acknowledge **every** selected blockchain finding
by its chain-scoped `externalId`. The function reuses v0.36.3 strict validation,
retains only approved Dataset evidence fields and returns a deterministic SHA-256
fingerprint of the sanitized review packet.

The fingerprint detects changes to the packet; it is not a signature, approval,
ownership attribution or evidence verification. All findings remain `Unverified`.
No transaction is submitted, no graph node or edge is written, and no findings
are automatically put into a review queue.

**Integration requirement:** The authenticated frontend/backend review workflow
must explicitly call this helper and validate the resulting packet before rendering
an approval choice. This patch does **not** wire a live UI route: the consuming
auth/authorization interfaces are not part of the supplied v0.36.0–v0.36.3 source
patches, and must be inspected before modifying them.

No database migration, new secret, added provider request or Compose overlay.
After applying: regenerate frontend with `python make_frontend.py`, run tests,
rebuild Docker application services if deployed, and commit source, docs, tests,
version and regenerated frontend.
