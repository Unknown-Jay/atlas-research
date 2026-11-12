#!/usr/bin/env bash
# Called on a private Linux staging host, manually or by the dispatch-only workflow.
# Deliberately does not auto-roll back after migrations: schema compatibility is not guaranteed.
set -euo pipefail
umask 077
if [[ $# -ne 1 ]]; then
  echo 'Usage: scripts/staging_remote_deploy.sh ghcr.io/owner/repo@sha256:<digest>' >&2
  exit 2
fi
IMAGE_REF="$1"
cd "${ATLAS_STAGING_DIR:-$HOME/atlas-staging}"
[[ -f .env.staging && -f deploy/compose.staging.yaml ]] || {
  echo 'Set up .env.staging and deploy/compose.staging.yaml on the host first.' >&2; exit 2;
}
PORT="$(python3 scripts/staging_preflight.py --env-file .env.staging --mode remote --image "$IMAGE_REF" --print-port)"
export ATLAS_STAGING_IMAGE="$IMAGE_REF"
compose() {
  # The explicit, validated IMAGE_REF is inherited; only credentials/port come from the private env file.
  env -u POSTGRES_PASSWORD -u ATLAS_API_TOKEN -u ATLAS_STAGING_PORT \
      -u ATLAS_MONITORING_ENABLED -u ATLAS_ALLOW_BILLABLE_LOOKUPS \
      -u ATLAS_STAGING_ACCESS_MODE -u ATLAS_STAGING_ADMIN_ENABLED \
      -u ATLAS_STAGING_ADMIN_PASSWORD_HASH -u ATLAS_STAGING_ADMIN_COOKIE_SECURE \
      -u ATLAS_STAGING_MFA_ENCRYPTION_KEY \
      docker compose -p atlas-staging --env-file .env.staging -f deploy/compose.staging.yaml "$@"
}
compose config --quiet
# Pulling before the database backup does not start migrations.
compose pull web worker scheduler
compose up -d --wait db
# Back up the staging DB, never a local development or production DB.
mkdir -p backups/staging
chmod 700 backups/staging
FILE="backups/staging/atlas-staging-predeploy-$(date -u +%Y%m%dT%H%M%SZ).dump"
[[ ! -e "$FILE" ]] || { echo 'Backup name collision' >&2; exit 1; }
partial="${FILE}.partial"
trap 'rm -f "$partial"' EXIT
compose exec -T db pg_dump -U atlas -d atlas -Fc > "$partial"
test -s "$partial"
compose exec -T db pg_restore --list < "$partial" >/dev/null
mv "$partial" "$FILE"
trap - EXIT
echo "Pre-deployment staging backup created: $FILE"
# The web image performs Alembic migrations before serving requests.
compose up --no-build -d web worker scheduler
healthy=0
for _ in $(seq 1 45); do
  if curl --fail --silent --max-time 3 "http://127.0.0.1:${PORT}/api/ready" >/dev/null; then
    healthy=1
    break
  fi
  sleep 2
done
if [[ "$healthy" -ne 1 ]]; then
  echo 'Staging failed readiness after upgrade. Inspect logs and evaluate migration compatibility BEFORE restoring any image.' >&2
  exit 1
fi
running="$(compose ps --services --status running)"
for service in db web worker scheduler; do
  if ! printf '%s\n' "$running" | grep -Fxq "$service"; then
    echo "Staging service is not running: $service" >&2
    exit 1
  fi
done
# Persist only the immutable image reference after a successful readiness check.
printf 'ATLAS_STAGING_IMAGE=%s\n' "$IMAGE_REF" > .atlas-staging-image.env.tmp
chmod 600 .atlas-staging-image.env.tmp
mv .atlas-staging-image.env.tmp .atlas-staging-image.env
echo 'Staging deployment passed readiness. The image reference was saved to .atlas-staging-image.env.'
echo 'Keep the database backup; application image rollback alone may be unsafe following migrations.'
