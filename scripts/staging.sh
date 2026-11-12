#!/usr/bin/env bash
# Isolated LOCAL staging; never touches your existing Compose project or its volumes.
set -euo pipefail
cd "$(dirname "$0")/.."
env_file=.env.staging
command_name="${1:-help}"
compose() {
  # Host shell exports must not override the separate staging credential file.
  env -u POSTGRES_PASSWORD -u ATLAS_API_TOKEN -u ATLAS_STAGING_IMAGE \
      -u ATLAS_STAGING_PORT -u ATLAS_MONITORING_ENABLED -u ATLAS_ALLOW_BILLABLE_LOOKUPS \
      -u ATLAS_STAGING_ACCESS_MODE -u ATLAS_STAGING_ADMIN_ENABLED \
      -u ATLAS_STAGING_ADMIN_PASSWORD_HASH -u ATLAS_STAGING_ADMIN_COOKIE_SECURE \
      -u ATLAS_STAGING_MFA_ENCRYPTION_KEY \
      docker compose -p atlas-staging --env-file "$env_file" \
    -f deploy/compose.staging.yaml -f deploy/compose.staging.local.yaml "$@"
}
case "$command_name" in
  up|check|ps|logs|smoke|backup|verify-backup|down)
    python3 scripts/staging_preflight.py --env-file "$env_file" --mode local >/dev/null
    ;;
  *)
    echo "Usage: bash scripts/staging.sh {check|up|ps|logs|smoke|backup|verify-backup FILE|down}" >&2
    exit 2
    ;;
esac
case "$command_name" in
  check)
    compose config --quiet
    echo "Staging Compose configuration validated."
    ;;
  up)
    compose up -d --wait db
    bash "$0" backup
    compose up --build -d
    bash "$0" smoke
    ;;
  ps) compose ps ;;
  logs) compose logs --tail=100 web worker scheduler ;;
  down)
    compose down  # Never delete PostgreSQL volumes as part of a normal stop.
    ;;
  smoke)
    port=$(python3 scripts/staging_preflight.py --env-file "$env_file" --print-port)
    ready=0
    for _ in $(seq 1 45); do
      if curl --fail --silent --max-time 3 "http://127.0.0.1:${port}/api/ready" >/dev/null; then ready=1; break; fi
      sleep 2
    done
    if [[ "$ready" -ne 1 ]]; then
      echo "Staging web readiness FAILED; inspect bash scripts/staging.sh logs" >&2
      exit 1
    fi
    curl --fail --silent --show-error "http://127.0.0.1:${port}/api/health"
    echo
    running="$(compose ps --services --status running)"
    for service in db web worker scheduler; do
      if ! printf '%s\n' "$running" | grep -Fxq "$service"; then
        echo "Staging service not running: $service" >&2
        exit 1
      fi
    done
    echo "All four isolated staging services are running."
    ;;
  backup)
    umask 077
    mkdir -p backups/staging
    chmod 700 backups/staging
    filename="backups/staging/atlas-staging-$(date -u +%Y%m%dT%H%M%SZ).dump"
    if [[ -e "$filename" ]]; then echo "Backup already exists" >&2; exit 1; fi
    partial="${filename}.partial"
    trap 'rm -f "$partial"' EXIT
    compose exec -T db pg_dump -U atlas -d atlas -Fc > "$partial"
    test -s "$partial"
    compose exec -T db pg_restore --list < "$partial" >/dev/null
    mv "$partial" "$filename"
    trap - EXIT
    echo "Staging backup: $filename"
    ;;
  verify-backup)
    if [[ $# -ne 2 || ! -s "$2" ]]; then echo "Usage: bash scripts/staging.sh verify-backup FILE" >&2; exit 2; fi
    compose exec -T db pg_restore --list < "$2" > /dev/null
    echo "Backup archive catalog is valid (not a full restore test)."
    ;;
esac
