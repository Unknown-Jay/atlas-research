# Atlas Research v0.36.3 — Blockchain review packet preparation

This update adds a **pure, offline, explicitly selected** review packet helper:
`app.blockchain_intelligence.prepare_review_packet(result, selected_ids)`.
It builds a bounded Dataset-only packet for existing analyst-controlled review surfaces.
It is **not** a new HTTP endpoint, a new graph type, an automatic queue submission,
or a direct UI integration. Connecting the helper to an authorized UI remains a
separate follow-up integration task.

The caller provides a response from one of the existing Bitcoin Esplora or Etherscan
V2 transforms, then selects 1–12 `externalId` values already present in that response.
The helper rejects duplicate or unknown IDs, unverified-status changes, disallowed
source URLs, chain/provider mismatches, and malformed findings. It copies only the
established Dataset evidence fields, retaining citations and provenance without
trusting provider-supplied extra fields. There are no new network calls.

The packet's `awaiting_analyst_review` state is descriptive only; no data is saved.
An authorized analyst must still review and approve any eventual graph import using
Atlas's existing controls. Co-appearance does not prove identity, ownership, payment,
or beneficial control. No schema migration, new secret, Docker overlay, or graph write.

Apply the Git patch, regenerate `app/static/index.html` with `python make_frontend.py`,
run the new and historical blockchain tests and full primary test suite, then rebuild
application containers if deploying through Docker. Preserve database volumes.
