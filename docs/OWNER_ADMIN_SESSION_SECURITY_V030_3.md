# Atlas v0.30.3 — Owner Administration & Session Security

## What is available now

Atlas has an **optional, owner-only operations portal** at `http://127.0.0.1:8000/admin`.
It is **off by default**. When enabled, the owner signs in with a separate password,
not the ordinary `ATLAS_API_TOKEN`. The portal currently provides:

- Read-only deployment posture: version, project count, API-token enforcement,
  unattended monitoring, billable lookups, AI provider, and cookie security.
- Current and other active owner sessions, their issue/expiry times, and the
  ability to revoke any session immediately.
- Recent owner login/logout/revocation security events. No passwords, API
  secrets, or raw session cookies appear in the interface or audit events.
- A separate, isolated CSP-protected HTML/JS/CSS interface without third-party
  scripts or externally hosted assets.

**This is NOT multi-user RBAC.** Atlas still has a legacy shared API token granting
broad access to investigation APIs. An authorized holder of that token can manage
investigations even without owner-portal access. The owner portal requires its
own credential, but it cannot retroactively restrict legacy API-token holders.
User invitations, roles, per-project permissions, password resets, and central
configuration editing are **not available in v0.30.3**. Those require a later
explicit authorization migration; no public sign-up is introduced.

## Prerequisites, backup, and migration

Back up PostgreSQL with the v0.30.2 tool and run an isolated restore drill
before deploying. This release adds **Alembic migration `0010`**, creating the
`admin_sessions` table and an expiration index. The migration does not rewrite
existing investigations or source/evidence data. The usual Docker start applies
migration head automatically. Check with:

```bash
python3 -m scripts.backup_restore backup
# Then verify and drill the produced archive with the v0.30.2 CLI.
docker compose up --build -d
docker compose exec -T web python -m alembic current
```

The revision should be `0010`. Avoid `docker compose down -v`.

## Enable the owner portal (local Docker deployment)

1. Ensure `.env` already holds unique, strong `POSTGRES_PASSWORD` and
   `ATLAS_API_TOKEN` values. Never reuse the owner password for either.
2. Run the password hash generator **interactively** from the repository root:

   ```bash
   python3 -m scripts.admin_password
   ```

   Enter a *unique* owner password at least 16 characters long and confirm it.
   The script outputs a `pbkdf2_sha256:600000:...` **hash**, not the plaintext.
   Copy only that complete value to your private `.env`.
3. Set the following in `.env`, keeping it outside source control:

   ```dotenv
   ATLAS_ADMIN_ENABLED=1
   ATLAS_ADMIN_PASSWORD_HASH=pbkdf2_sha256:600000:<actual_salt_hex>:<actual_digest_hex>
   ATLAS_ADMIN_COOKIE_SECURE=0
   ```

   Replace the two placeholders with the full real hash from the generator.
   A colon-delimited hash is used so Docker Compose does not need `$` escaping.
4. Run `chmod 600 .env`, followed by
   `python3 -m scripts.local_preflight --env-file .env` and
   `docker compose config --quiet`. Do not print resolved Compose configuration
   to a shared terminal or upload it to logs; it contains environment values.
5. Run `docker compose up --build -d`, confirm `/api/ready`, and open
   `http://127.0.0.1:8000/admin` **on the same computer**.

When disabled, `/admin` and `/api/admin/*` return 404. If the feature is enabled
without a valid hash, the server refuses to start. The main Atlas navigation
shows the **Owner admin** link only when the feature is enabled.

## Localhost vs HTTPS and safe exposure

- Docker binds Atlas to **`127.0.0.1:8000`** by default. Plain HTTP is accepted
  for this *local-only* deployment; the session cookie is HttpOnly,
  SameSite=Strict, and restricted to `/api/admin`.
- **Never publish the Docker port directly to the Internet.** For access from
  another machine, configure an authenticated HTTPS reverse proxy with a trusted
  host and proxy configuration. Set `ATLAS_ADMIN_COOKIE_SECURE=1`; verify the
  backend correctly sees an HTTPS scheme. Without HTTPS (or localhost) the
  admin routes reject login/session requests. Do not rely on a forged Host
  header, a local network, or SameSite cookies as a replacement for TLS.
- The portal uses its own password; it does *not* replace the API Bearer token
  in the graph editor. Keep the API token private and use secure transport for
  **all** remote Atlas access, not just `/admin`.

## Security behavior

- Passwords: PBKDF2-HMAC-SHA256, 600,000 iterations, random 24-byte salt;
  only the salted verifier is configured server-side. The generator requires a
  16–1024-character password and never accepts it as a command-line argument.
- Sessions: 256-bit random cookie secrets, **only their SHA-256 hashes** in
  PostgreSQL. Two-hour fixed expiry, immediate revocation, explicit logout,
  and automatic invalidation when the owner password hash is changed.
  No browser localStorage of owner credentials. Session CSRF tokens are
  bound to their corresponding session and validated on modifying operations.
- Login defense: five failed owner logins per source IP over fifteen minutes,
  with HTTP 429 for further attempts. The limiter is in process and is not
  equivalent to an externally shared, distributed rate limiter. Atlas still
  deploys one web worker by default.
- The admin page uses a narrow Content Security Policy with local external
  scripts/styles, and dynamically inserted data is displayed as text, not HTML.
- The API token **cannot** authenticate `/api/admin/` requests. Conversely,
  owner cookies **do not** grant access to the legacy `/api/projects` API.
- Owner security events use `project_id='system'` and contain no passwords,
  raw cookie values, API keys, or investigation labels.

## Operations and incident response

- **Sign out:** select *End owner session*. The server revokes the token.
- **Revoke another device:** on the owner dashboard, select *Revoke session*
  beside it. If you revoke the current one, the page returns to sign-in.
- **Rotate the owner password:** generate a new hash and replace only
  `ATLAS_ADMIN_PASSWORD_HASH`, then recreate the web container. Existing owner
  sessions stop authenticating as soon as the new verifier becomes active.
  The regular Atlas API token is **not** rotated by this operation.
- **Disable the owner portal:** set `ATLAS_ADMIN_ENABLED=0` and redeploy. The
  table may retain expired/revoked session hashes; no access is possible while
  disabled. Existing investigations remain accessible through the normal API
  Bearer credential.
- **Forgot the owner password:** use the interactive hash generator on the
  server, update `.env`, and redeploy. There is no external password reset,
  email-based recovery, or self-service account registration.
- **Lost API token or suspected compromise:** follow your existing API-token
  rotation procedure separately. Revoking an owner session does not revoke
  the shared legacy API token.

## API overview (all owner requests use same-origin cookies)

| Route | Method | Result |
| --- | --- | --- |
| `/admin` | GET | Owner portal HTML, only when enabled |
| `/api/admin/login` | POST | Verify owner password, set HttpOnly cookie, return CSRF token |
| `/api/admin/session` | GET | Resume session, return its CSRF token and expiry |
| `/api/admin/status` | GET | Non-secret operational posture |
| `/api/admin/sessions` | GET | Current active owner sessions |
| `/api/admin/audit` | GET | Recent owner security events |
| `/api/admin/sessions/{prefix}/revoke` | POST | Revoke session; requires `X-Atlas-CSRF` |
| `/api/admin/logout` | POST | Revoke current session; requires `X-Atlas-CSRF` |

Owner endpoints do not perform graph edits, manage other user accounts, or modify
Docker/provider settings. They are not a remote administrator shell.

## Developer verification

```bash
python3 make_frontend.py --check
python3 -m pytest -q tests
python3 -m pytest -q tests/test_owner_admin.py
python3 tests/browser_owner_admin_smoke.py
python3 -m scripts.local_preflight --env-file .env
```

The browser test uses an ephemeral SQLite database, synthetic credentials, a
cookie-preserving local API bridge, and no live provider requests. The unit
suite tests login failures, token separation, CSRF, revocation, password
rotation, and migration upgrades/downgrades. PostgreSQL and Docker still need
verification in the real deployment and GitHub Actions.
