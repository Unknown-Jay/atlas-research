# Atlas Research v0.30.5 — Authorization and Background-Job Security

**Baseline:** v0.30.4. **Migration:** `0012` (nullable `actor_user_id` fields in `workflow_runs` and `research_monitors`). **New credentials or services:** none.

## What changed

- Each new workflow/monitor created in `ATLAS_ACCESS_MODE=users` records its initiating user ID. Retries are attributed to the user initiating the retry.
- The executor checks **current** account enablement, role (`operator` or `analyst`) and project `editor` grant before research starts, before each subsequent workflow provider call, and again before saving returned results. The monitoring scheduler also checks before its provider request and before publishing any result.
- When the initiating account loses permission, queued/running workflows are cancelled; monitoring is paused. The previous user's HTTP session need not remain active while their otherwise authorized job runs. Signing out by itself does not cancel a job.
- Findings obtained *before* access is revoked can remain saved for other authorized analysts to review; **no graph changes are made automatically**. A provider request already in flight cannot necessarily be recalled, but its returned result is discarded if access has since been revoked.
- Missing initiator IDs on older legacy jobs are rejected in `users` mode. An authorized editor can **re-enable or manually run an existing monitor** to assign the current editor as its new initiator. Older workflow jobs must be started again by an authorized editor.
- A common user-mode API gate now denies unclassified global API routes, including new GET routes. `python3 -m scripts.authorization_inventory` prints the 97 current route classifications and fails on unclassified routes. This is a static inventory, not proof of complete endpoint security.
- Authentication-valid project-access denials produce `access_denied` security events for the owner audit feed. They include the user ID and method, not the requested project ID, entity label, or provider response. A background permission revocation produces a project-specific `background_authorization_revoked` event.

## Critical: keep web, worker and scheduler access modes consistent

All three processes **must** receive the identical `ATLAS_ACCESS_MODE`. The updated `compose.yaml` passes it explicitly to all services. A standalone worker/scheduler refuses startup if its access mode is absent or invalid. Do not run a separate worker with `ATLAS_ACCESS_MODE=legacy` while the web server is in `users` mode.

Switching the mode on a running installation requires **recreating the entire Atlas service set**, not only the web container:

```sh
docker compose up --build -d --force-recreate web worker scheduler
docker compose ps
```

Worker and scheduler do not require the owner password hash. The admin login settings remain in the web container. External deployment operators must configure access mode explicitly for every Atlas process.

## Migration and safety

1. Start from a clean v0.30.4 working tree. Apply the v0.30.5 patch on a new feature branch.
2. Run the frontend, Python, and targeted security tests.
3. Use the v0.30.2 backup utility to create, verify and restore-drill a **disposable copy** of a real backup before applying migration `0012`.
4. Rebuild all Atlas Docker services, then confirm `python -m alembic current` reports `0012`.
5. In a disposable investigation, start a long-running workflow as an analyst; revoke that analyst's editor grant through the owner portal; confirm the workflow stops and no further results are stored.
6. Regrant an editor permission and re-enable a monitor to associate it with an authorized account.
7. Confirm the owner audit view shows authorization denials and the existing investigation graph is intact.

**Note:** This migration doesn't rewrite existing evidence or add an admin screen. Legacy mode retains its original shared-token behavior. Use individual-user mode if project isolation is required.

## Automated checks

```sh
python3 make_frontend.py --check
python3 -m scripts.authorization_inventory
python3 -m pytest -q tests
python3 -m pytest -q tests/test_background_authorization.py tests/test_authorization_inventory.py tests/test_user_access.py tests/test_background_services.py
python3 tests/browser_user_access_smoke.py
python3 tests/browser_owner_admin_smoke.py
git diff --check
```

The unit tests simulate provider responses; they do not perform live lookups. PostgreSQL-specific integration tests run in CI against a disposable `atlas_test` database. Docker and migrations must be verified on the target machine.

## Remaining limits and next steps

This update does **not** introduce MFA, granular permission scopes beyond project viewer/editor, per-provider spending quotas, hardware-backed secrets, independent security certification, or job-level approvals. In-flight outbound calls cannot be reliably retracted after revocation, and execution may still reach a provider just before permission changes. Future hardening should add consistent external-worker mode verification, durable provider quotas, MFA, and deeper authorization tests for all operation types.
