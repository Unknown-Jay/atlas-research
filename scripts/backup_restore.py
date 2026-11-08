"""Offline-first backup validation and isolated PostgreSQL restore drills.

Usage:
  python3 -m scripts.backup_restore backup
  python3 -m scripts.backup_restore verify --archive ~/Atlas_Backups/<name>.dump
  python3 -m scripts.backup_restore drill --archive ~/Atlas_Backups/<name>.dump

No command restores into the live Atlas database. The drill uses a disposable,
network-isolated PostgreSQL container with its own anonymous data volume.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import time
import uuid

MANIFEST_VERSION = 1
POSTGRES_IMAGE = 'postgres:16-alpine'
NAME_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
SHA256_PATTERN = re.compile(r'^[0-9a-f]{64}$')
ROOT = Path(__file__).resolve().parents[1]


class BackupError(RuntimeError):
    """An operation could not complete safely."""


def _run(args: list[str], *, check: bool = True, timeout: int = 180) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupError(f'External tool unavailable or timed out: {args[0]}') from exc
    if check and result.returncode:
        # Avoid echoing arbitrary database content or secrets from process output.
        operation = args[0]
        if args[0] == 'docker' and len(args) > 1:
            if args[1] == 'run':
                operation = 'docker disposable-container launch'
            elif args[1] == 'exec' and len(args) > 3:
                if args[3] == 'pg_restore':
                    operation = 'docker pg_restore'
                elif args[3] == 'psql':
                    statement = args[-1]
                    if 'SELECT version_num FROM alembic_version' in statement:
                        operation = 'docker restored-revision query'
                    elif 'SELECT (SELECT count(*) FROM projects)' in statement:
                        operation = 'docker restored-record-count query'
                    else:
                        operation = 'docker psql'
        raise BackupError(f'External command failed ({operation}, exit {result.returncode})')
    return result


def _prepare_directory(value: str | Path) -> Path:
    directory = Path(value).expanduser().resolve()
    if directory == ROOT or ROOT in directory.parents:
        raise BackupError('Store backups outside the Atlas source repository')
    if directory.exists() and not directory.is_dir():
        raise BackupError('Backup destination is not a directory')
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    return directory


def _checksum(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    length = 0
    with path.open('rb') as stream:
        if stream.read(5) != b'PGDMP':
            raise BackupError('Not a PostgreSQL custom-format archive (PGDMP header missing)')
        stream.seek(0)
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            length += len(chunk)
            digest.update(chunk)
    return length, digest.hexdigest()


def _dump_to_file(command: list[str], destination: Path) -> None:
    # Redirect stdout directly to disk; archive contents never enter the shell
    # command line, and the process cannot buffer a large investigation in RAM.
    fd = os.open(str(destination), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, 'wb') as output:
            try:
                result = subprocess.run(command, stdout=output, stderr=subprocess.PIPE,
                                        timeout=3600, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise BackupError('Database dump command unavailable or timed out') from exc
            if result.returncode:
                raise BackupError(f'pg_dump failed (exit {result.returncode}); no backup retained')
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def backup(*, output_dir: str | Path, name: str | None = None,
           compose_project: str | None = None) -> tuple[Path, Path]:
    directory = _prepare_directory(output_dir)
    if name is None:
        name = datetime.now(timezone.utc).strftime('atlas_%Y%m%d_%H%M%S_') + secrets.token_hex(3)
    if not NAME_PATTERN.fullmatch(name):
        raise BackupError('Backup name must use only letters, numbers, hyphens and underscores (max 64)')
    archive = directory / f'{name}.dump'
    manifest_path = directory / f'{name}.manifest.json'
    if manifest_path.exists() or archive.exists():
        raise BackupError('Backup name already exists; refusing overwrite')
    command = ['docker', 'compose']
    if compose_project:
        if not NAME_PATTERN.fullmatch(compose_project):
            raise BackupError('Invalid Docker Compose project name')
        command.extend(['-p', compose_project])
    command.extend(['exec', '-T', 'db', 'pg_dump', '-U', 'atlas', '-d', 'atlas',
                    '--format=custom', '--no-owner', '--no-privileges'])
    try:
        _dump_to_file(command, archive)
        length, digest = _checksum(archive)
        if length < 16:
            raise BackupError('Database dump is unexpectedly short')
        manifest = {
            'manifest_version': MANIFEST_VERSION,
            'format': 'postgresql-custom-pgdump',
            'archive_name': archive.name,
            'created_at_utc': datetime.now(timezone.utc).isoformat(),
            'bytes': length,
            'sha256': digest,
        }
        fd = os.open(str(manifest_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(manifest, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        archive.unlink(missing_ok=True)
        manifest_path.unlink(missing_ok=True)
        raise
    return archive, manifest_path


def verify(archive_path: str | Path) -> dict:
    requested = Path(archive_path).expanduser()
    requested_manifest = requested.with_suffix('.manifest.json')
    if requested.is_symlink() or requested_manifest.is_symlink():
        raise BackupError('Symlinked backup files are not supported')
    archive = requested.resolve()
    if archive.suffix != '.dump':
        raise BackupError('Expected a .dump archive')
    manifest_path = archive.with_suffix('.manifest.json')
    if not archive.is_file() or not manifest_path.is_file():
        raise BackupError('Both .dump and matching .manifest.json files are required')
    if archive.is_symlink() or manifest_path.is_symlink():
        raise BackupError('Symlinked backup files are not supported')
    if manifest_path.stat().st_size > 64 * 1024:
        raise BackupError('Manifest is unexpectedly large')
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise BackupError('Invalid backup manifest') from exc
    if not isinstance(manifest, dict) or manifest.get('manifest_version') != MANIFEST_VERSION:
        raise BackupError('Unsupported manifest version')
    if manifest.get('format') != 'postgresql-custom-pgdump' or manifest.get('archive_name') != archive.name:
        raise BackupError('Manifest does not describe this archive')
    if not isinstance(manifest.get('bytes'), int) or manifest['bytes'] < 16:
        raise BackupError('Invalid archive size in manifest')
    if not isinstance(manifest.get('sha256'), str) or not SHA256_PATTERN.fullmatch(manifest['sha256']):
        raise BackupError('Invalid SHA-256 in manifest')
    length, digest = _checksum(archive)
    if length != manifest['bytes'] or not secrets.compare_digest(digest, manifest['sha256']):
        raise BackupError('Backup integrity mismatch: archive bytes differ from manifest')
    return manifest


def drill(archive_path: str | Path, *, readiness_timeout: int = 60) -> dict[str, str | int]:
    """Restore into an ephemeral PostgreSQL container, never the live database."""
    verify(archive_path)
    archive = Path(archive_path).expanduser().resolve()
    if ',' in str(archive):
        raise BackupError('Comma in backup path is unsupported by Docker --mount')
    name = 'atlas-restore-drill-' + uuid.uuid4().hex[:12]
    disposable_password = secrets.token_urlsafe(32)
    launch = [
        'docker', 'run', '--detach', '--name', name,
        '--network', 'none', '--label', 'org.atlas.recovery-drill=true',
        '--mount', f'type=bind,source={archive},target=/atlas.dump,readonly',
        '--mount', 'type=volume,target=/var/lib/postgresql/data',
        '-e', 'POSTGRES_USER=atlas', '-e', f'POSTGRES_PASSWORD={disposable_password}',
        '-e', 'POSTGRES_DB=atlas_drill',
        POSTGRES_IMAGE,
    ]
    started = False
    try:
        _run(launch, timeout=180)
        started = True
        deadline = time.monotonic() + readiness_timeout
        while True:
            ready = _run(['docker', 'exec', name, 'pg_isready', '-h', '127.0.0.1', '-U', 'atlas', '-d', 'atlas_drill'],
                         check=False, timeout=10)
            if ready.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise BackupError('Disposable PostgreSQL did not become ready')
            time.sleep(1)
        _run(['docker', 'exec', name, 'pg_restore', '--single-transaction',
              '--exit-on-error', '--no-owner', '--no-privileges',
              '-U', 'atlas', '-d', 'atlas_drill', '/atlas.dump'], timeout=3600)
        revision = _run(['docker', 'exec', name, 'psql', '-X', '-q', '-A', '-t',
                         '-v', 'ON_ERROR_STOP=1', '-U', 'atlas', '-d', 'atlas_drill',
                         '-c', 'SELECT version_num FROM alembic_version'], timeout=30).stdout.strip()
        if not revision or '\n' in revision:
            raise BackupError('Restored database has no valid Alembic revision')
        rows = _run(['docker', 'exec', name, 'psql', '-X', '-q', '-A', '-t',
                     '-v', 'ON_ERROR_STOP=1', '-U', 'atlas', '-d', 'atlas_drill',
                     '-c', 'SELECT (SELECT count(*) FROM projects), '
                           '(SELECT count(*) FROM nodes), '
                           '(SELECT count(*) FROM edges), '
                           '(SELECT count(*) FROM evidence_checkpoints)'], timeout=30).stdout.strip()
        parts = rows.split('|')
        if len(parts) != 4 or not all(p.isdecimal() for p in parts):
            raise BackupError('Could not validate restored evidence record counts')
        return {'revision': revision, 'projects': int(parts[0]), 'nodes': int(parts[1]),
                'edges': int(parts[2]), 'checkpoints': int(parts[3])}
    finally:
        if started:
            # Forced container removal also deletes the anonymous data volume.
            # The live Compose services and named postgres_data volume are never touched.
            _run(['docker', 'rm', '-f', '-v', name], check=False, timeout=30)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('backup', help='Create a private, consistent PostgreSQL custom dump')
    create.add_argument('--output-dir', default=str(Path.home() / 'Atlas_Backups'))
    create.add_argument('--name', help='Optional unique basename (without .dump)')
    create.add_argument('--compose-project', help='Optional docker compose -p project name')
    check = commands.add_parser('verify', help='Check dump header, size and SHA-256 manifest')
    check.add_argument('--archive', required=True)
    restore = commands.add_parser('drill', help='Test restore in a disposable network-isolated database')
    restore.add_argument('--archive', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'backup':
            archive, manifest_path = backup(output_dir=args.output_dir, name=args.name,
                                            compose_project=args.compose_project)
            print(f'Backup created: {archive}')
            print(f'Integrity manifest: {manifest_path}')
        elif args.command == 'verify':
            result = verify(args.archive)
            print(f'Backup verified: {result["archive_name"]} ({result["bytes"]} bytes, SHA-256 matches)')
        else:
            result = drill(args.archive)
            print('Disposable restore drill passed: '
                  f'Alembic {result["revision"]}; projects={result["projects"]}; '
                  f'nodes={result["nodes"]}; edges={result["edges"]}; '
                  f'checkpoints={result["checkpoints"]}')
    except (BackupError, OSError) as exc:
        print(f'Atlas backup/recovery: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
