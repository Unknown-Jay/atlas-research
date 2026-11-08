"""v0.33.1 role probes, queue recovery diagnostics and Compose safety tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import background_healthcheck as probe, monitor_operations
from app.database import Base
from app.models import BackgroundJob, Project, ServiceHeartbeat
from scripts.atlas_background_health_compose import updated_compose

AT = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "background-health.db"}')
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield sessions
    finally:
        engine.dispose()


def test_probe_rejects_missing_stale_and_future_heartbeats():
    assert not probe.heartbeat_is_current(None, now=AT)
    assert probe.heartbeat_is_current(AT, now=AT)
    assert probe.heartbeat_is_current(AT - timedelta(seconds=probe.MAX_AGE_SECONDS), now=AT)
    assert not probe.heartbeat_is_current(AT - timedelta(seconds=probe.MAX_AGE_SECONDS + 1), now=AT)
    assert probe.heartbeat_is_current(AT + timedelta(seconds=probe.MAX_CLOCK_LEAD_SECONDS), now=AT)
    assert not probe.heartbeat_is_current(AT + timedelta(seconds=probe.MAX_CLOCK_LEAD_SECONDS + 1), now=AT)
    assert probe.heartbeat_is_current(AT.replace(tzinfo=None), now=AT)


def test_probe_checks_requested_role_only(factory):
    with factory() as db:
        db.add(ServiceHeartbeat(role='worker', instance_id='private-instance', updated_at=AT))
        db.add(ServiceHeartbeat(role='scheduler', instance_id='stale-instance',
                                updated_at=AT - timedelta(minutes=20)))
        db.commit()
    assert probe.check_role('worker', now=AT, session_factory=factory)
    assert not probe.check_role('scheduler', now=AT, session_factory=factory)
    with pytest.raises(ValueError):
        probe.check_role('web', now=AT, session_factory=factory)


def test_probe_cli_fails_closed(monkeypatch, capsys):
    monkeypatch.setattr(probe, 'check_role', lambda role: False)
    assert probe.main(['--role', 'worker']) == 1
    monkeypatch.setattr(probe, 'check_role', lambda role: True)
    assert probe.main(['--role', 'worker']) == 0
    def error(role):
        raise RuntimeError('secret database URL must not leak')
    monkeypatch.setattr(probe, 'check_role', error)
    assert probe.main(['--role', 'scheduler']) == 1
    assert 'secret database URL' not in capsys.readouterr().out


def _job(job_id, project, *, status='queued', offset_min=-2, attempts=0,
         lease_owner=None, lease_offset=None, kind='monitor'):
    return BackgroundJob(
        id=job_id, project_id=project, kind=kind, target_id='mon-test',
        status=status, attempts=attempts,
        available_at=AT + timedelta(minutes=offset_min),
        lease_owner=lease_owner,
        lease_until=(AT + timedelta(minutes=lease_offset)) if lease_offset is not None else None,
        created_at=AT - timedelta(hours=1), updated_at=AT - timedelta(minutes=3),
    )


def test_recovery_metrics_are_scoped_and_do_not_modify_jobs(factory):
    with factory() as db:
        for project_id in ('p1', 'p2'):
            db.add(Project(id=project_id, title=project_id, version=1))
        db.add_all([
            _job('due', 'p1'),
            _job('old', 'p1', offset_min=-12),
            _job('retry', 'p1', offset_min=30, attempts=2),
            _job('expired', 'p1', status='running', lease_owner='old-worker', lease_offset=-3),
            _job('active', 'p1', status='running', lease_owner='current-worker', lease_offset=3),
            _job('different-kind', 'p1', kind='workflow', offset_min=-30),
            _job('different-case', 'p2', offset_min=-30),
        ])
        db.commit()
        before = {job.id: (job.status, job.attempts, job.lease_owner)
                  for job in db.query(BackgroundJob).all()}
        report = monitor_operations.overview(db, 'p1', scheduled_enabled=False,
                                             external_mode=False, moment=AT)
        assert report['queueRecovery'] == {
            'readyQueued': 2, 'overdueQueued': 1, 'delayedRetries': 1,
            'expiredLeases': 1, 'activeLeases': 1,
        }
        other = monitor_operations.overview(db, 'p2', scheduled_enabled=False,
                                            external_mode=False, moment=AT)
        assert other['queueRecovery']['overdueQueued'] == 1
        assert other['queueRecovery']['expiredLeases'] == 0
        after = {job.id: (job.status, job.attempts, job.lease_owner)
                 for job in db.query(BackgroundJob).all()}
        assert before == after
        assert not db.new and not db.dirty
        assert 'old-worker' not in str(report)


def test_compose_helper_only_changes_worker_and_scheduler():
    original = '''services:
  web:
    image: atlas-research:v0.30.6
    healthcheck:
      test: ["CMD", "python", "-c", "web readiness"]
  worker:
    image: atlas-research:v0.30.6
    healthcheck:
      test: ["NONE"]
    build: .
  scheduler:
    image: atlas-research:v0.30.6
    build: .
    healthcheck:
      test: ["NONE"]
volumes:
  postgres_data:
'''
    changed = updated_compose(original)
    assert changed.count('app.background_healthcheck') == 2
    assert '"--role", "worker"' in changed and '"--role", "scheduler"' in changed
    assert '"web readiness"' in changed
    assert updated_compose(changed) == changed
    assert 'test: ["NONE"]' not in changed


def test_compose_helper_rejects_custom_healthcheck():
    other = '''services:
  worker:
    healthcheck:
      test: ["CMD", "true"]
  scheduler:
    healthcheck:
      test: ["NONE"]
'''
    with pytest.raises(ValueError, match='nonstandard'):
        updated_compose(other)
