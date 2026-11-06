"""Offline safety tests for backup, checksum verification and isolated restore drills."""
import json
import os
from pathlib import Path
import stat
import subprocess

import pytest

from scripts import backup_restore as recovery


DUMP_BYTES = b'PGDMP' + b'fictional-pg-custom-archive-bytes-for-tests'


def make_archive(tmp_path, monkeypatch):
    def fake_dump(command, destination):
        Path(destination).write_bytes(DUMP_BYTES)
        os.chmod(destination, 0o600)
    monkeypatch.setattr(recovery, '_dump_to_file', fake_dump)
    return recovery.backup(output_dir=tmp_path, name='fictional_fixture')


def test_backup_creates_private_manifest_without_exposing_secrets(tmp_path, monkeypatch):
    commands = []
    def fake_dump(command, destination):
        commands.append(command)
        Path(destination).write_bytes(DUMP_BYTES)
        os.chmod(destination, 0o600)
    monkeypatch.setattr(recovery, '_dump_to_file', fake_dump)
    archive, manifest = recovery.backup(output_dir=tmp_path / 'private', name='atlas-test',
                                        compose_project='atlas-ci')
    result = recovery.verify(archive)
    assert result['archive_name'] == archive.name
    assert result['bytes'] == len(DUMP_BYTES)
    assert len(result['sha256']) == 64
    assert stat.S_IMODE(archive.stat().st_mode) == 0o600
    assert stat.S_IMODE(manifest.stat().st_mode) == 0o600
    assert stat.S_IMODE(archive.parent.stat().st_mode) == 0o700
    assert commands == [['docker', 'compose', '-p', 'atlas-ci', 'exec', '-T', 'db',
                         'pg_dump', '-U', 'atlas', '-d', 'atlas', '--format=custom',
                         '--no-owner', '--no-privileges']]
    assert 'password' not in manifest.read_text().lower()


def test_backup_refuses_to_overwrite_existing_archive(tmp_path, monkeypatch):
    archive, manifest = make_archive(tmp_path, monkeypatch)
    with pytest.raises(recovery.BackupError, match='already exists'):
        recovery.backup(output_dir=tmp_path, name='fictional_fixture')
    assert archive.read_bytes() == DUMP_BYTES
    assert manifest.exists()


def test_backup_cleans_up_failure(tmp_path, monkeypatch):
    def fails(command, destination):
        destination.write_bytes(b'PGDMPpartial')
        raise recovery.BackupError('simulated pg_dump failure')
    monkeypatch.setattr(recovery, '_dump_to_file', fails)
    with pytest.raises(recovery.BackupError, match='pg_dump'):
        recovery.backup(output_dir=tmp_path, name='broken')
    assert not (tmp_path / 'broken.dump').exists()
    assert not (tmp_path / 'broken.manifest.json').exists()


def test_backup_refuses_directory_inside_repository(monkeypatch):
    with pytest.raises(recovery.BackupError, match='outside'):
        recovery.backup(output_dir=recovery.ROOT / 'backups', name='bad')


@pytest.mark.parametrize('name', ['../escape', '-bad', 'bad.name', 'space name', 'a' * 65])
def test_backup_rejects_unsafe_names(tmp_path, name):
    with pytest.raises(recovery.BackupError, match='name'):
        recovery.backup(output_dir=tmp_path, name=name)


def test_verify_rejects_tampered_dump(tmp_path, monkeypatch):
    archive, _ = make_archive(tmp_path, monkeypatch)
    with archive.open('ab') as stream:
        stream.write(b'tampered')
    with pytest.raises(recovery.BackupError, match='integrity mismatch'):
        recovery.verify(archive)


def test_verify_rejects_tampered_manifest(tmp_path, monkeypatch):
    archive, manifest = make_archive(tmp_path, monkeypatch)
    payload = json.loads(manifest.read_text())
    payload['sha256'] = 'f' * 64
    manifest.write_text(json.dumps(payload))
    with pytest.raises(recovery.BackupError, match='integrity mismatch'):
        recovery.verify(archive)


def test_verify_rejects_wrong_manifest_filename(tmp_path, monkeypatch):
    archive, manifest = make_archive(tmp_path, monkeypatch)
    payload = json.loads(manifest.read_text())
    payload['archive_name'] = 'another.dump'
    manifest.write_text(json.dumps(payload))
    with pytest.raises(recovery.BackupError, match='does not describe'):
        recovery.verify(archive)


def test_verify_rejects_non_postgres_header(tmp_path, monkeypatch):
    archive, _ = make_archive(tmp_path, monkeypatch)
    archive.write_bytes(b'not-a-pg-dump' + b'content')
    with pytest.raises(recovery.BackupError, match='PGDMP'):
        recovery.verify(archive)


def test_drill_runs_only_in_isolated_container_and_cleans_up(tmp_path, monkeypatch):
    archive, _ = make_archive(tmp_path, monkeypatch)
    calls = []
    def fake_run(args, *, check=True, timeout=180):
        calls.append(args)
        if 'pg_isready' in args:
            return subprocess.CompletedProcess(args, 0, stdout='', stderr='')
        if 'SELECT version_num' in ' '.join(args):
            return subprocess.CompletedProcess(args, 0, stdout='0009\n', stderr='')
        if 'SELECT (SELECT count(*)' in ' '.join(args):
            return subprocess.CompletedProcess(args, 0, stdout='2|3|4|5\n', stderr='')
        return subprocess.CompletedProcess(args, 0, stdout='ok\n', stderr='')
    monkeypatch.setattr(recovery, '_run', fake_run)
    result = recovery.drill(archive)
    assert result == {'revision': '0009', 'projects': 2, 'nodes': 3,
                      'edges': 4, 'checkpoints': 5}
    launch = calls[0]
    assert launch[:3] == ['docker', 'run', '--detach']
    assert '--network' in launch and launch[launch.index('--network') + 1] == 'none'
    assert any('type=volume,target=/var/lib/postgresql/data' in a for a in launch)
    assert any('readonly' in a and str(archive) in a for a in launch)
    assert not any(a in launch for a in ('--publish', '-p', '--net=host'))
    assert any('pg_restore' in a for call in calls for a in call)
    assert calls[-1][:4] == ['docker', 'rm', '-f', '-v']
    assert not any('compose' in call for call in calls)


def test_drill_failure_still_removes_container(tmp_path, monkeypatch):
    archive, _ = make_archive(tmp_path, monkeypatch)
    calls = []
    def fake_run(args, *, check=True, timeout=180):
        calls.append(args)
        if 'pg_restore' in args:
            raise recovery.BackupError('simulated restore failure')
        return subprocess.CompletedProcess(args, 0, stdout='ok', stderr='')
    monkeypatch.setattr(recovery, '_run', fake_run)
    with pytest.raises(recovery.BackupError, match='restore failure'):
        recovery.drill(archive)
    assert calls[-1][:4] == ['docker', 'rm', '-f', '-v']


def test_drill_tampered_archive_never_starts_docker(tmp_path, monkeypatch):
    archive, _ = make_archive(tmp_path, monkeypatch)
    archive.write_bytes(DUMP_BYTES + b'altered')
    monkeypatch.setattr(recovery, '_run', lambda *args, **kwargs: pytest.fail('Docker must not run'))
    with pytest.raises(recovery.BackupError, match='integrity mismatch'):
        recovery.drill(archive)


def test_verify_cli_exit_codes(tmp_path, monkeypatch, capsys):
    archive, _ = make_archive(tmp_path, monkeypatch)
    assert recovery.main(['verify', '--archive', str(archive)]) == 0
    assert 'Backup verified' in capsys.readouterr().out
    archive.write_bytes(b'corruption')
    assert recovery.main(['verify', '--archive', str(archive)]) == 2
    assert 'PGDMP' in capsys.readouterr().err
