# Atlas private browser pilot

Use synthetic cases and separate staging credentials. The staging web port binds
to loopback and PostgreSQL stays inside the staging Compose network. Existing
single-operator staging configurations default to legacy access.

## Local rehearsal

1. Run `python3 -m scripts.init_staging_env` if `.env.staging` does not exist.
   Keep the file at mode 0600 and retain existing staging credentials.
2. From the Atlas virtual environment, run `python -m scripts.admin_password`
   and `python -m scripts.mfa_key`. Store the two values in `.env.staging`
   with the staging names below. Keep a separate protected copy of the MFA key.
   Never paste these values into a GitHub issue or a chat.
3. Check and start staging with `bash scripts/staging.sh check` and
   `bash scripts/staging.sh up`. Startup verifies a staging database dump before
   rebuilding the application. Open http://127.0.0.1:18080 and confirm the
   instance version using `bash scripts/staging.sh smoke`.

```dotenv
ATLAS_STAGING_ACCESS_MODE=users
ATLAS_STAGING_ADMIN_ENABLED=1
ATLAS_STAGING_ADMIN_PASSWORD_HASH=<owner password hash>
ATLAS_STAGING_MFA_ENCRYPTION_KEY=<MFA storage key>
ATLAS_STAGING_ADMIN_COOKIE_SECURE=0
```

Use the Owner portal at `/admin` to create a pilot analyst and a restricted
user. Create two synthetic cases and assign access to only one of them. Sign in
as the analyst, enroll MFA in Account security, and confirm that the next
sign-in requires the code. Open the assigned case and save, refresh, and reopen
a scenario draft. Sign in as the restricted user in a separate browser profile
and confirm that the unassigned case cannot be opened by direct URL or listed.
Record results without credentials or recovery codes.

Run `bash scripts/staging.sh backup` and use its printed path with
`bash scripts/staging_restore_drill.sh PATH_TO_DUMP`. The restore targets a
disposable Compose project. Use `bash scripts/staging.sh down` to stop the
rehearsal and retain its database.

## Second-device pilot

Use a private staging host with a private HTTPS gateway that can reach the
loopback web port. Select the gateway and hostname before remote rollout.
Keep the raw Atlas and database ports private. Set
`ATLAS_STAGING_ADMIN_COOKIE_SECURE=1` for the HTTPS pilot and rerun the
acceptance checks from a second device. Use the existing immutable-image
deployment and rollback workflow in [Private staging](PRIVATE_STAGING_V027.md).
