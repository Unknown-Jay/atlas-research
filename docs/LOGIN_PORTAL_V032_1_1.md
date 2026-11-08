# Atlas Research v0.32.1.1 — Branded Sign-In & Server-Side UI Gate

## Intent and security boundary

A new standalone, Atlas-branded `/login` page accepts **individual Atlas user credentials** and an optional MFA/recovery code. It uses the existing `POST /api/access/login` endpoint, its rate limiter, the established password verifier, and the existing revocable session database. No new authentication bypass or password store is added.

**Server-side enforcement:** with `ATLAS_ACCESS_MODE=users`, guests requesting `/`, the owner administration HTML and assets (`/admin`), account HTML/assets (`/account`), or interactive API docs are redirected to `/login` before private UI bytes are returned. The existing investigation APIs still enforce their individual-session/project-grant/CSRF checks; hiding the UI is not used as authorization. The public page and its CSS/JS/SVG contain no investigation data and ship with a restrictive Content Security Policy. Health/readiness and the public login endpoints retain their existing semantics.

**Important deployment prerequisite:** This release's protected login experience is active only when `ATLAS_ACCESS_MODE=users`, with owner administration enabled and at least one owner-provisioned individual user. Legacy single-operator mode continues unchanged for compatibility with older deployments/tests; **do not describe a legacy deployment as having a protected UI or use unprotected legacy mode to serve untrusted clients**. `ATLAS_API_TOKEN` alone does not create a user-mode browser session and cannot bypass the new HTML gate.

To migrate into individual-user mode, first enable and configure owner administration in legacy mode, provision at least one operator with project grants, and then set `ATLAS_ACCESS_MODE=users` in the appropriate deployment configuration. Do not switch without a provisioned user; there is no public self-registration or owner password reset link on `/login`.

## Cookie migration

In earlier versions, the individual-access cookie was scoped to `/api`. It is now scoped to `/` so the server can validate the session before returning the home page. A new successful login clears the previous `/api` cookie and sets the new root-scoped cookie. Logout clears both scopes. Cookies remain HttpOnly, SameSite=Strict, and Secure when HTTPS is in use; sessions still expire, idle out, and become invalid on account disable, password change, MFA policy changes, or explicit revocation. Existing users may need to sign in again after deployment.

## UX

- Deep navy, cyan, and blue styling aligned with Atlas's workbench.
- Locally bundled SVG world map with network arcs and understated code-style HUD labels; no “Global AI Network” / “Cyber Intelligence Map” text.
- Pointer-reactive, purely decorative data particles rendered locally on Canvas; capped device pixel ratio, reduced-motion support, no background analytics or external scripts.
- Username, password, and optional authenticator/recovery-code fields; accessible form controls, errors and focus states; no fake password-recovery service.
- A signed-in **Sign out** button appears in the Atlas database-project panel. The **owner administration link remains inside Atlas**, where it already appeared, and the owner login/API uses its separate owner credentials and authorization controls.

## Verification

1. Inspect the running container's configured mode: `docker compose exec -T web python -c "from app.access_control import access_mode; print(access_mode())"` (expected: `users`).
2. In a fresh private/incognito window visit `/`: it must redirect to `/login`. Neither the Atlas graph interface nor `/admin` or `/account` content may appear.
3. Verify successful staff login returns to `/`, invalid credentials do not expose account existence, optional MFA still works, and a disabled account or logout returns to the login screen.
4. Verify an authenticated analyst still sees the owner administration entry inside Atlas (only if owner portal is enabled), and that owner operations still demand the separate owner sign-in.
5. Check responsive layout and reduced-motion preference; all login assets must be served locally.
6. Run `python3 -m pytest -q tests/test_login_gate.py tests/test_user_access.py tests/test_owner_admin.py` and then `python3 -m pytest -q tests`.
7. With the development server running in user mode, run `python3 tests/browser_login_screen_smoke.py`. Also run the existing `tests/browser_user_access_smoke.py`, monitoring and case smoke tests. Run GitHub Actions before calling the release complete.

No database migration is required for v0.32.1.1; migration head stays **0024**. Take and verify a database backup and complete an isolated restore drill before deployment as normal.
