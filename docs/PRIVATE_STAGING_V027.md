# Atlas Research v0.27 — Private Staging & Deployment

This release adds **infrastructure only**. Existing research tools, API schemas, database migrations and Blacksite styling are unchanged. `app.version` is now `0.27.0`.

## What is private by default?

- A **second Compose project** named `atlas-staging`, isolated from the usual `atlas-research` development project. It has its own `staging_postgres_data` named volume, database password and API token.
- Staging publishes the web service **only on `127.0.0.1:18080`** (configurable). PostgreSQL publishes **no host port**. On a remote Linux host use **SSH port forwarding**; do not forward a public HTTP port.
- Staging disables unattended monitoring, paid lookups, line-type intelligence, and AI. It also intentionally does not pass any production provider credentials to containers.
- Both staging and the existing local application can run simultaneously.
- `scripts/staging_preflight.py` checks credentials (length, uniqueness, placeholder values, comparison to development credentials), file permissions, and safe optional features.
- No live investigations are copied. **Use disposable/synthetic investigations on staging.**

This remains a **single-operator token application**, NOT a multi-user authorization system. SSH and firewall controls are necessary; don't publish the web port on the public internet. Docker membership is effectively root-level access to the host.

## A. Run an isolated local staging environment on your Mac

From your Atlas repository:

```bash
cd ~/Archive/Atlas_Research/atlas-research-phase4
python3 -m scripts.init_staging_env
```

This command generates two independent high-entropy secrets and writes `.env.staging` with mode `0600`, without displaying either secret. It refuses to overwrite an existing file. Alternatively, copy `.env.staging.example`, set permissions to `0600`, and supply your own independent secrets. Keep the disabling flags as provided. Do not share the secrets or commit `.env.staging`.

```bash
python3 scripts/staging_preflight.py --env-file .env.staging
bash scripts/staging.sh check
bash scripts/staging.sh up
bash scripts/staging.sh ps
```

Open **http://127.0.0.1:18080** (your original Atlas continues at `http://127.0.0.1:8000`). Staging has its **own empty database**. Its bearer token is the new token in `.env.staging`, not the token from `.env`.

The preflight/Compose check requires Docker Compose v2. `up` builds locally from the repository. Staging's worker and scheduler run but the scheduler does not perform unattended checks by default.

For a quick smoke test and logs:

```bash
bash scripts/staging.sh smoke
bash scripts/staging.sh logs
```

Back up staging:

```bash
bash scripts/staging.sh backup
```

The backup path printed by the script is under `backups/staging/`. Verify its catalog and exercise a **full restore in a disposable Docker project** (never in your real staging database):

```bash
bash scripts/staging.sh verify-backup backups/staging/REPLACE_WITH_ACTUAL_FILENAME.dump
bash scripts/staging_restore_drill.sh backups/staging/REPLACE_WITH_ACTUAL_FILENAME.dump
```

The restore drill removes only its own `atlas-staging-drill-<pid>` containers and volume. The catalog check alone is not a full disaster-recovery test.

Stop staging without deleting data:

```bash
bash scripts/staging.sh down
```

**Never use `down -v`** for the real development or staging projects. `docker compose -p atlas-staging ...` is intentional: it protects existing `postgres_data` volumes.

## B. Optional private Linux remote staging

**No server purchase is required to use the local staging above.** For remote staging, provision a private Linux VM or VPS with Docker Engine and the Compose plugin. Restrict inbound access to SSH; keep ports 8000, 18080 and 5432 blocked at the host firewall/cloud firewall. Follow the server vendor's instructions for Docker installation, SSH hardening, security updates, and backup storage.

Create a dedicated Linux operator account with access to Docker. Protect this account and do not expose the Docker socket over TCP.

On the server create:

```text
~/atlas-staging/
├── .env.staging                # generated on the server, chmod 600
├── .atlas-staging-image.env    # generated after a successful deployment
├── deploy/compose.staging.yaml
├── scripts/staging_preflight.py
├── scripts/staging_remote_deploy.sh
└── backups/staging/
```

Copy `scripts/init_staging_env.py` to the server once during initial host setup and run `python3 ~/atlas-staging/scripts/init_staging_env.py --output ~/atlas-staging/.env.staging` to generate new random credentials on the SERVER (or create them securely yourself). Set `ATLAS_STAGING_PORT=18080`. Do not copy your local development `.env` or personal research database. The `ATLAS_STAGING_IMAGE` stored in `.env.staging` may initially be the example local tag: the deployment script will override it with an immutable GHCR digest. The saved image reference is later placed in `.atlas-staging-image.env`.

For private repositories, the server must first authenticate to GHCR with **read-only package permissions**. Use an account-scoped token with `read:packages` (or another supported registry credential) and `docker login ghcr.io` on the SERVER. Do not paste this credential into ChatGPT or commit it. Configure the repository package access if required.

To access staging from your Mac, establish an SSH tunnel:

```bash
ssh -N -L 18080:127.0.0.1:18080 STAGING_USER@STAGING_HOST
```

Then browse to `http://127.0.0.1:18080` on your Mac. This HTTP service is protected by the SSH tunnel and the separate Atlas token. For institutional use, prefer an audited private VPN or access gateway instead of simply making the port public.

## C. Build and deploy immutable images via GitHub Actions

Two **manually dispatched** workflows are included:

1. **Atlas staging image (manual publish)** — only operates from `main`. It runs the frontend check and Python tests, builds the Docker image, pushes a SHA-tagged image to GHCR, and prints the immutable `ghcr.io/owner/repo@sha256:...` reference in the job summary.
2. **Atlas staging deployment (manual approval)** — requires an explicitly entered immutable digest and a private Linux host. It runs from `main`, uploads the staging Compose files and scripts, asks the server to pull the image, creates a pre-deployment database dump, starts services, verifies readiness, and records the deployed image reference.

Create the following secrets for the **staging** GitHub Environment or repository (depending on your plan/organization policies):

```text
ATLAS_STAGING_HOST
ATLAS_STAGING_USER
ATLAS_STAGING_SSH_KEY
ATLAS_STAGING_KNOWN_HOSTS
```

`ATLAS_STAGING_KNOWN_HOSTS` must contain the server's pinned SSH host key, **verified against the fingerprint shown in the VPS provider's trusted console or other out-of-band source**. Do not blindly trust the result of `ssh-keyscan` inside CI. Add environment reviewers if the features are available for your repository plan; otherwise both workflows remain manual and are restricted to `main` by job conditions.

The deploy workflow accepts the `image_ref` produced by the publish workflow. The staging host's `.env.staging` is created separately and is NEVER copied to GitHub Actions. **Automatic deploy-on-push is intentionally not implemented.**

### Deploying manually on the server

Once the repository assets are installed on the server, with its own `.env.staging` created and GHCR login completed, run:

```bash
bash ~/atlas-staging/scripts/staging_remote_deploy.sh ghcr.io/OWNER/REPO@sha256:REAL_DIGEST
```

Replace the image with the real 64-character SHA-256 manifest digest. The deploy script refuses a mutable `latest` tag. To inspect the currently selected image after successful deployment:

```bash
cd ~/atlas-staging
docker compose -p atlas-staging --env-file .env.staging --env-file .atlas-staging-image.env \
  -f deploy/compose.staging.yaml ps
```

## D. Backup, failure and rollback policy

- **Before each remote deployment:** `pg_dump` creates a staging-only PostgreSQL custom-format archive. Its catalog is parsed with `pg_restore --list`.
- **On failure:** the workflow stops and reports a readiness error. It does **not** automatically downgrade the image or restore the database, because an Alembic schema migration may be incompatible with an older image. Investigate logs and migration state first.
- **Recovery:** use the retained dump and a disposable restore drill. Restore the actual staging database only after deliberately deciding to replace it and preserving the current state. The operator is responsible for secure off-host backup copies and retention.
- **Health:** `GET /api/ready` tests DB access; `GET /api/health` reports the app version. The `worker` and `scheduler` must also appear running in `docker compose ps`.
- **Secrets:** `.env.staging` is ignored by Git and the Docker build context. Docker environment variables remain visible to sufficiently privileged host/container administrators; this is not hardware-backed secret management.
- **Availability:** staging is not a production SLA, nor is it configured for multi-user use, automated rollbacks, or high availability.

## E. Verification matrix

| Verification | Environment | Status before your own rollout |
|---|---|---|
| Python regression tests and staging preflight tests | Local | Runnable now |
| Frontend byte-for-byte build | Local | Runnable now |
| Compose configuration + four staging services + local health | CI/macOS Docker | Must run with Docker |
| Disposable database restore drill | Docker | Must run with Docker |
| Image publication and immutable digest | GitHub Actions | Manual, requires package permission |
| Remote SSH deploy and SSH tunnel | Your Linux server | Deferred until you provision one |

## Upgrade compatibility

No database migration is introduced by v0.27. The existing v0.26 Alembic migration chain is reused; a fresh staging DB will be migrated by the web container at startup. The migration runner currently lives in the web container. Moving it to a separate one-shot migration job is a later improvement for production-grade deployment.
