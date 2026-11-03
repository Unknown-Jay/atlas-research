#!/usr/bin/env bash
# Online logical backup of the PostgreSQL service from the Compose configuration.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
backup_dir="${1:-backups}"
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
filename="${backup_dir%/}/atlas-pg-$(date -u +%Y%m%dT%H%M%SZ).dump"
if [[ -e "$filename" ]]; then echo "Backup already exists: $filename" >&2; exit 1; fi
partial="${filename}.partial"
trap 'rm -f "$partial"' EXIT
# -Fc: PostgreSQL custom format. Do not use -t (pseudo TTY) for binary backup.
docker compose exec -T db pg_dump -U atlas -d atlas -Fc > "$partial"
test -s "$partial"
mv "$partial" "$filename"
trap - EXIT
printf 'Backup saved: %s\nSHA256: ' "$filename"
if command -v sha256sum >/dev/null; then sha256sum "$filename"; else shasum -a 256 "$filename"; fi
