# Atlas Research v0.36.5 — Catalogue-first Transform Hub & Blockchain Review

## Transform discovery

The complete server-installed Transform Hub registry is returned by `/api/transforms/hub`, including disabled or unconfigured adapters. Metadata includes use-case `categories`, with the stable `categories` taxonomy. Users filter by use case/search, select a transform, and then choose from saved graph nodes whose `type` appears in that manifest’s `inputTypes`. Zero-match transforms remain discoverable and cannot execute until a compatible node exists. Availability, existing paid-lookup authorization, revision checks, and backend input validation remain authoritative.

## Blockchain handoff

After a blockchain transform executes through the existing authorized Hub endpoint, the current review panel supports explicit per-finding acknowledgement and an optional read-only review-handoff preparation endpoint. The endpoint is subject to existing authentication, project authorization middleware and rate limiting. It validates the saved Dataset node, revision, transform/provider pairing, chain-scoped provenance and acknowledgement IDs. It emits a deterministic packet fingerprint and an audit event, but does **not** persist the packet, approve findings or import graph data. Browser-submitted results remain untrusted; the fingerprint is not a provider signature. The existing analyst import control remains a separate deliberate action.

No migrations, third-party dependencies or new environment variables. Regenerate `app/static/index.html` using `python make_frontend.py`.
