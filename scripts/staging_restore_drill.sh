#!/usr/bin/env bash
# FULL restore exercise into a disposable PostgreSQL instance, not real staging.
set -euo pipefail
if [[ $# -ne 1 || ! -s "$1" ]]; then
  echo 'Usage: bash scripts/staging_restore_drill.sh BACKUP_FILE.dump' >&2
  exit 2
fi
backup_file="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
cd "$(dirname "$0")/.."
python3 scripts/staging_preflight.py --env-file .env.staging --mode local >/dev/null
project="atlas-staging-drill-$$"
[[ "$project" == atlas-staging-drill-* ]] || exit 2
compose() {
  env -u POSTGRES_PASSWORD -u ATLAS_API_TOKEN -u ATLAS_STAGING_IMAGE \
      -u ATLAS_STAGING_PORT -u ATLAS_MONITORING_ENABLED -u ATLAS_ALLOW_BILLABLE_LOOKUPS \
      docker compose -p "$project" --env-file .env.staging -f deploy/compose.staging.yaml "$@"
}
# ONLY this disposable project has its volumes removed; this is not atlas-staging.
trap 'compose down --volumes --remove-orphans >/dev/null 2>&1 || true' EXIT
compose up -d --wait db
compose exec -T db pg_restore --list - < "$backup_file" >/dev/null
compose exec -T db pg_restore --no-owner -U atlas -d atlas < "$backup_file"
compose exec -T db psql -U atlas -d atlas -v ON_ERROR_STOP=1 -tAc 'SELECT current_database()' | grep -Fxq atlas
compose exec -T db psql -U atlas -d atlas -v ON_ERROR_STOP=1 -tAc 'SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = '\''public'\''' | grep -Eq '^[1-9][0-9]*$'
echo "Restore drill passed in disposable project: $project"
