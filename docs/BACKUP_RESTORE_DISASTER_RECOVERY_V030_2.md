# Atlas Research v0.30.2 — Database Backup, Restore Verification & Disaster Recovery

This release introduces a **local, operator-invoked PostgreSQL backup tool** and an
**isolated restore drill**. It does not modify the application database schema or
add automatic scheduled backups. It does not enable an endpoint that can restore
or overwrite the live Atlas database.

## What is protected?

Atlas stores projects, graph records, source records, observations, report inputs,
workflow history, audit events, evidence checkpoints and historical snapshots in
PostgreSQL. A PostgreSQL custom-format dump covers these persisted records in a
consistent snapshot. It does **not** include your private `.env` credentials,
local files outside PostgreSQL, Docker images, or external provider data that was
never saved into Atlas.

**Treat every `.dump` file as sensitive investigation data.** Store backups outside
the source checkout, restrict file permissions, encrypt copies stored off-device,
and never attach a real backup to a GitHub issue or commit it to the repository.
The `.manifest.json` file contains a SHA-256 digest, UTC creation timestamp and
size, but no credentials or investigation labels. A digest is **not encryption or
an independent digital signature**.

## Prerequisites

- Atlas v0.30.2 running with Docker Compose and PostgreSQL 16.
- `docker compose ps` shows the `db` service as healthy.
- Docker Desktop (macOS) or Docker Engine + Compose CLI (Linux).
- Sufficient free disk capacity for both the backup and a disposable restore.
- Run commands from the Atlas repository root in your normal Python environment.

## 1. Create a consistent backup

```bash
python3 -m scripts.backup_restore backup
```

The default location is `~/Atlas_Backups/` (never the repository). The tool creates
a unique `atlas_YYYYMMDD_HHMMSS_<random>.dump` and matching
`atlas_YYYYMMDD_HHMMSS_<random>.manifest.json` with restrictive local permissions.
It streams `pg_dump --format=custom` output directly to disk and aborts without
retaining a partial archive if the dump fails.

For a predictable name:

```bash
python3 -m scripts.backup_restore backup \
  --output-dir "$HOME/Atlas_Backups" --name before_major_upgrade
```

For a Docker Compose stack launched with `-p atlas-ci`, specify
`--compose-project atlas-ci`. Backups always target the `db` service/database
in that selected Compose stack; **double-check the Docker Compose project name**.

## 2. Verify the backup's bytes

```bash
python3 -m scripts.backup_restore verify \
  --archive "$HOME/Atlas_Backups/before_major_upgrade.dump"
```

Verification checks the PostgreSQL custom-format (`PGDMP`) header, expected
archive length and SHA-256 checksum. Both backup and manifest are required.
This detects accidental corruption or alteration **relative to the manifest**,
but someone who can rewrite both files could forge a matching pair. Successful
checksum verification does not guarantee a restorable database.

## 3. Practice restoring without touching Atlas

```bash
python3 -m scripts.backup_restore drill \
  --archive "$HOME/Atlas_Backups/before_major_upgrade.dump"
```

The drill first checks the checksum, then starts a **new disposable `postgres:16-alpine`
container** with `--network none`, no exposed ports, a separate anonymous data
volume, and the verified archive mounted read-only. It restores into a database
named `atlas_drill`, verifies its Alembic revision, checks table accessibility and
reports aggregate project/node/edge/checkpoint counts. The container and its data
volume are removed on success and on restore failures.

The drill **never** runs `pg_restore` against the live Compose `db` service or the
named `postgres_data` volume. It does not transmit investigation content to a
provider. The initial Docker image download, if needed, is managed by Docker,
not the network-isolated drill container.

For confidential investigations, review Docker Desktop's local volume/storage
policies and ensure the host machine is appropriately encrypted.

## 4. Production disaster-recovery procedure

If the live database is damaged or unavailable:

1. **Stop writes and background services.** Preserve the affected volume and
   capture the failure logs; do not run `docker compose down -v`.
2. Locate a recent off-device encrypted backup and its matching manifest.
3. Run **verify** and **drill** as above. Confirm the expected migration revision
   and aggregate record counts; check that the chosen backup predates the incident.
4. Arrange a separate, isolated recovery PostgreSQL volume/stack. Restore the
   verified archive there, never on top of the current production database.
5. Reconcile expected records, provenance checkpoints and application version.
   A database restore can legitimately roll back records written after the dump.
6. After operator approval and a separate rollback plan, cut over Atlas to the
   recovered database and keep the original volume until recovery is confirmed.

This release **does not automate steps 4–6**: production replacement is a
high-risk operation that must be deliberate and performed according to your
deployment topology. No hidden automatic restore or destructive overwrite exists.

## Backup schedule and retention

No recurring job is enabled by this patch. For investigations that change often,
perform a backup before each upgrade and after material evidence collection.
Keep several generations and at least one encrypted off-device copy, with a
restore drill at regular intervals. For production, define your Recovery Point
Objective (RPO) and Recovery Time Objective (RTO) and track whether your actual
backup interval and observed restore time meet those requirements.

## Tests and CI

```bash
python3 -m pytest -q tests/test_backup_restore.py
python3 -m pytest -q tests
python3 make_frontend.py --check
```

The GitHub Docker job performs backup → checksum verification → disposable
restore-drill against the ephemeral CI PostgreSQL database. Other backend tests
mock Docker, never touching a real database. Live backup/drill on your Mac remains
an explicit local verification step.

## Limitations

- **No encryption or remote replication** is supplied by the CLI; protect backup
  files using your own encrypted storage and backup policy.
- **No periodic scheduling** is enabled, and monitoring/AI provider settings are
  unchanged. Backup creation itself makes no third-party intelligence requests.
- The drill validates a complete SQL restore and important schema tables, but not
  semantic correctness of every record or legal-grade chain of custody.
- Atlas currently uses single-operator access; backups are full-database, not
  per-user or per-investigation exports.
- Use matching compatible PostgreSQL tooling for future major-version upgrades;
  this drill currently pins PostgreSQL 16 to match Atlas's Compose database.
