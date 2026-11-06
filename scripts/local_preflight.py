"""Validate local Docker credentials and safe defaults without printing secrets.

Run before `docker compose up --build -d`:
  python3 -m scripts.local_preflight --env-file .env

Does not open network connections or change the database.
"""
import argparse
from pathlib import Path
import stat

from scripts.staging_preflight import read_env


def validate(env: dict[str, str]) -> list[str]:
    password = env.get('POSTGRES_PASSWORD', '')
    token = env.get('ATLAS_API_TOKEN', '')
    if len(password) < 24 or len(token) < 24:
        raise ValueError('Set independent PostgreSQL and API secrets of at least 24 characters')
    if password == token:
        raise ValueError('PostgreSQL and API credentials must be different')
    if any(s.lower().startswith(('replace_with', 'your_', 'changeme')) for s in (password, token)):
        raise ValueError('Replace example secrets with randomly generated credentials')
    try:
        limit = int(env.get('ATLAS_MAX_API_BODY_BYTES', '16777216'))
    except ValueError as exc:
        raise ValueError('ATLAS_MAX_API_BODY_BYTES must be a number') from exc
    if not 65536 <= limit <= 67108864:
        raise ValueError('ATLAS_MAX_API_BODY_BYTES must be between 65536 and 67108864')
    notices = []
    if env.get('ATLAS_MONITORING_ENABLED', '0') == '1':
        notices.append('Unattended monitoring is enabled and may contact providers')
    if env.get('ATLAS_ALLOW_BILLABLE_LOOKUPS', '0') == '1':
        notices.append('Billable provider requests are enabled')
    if env.get('ATLAS_AI_PROVIDER', 'off').lower() not in ('off', 'none', ''):
        notices.append('Optional AI model provider is enabled; use may incur costs or send data externally')
    return notices


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', default='.env')
    args = parser.parse_args()
    path = Path(args.env_file)
    try:
        env = read_env(path, require_private=False)
        notes = validate(env)
    except ValueError as error:
        parser.exit(2, f'Atlas local preflight: {error}\n')
    if path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        notes.insert(0, 'Restrict local credential file permissions: chmod 600 .env')
    print('Local deployment preflight passed; no secrets displayed.')
    for notice in notes:
        print('NOTICE:', notice)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
