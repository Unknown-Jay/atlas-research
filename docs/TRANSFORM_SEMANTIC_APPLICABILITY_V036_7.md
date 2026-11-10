# Atlas Research v0.36.7 — Semantic Applicability

## Scope

This is an incremental hardening of the server-owned v0.36.6 applicability snapshot. The complete transform catalogue remains visible even when no saved investigation entity matches. The execution endpoint calls the same `applicability()` function before invoking any provider; availability and billable-lookup gates are preserved.

### Provider-aware identifiers

- **GitHub**: exact account-name format, not a Bluesky domain or Mastodon address.
- **GitLab**: account-name punctuation checked independently of GitHub.
- **Bluesky**: a DNS-style account handle is required (optionally prefixed with `@`); an ordinary bare username is not automatically applicable.
- **Mastodon**: a user and valid public instance domain are required.
- **Country-scoped providers**: clearly malformed Place labels (URLs, numbers, structured identifiers) are rejected. Plausible labels including non-ASCII country names remain **needs_review**. No ISO country, provider code, border, state, jurisdiction, or disputed-location identity is inferred by generic syntax validation.

All syntax checks are network-free and **do not confirm account existence, ownership, identity, provider results, or country mapping**. Some providers can impose more restrictive rules than the catalogue validator. A `ready` status means only that the locally enforceable format requirements were met.

### Analyst-facing explanation

For each installed transform, `project_applicability()` returns exact counts of `ready`, `needs_review`, and `invalid` compatible-type nodes, plus up to 12 rejected examples with reason strings. The frontend displays the first three rejection reasons when the transform is selected, without removing unavailable or zero-match transforms from the menu.

### Safety and operational constraints

- No migrations, graph writes, new provider calls, automatic lookup, or credential exposure.
- Provider-disabled and missing-credential errors retain their existing precedence.
- Country names remain review-required and are never included in the validated `runnableCount`.
- The bounded example list avoids a full duplicate of invalid nodes; `invalidCount` reflects all rejected compatible-type nodes.
- The existing authenticated project API supplies the saved nodes; no new unauthenticated route is introduced.

### Validation

Run `python make_frontend.py`, `python make_frontend.py --check`, the new `tests/test_transform_semantic_applicability_v0367.py` module, the existing v0.36.6 regression tests, and `python -m pytest tests/ -q --tb=short`. Run the browser Transform Hub smoke test using the normal local test server, followed by the CI browser smoke workflow.
