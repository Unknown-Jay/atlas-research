#!/usr/bin/env bash
# Verify the integrity/catalog readability of a pg_dump -Fc file. Read-only.
set -euo pipefail
if [[ $# -ne 1 ]]; then echo 'Usage: scripts/verify_postgres_backup.sh PATH_TO_BACKUP.dump' >&2; exit 2; fi
file="$1"
if [[ ! -s "$file" ]]; then echo 'Backup missing or empty' >&2; exit 1; fi
# pg_restore -l parses the archive without restoring or modifying any database.
docker compose exec -T db pg_restore --list - < "$file" >/dev/null
echo 'Archive catalog parsed successfully. This is NOT a full restore test.'
