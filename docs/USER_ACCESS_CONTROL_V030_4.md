# Atlas v0.30.4 — Individual User Access and Investigation Permissions

## Scope

Opt-in individual accounts protected by the existing **owner-only** `/admin` portal. The owner provisions accounts, resets passwords, disables accounts, assigns roles, and grants or revokes specific investigation access. All ordinary Atlas API access is scoped **server-side** when `ATLAS_ACCESS_MODE=users`.

### Account and investigation permissions

| Account role | Create an investigation | View assigned investigation | Modify assigned investigation | Manage accounts |
|---|---|---|---|---|
| Operator | Yes | Yes | Only with `editor` grant | No |
| Analyst | No | Yes | Only with `editor` grant | No |
| Viewer | No | Yes | No, even with an `editor` grant | No |
| Owner portal | Separate login | See project names to manage grants | No direct investigation API session | Yes |

The owner portal is **not** a replacement for an ordinary Atlas user account. Create an **operator account for yourself**, assign its projects, and sign into Atlas from `/` with that account. The owner-only portal stays at `/admin` with its separate password.

- A newly created account has **zero project grants**. Project IDs are not discoverable through the user API without access.
- `viewer` grants allow read-only HTTP GET operations. Preview-only POST actions (such as comparison) are deliberately denied to viewers until they have purpose-built read-only routes.
- `editor` grants allow analysts and operators to modify only that project; all writes use a session-bound anti-CSRF header.
- Cross-investigation comparison checks both the source and **target** project.
- The global audit API is filtered to the user's granted projects; owner-system audit events are not exposed.
- Disabling accounts, changing roles, and resetting passwords revokes their sessions. Grant revocations take effect on the next request.
- User cookies are HttpOnly, SameSite=Strict, expire in eight hours, and contain no raw password. The database stores only SHA-256 session IDs and PBKDF2 password verifiers.
- User passwords must be 16–1024 characters. Use independently generated secrets.

## Safe upgrade sequence

1. **Back up the live database** with v0.30.2 tools; verify the manifest and run a disposable restore drill.
2. Apply v0.30.4 and migrate PostgreSQL to Alembic `0011`. `ATLAS_ACCESS_MODE=legacy` is the **default**, preserving existing behavior.
3. Confirm `ATLAS_ADMIN_ENABLED=1`, `ATLAS_REQUIRE_TOKEN=1` (Compose), owner hash, and local-only HTTP or properly configured HTTPS.
4. On `/admin`, sign in as owner, **create your ordinary operator account**, give it an independent password, and grant it `editor` access to all existing investigations you need.
5. Provision additional analyst/viewer accounts and assign explicit grants. Use only synthetic cases for first tests.
6. Change `.env`: `ATLAS_ACCESS_MODE=users`. Run `python3 -m scripts.local_preflight --env-file .env`; rebuild/restart Docker so `web` reads the setting. Normal Atlas then presents username/password login.
7. Verify account-specific project lists, viewer write denial, owner management access, cross-case denial, and logout.

### Emergency rollback

If an account is misconfigured, **do not reset, delete or downgrade the database**. Set `ATLAS_ACCESS_MODE=legacy` and restart the web service. This temporarily returns to broad shared-token API access; use it only from the private localhost deployment while correcting grants. Change back to `users` and restart afterwards. Keep the owner password and legacy token private.

### Important limitations

- This is a **single-server, owner-managed** multi-account capability; no self-registration, email invitations, enterprise SSO, MFA, or external IAM.
- The existing background worker/scheduler operate as server-side services. They are not per-user principals. Existing monitoring tasks may continue in the background even if their initiating human account is later disabled; review them separately.
- Legacy mode still permits broad use of the shared API token; only users mode enforces the project grants.
- The owner portal is separate from the main graph application. Owner access is not a substitute for an operator account.
- Existing browser-side saved projects from earlier releases may remain in local storage until the main application loads; user mode clears Atlas's known legacy cache keys on initialization and does not cache newly viewed graphs there. On shared devices, also clear old browser storage as part of the rollout.
- Use localhost HTTP only; any remote deployment requires HTTPS and secure session cookies. The owner and user login guard rejects plain remote HTTP.
- Audit events are operational records, not independently certified chain of custody.
- This is not proof of formal tenant isolation, nor has it undergone an external security audit; keep deployments private and verify authorization in CI before enabling more users.

## Developer validation

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 -m pytest -q tests/test_user_access.py
python3 tests/browser_user_access_smoke.py
git diff --check
```

No new paid provider, OpenAI API integration, or network lookup is required for account management.

CI also runs `test_postgres_individual_user_project_access` against the disposable
`atlas_test` PostgreSQL database after Alembic migration `0011`, verifying that
per-investigation access restrictions hold on the production database engine.
