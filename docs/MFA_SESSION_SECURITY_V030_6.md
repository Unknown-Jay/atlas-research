# Atlas Research v0.30.6 — MFA, Session Controls and Security Center

## Scope

This upgrade adds optional TOTP MFA to the **separate owner portal** and to individual Atlas user accounts. It also adds single-use recovery codes, 30-minute inactivity session expiry, user self-service session revocation, and MFA/security events in the owner dashboard. The existing owner API-token boundary, role grants, and per-project authorization remain in place.

MFA enrollment is **opt-in per identity**. The upgrade does not enable MFA, rotate passwords, or lock out any existing users automatically. The owner account is separate from every ordinary investigation account. The older `ATLAS_ACCESS_MODE=legacy` remains compatible, though shared API-token access is not protected by MFA; use `ATLAS_ACCESS_MODE=users` for individual-user MFA enforcement.

## Installation and safe rollout

1. Back up the PostgreSQL database with `scripts.backup_restore backup`, verify the manifest, and run an isolated `drill`. Save a secure copy outside your Git repository.
2. Apply the Git patch to the v0.30.5 source on a new feature branch. Run `python3 make_frontend.py --check`, `python3 -m pytest -q tests`, and `python3 tests/browser_mfa_security_smoke.py`.
3. Generate a random independent encryption key with `python3 -m scripts.mfa_key`. Save the entire `ATLAS_MFA_ENCRYPTION_KEY=...` value in the private `.env` file. Do not use your API token or owner password as this encryption key.
4. Set `.env` permissions to `chmod 600 .env`, run `python3 -m scripts.local_preflight --env-file .env`, then `docker compose config --quiet`. The key is passed only to the web service; workers and scheduler do not require it.
5. Rebuild with `docker compose up --build -d --force-recreate web worker scheduler` and check `docker compose ps`, `/api/ready`, and `docker compose exec -T web python -m alembic current`. The migration head is **0013**. Check the owner/user login flow before enrolling MFA.
6. Sign into `/admin` with your usual owner password. Use **Set up authenticator**; manually enter the displayed Base32 secret in your TOTP app and confirm the current six-digit code. Record all ten recovery codes securely. The confirmation revokes all existing owner sessions. You must sign in again with password **and a fresh authenticator code** (or one unused recovery code).
7. If user mode is enabled, sign into Atlas as the desired user. Open **Account security / MFA** or `/account` to enroll that account separately. Confirming enrollment revokes that user's existing sessions. Other accounts are unaffected.
8. Verify that password-only login now fails for enrolled accounts and that the owner security dashboard shows MFA status, enrolled-user counts, session inventory and audit events. The UI never redisplays recovery codes once dismissed.
9. Commit the maintained source files **including the new migration and generated `app/static/index.html`**, push the feature branch, and merge only after PostgreSQL, Docker, security, and browser CI pass.

**Important:** Save `ATLAS_MFA_ENCRYPTION_KEY` securely *separately from the database archive*. The backup tool only copies PostgreSQL data, not private `.env` secrets. Losing the key makes encrypted authenticators unreadable. Export/restore testing must include a securely handled key backup. Store recovery codes in a secure password manager, not on the Atlas investigation graph, in Git, or in screenshots.

## MFA behavior and limits

- TOTP uses RFC 6238 SHA-1, 30-second steps, six digits, and a ±1 step clock-skew allowance. It rejects a TOTP code already consumed for a previous successful sign-in or sensitive MFA operation. After enrollment, wait for the **next code** to sign in; the confirmation code is intentionally marked used.
- Secrets are encrypted at rest with Fernet under `ATLAS_MFA_ENCRYPTION_KEY`, which must be protected like a master key. There is no hosted recovery, email reset, or external authenticator service.
- Ten cryptographically random recovery codes are created when MFA is confirmed. Only SHA-256 digests are stored; each code is single-use, consumed atomically, and never shown again. Rotating codes invalidates all earlier codes and requires an existing factor.
- MFA disablement requires an authenticated session, its CSRF token, and a valid current authenticator/recovery code. It also revokes sessions. Owner-initiated reset of another user's MFA requires fresh owner password confirmation and the owner's second factor if enrolled; it revokes that user's sessions and records an audit event.
- Owner sessions have a two-hour absolute lifetime; individual user sessions have an eight-hour absolute lifetime. Both now expire after **30 minutes of inactivity**, independently of absolute lifetime. Cookies remain HttpOnly/SameSite Strict; Secure should be on under correctly configured HTTPS. Active sessions are shown in the owner portal and individual user account page.
- Reusing the shared API token in `ATLAS_ACCESS_MODE=legacy` bypasses individual-user MFA because legacy access is a separate authentication mechanism. For per-account policy use `ATLAS_ACCESS_MODE=users`, not `legacy`.
- Failed login events are recorded in the existing audit table without secrets or user-provided OTP. IP throttling is currently per-process/in-memory; it is **not** a distributed brute-force defense. This deployment remains local-first and has not received an independent security assessment.
- This release does not implement mandatory enrollment enforcement, hardware passkeys, SSO, an SMTP recovery service, or multi-tenant administration. It does not make the platform suitable for public Internet exposure without additional HTTPS, reverse-proxy and security review.

## Lost-device and emergency recovery

Use an unused recovery code at the usual login prompt. A successful recovery login can regenerate a new code set in the MFA section.

If a staff member loses both the authenticator and all recovery codes, the owner can sign in to `/admin`, then use **Reset user MFA**. This action requires the owner's current password and, if owner MFA is enabled, an owner authenticator/recovery code; it invalidates the staff member's sessions. Staff must re-enroll and save new recovery codes.

If the owner loses the authenticator and recovery codes, the **local operator with Docker-console access and the owner password** can execute:

```bash
docker compose exec -it web python -m app.mfa_emergency_reset
```

Type `RESET OWNER MFA` and then the owner password when prompted. This clears only the owner factor, revokes all owner sessions, and writes an audit event. It does not delete users or investigations. This is a deliberately local break-glass tool, **not an HTTP API endpoint**. Back up the database before running it. Immediately sign back into `/admin` and re-enroll. Console access to the Atlas database and environment is privileged and must be protected.

If the encryption key is lost, the local owner reset remains usable because it does not decrypt old credentials; subsequently staff credentials can be reset from the owner portal. This is a recovery of access, not a recovery of the original TOTP seeds.

## Testing and investigation integrity

Tests cover password-only denial, invalid factor, one-time recovery consumption, session revocation, cross-role isolation, owner/user MFA enrollment, inactivity expiry, and migration `0012 → 0013 → 0012`. The Chromium smoke uses simulated browser network calls through a disposable FastAPI database and does not require external providers. Login and MFA activity must not modify investigation graph content. The existing PostgreSQL integration tests require a disposable `atlas_test` database in CI.
