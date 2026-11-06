"""v0.30.5: live user permissions are enforced inside workers, not only at HTTP enqueue."""
import asyncio
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, func, inspect
from sqlalchemy.orm import sessionmaker

from app import background_services, job_queue, monitoring, security, workflows
from app.admin_security import password_hash
from app.database import Base, get_db
from app.main import app
from app.models import (AccessUser, AuditEvent, BackgroundJob, MonitorCheck,
                        ProjectGrant, ResearchMonitor, WorkflowRun)

OWNER_PASSWORD = 'test-owner-password-for-job-security'
USER_PASSWORD = 'test-member-password-for-job-security'
LEGACY_TOKEN = 'test-legacy-token-job-security-0123456789'


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', LEGACY_TOKEN)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER_PASSWORD, salt=b'v' * 24))
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    monkeypatch.setenv('ATLAS_BACKGROUND_MODE', 'external')
    workflows.PROVIDER_TIMES.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "authjobs.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    for module in (security, background_services, monitoring):
        monkeypatch.setattr(module, 'SessionLocal', factory)

    def db_override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as owner:
            def create(name):
                response = owner.post('/api/projects', json={'title': name},
                                      headers={'Authorization': 'Bearer ' + LEGACY_TOKEN})
                assert response.status_code == 201, response.text
                pid = response.json()['id']
                graph = {'version': 1, 'title': name,
                         'nodes': [{'id': 'd1', 'type': 'Domain', 'label': 'example.org'}],
                         'edges': [], 'history': []}
                assert owner.put(f'/api/projects/{pid}', json=graph,
                                 headers={'Authorization': 'Bearer ' + LEGACY_TOKEN}).status_code == 200
                return pid
            first, other = create('Assigned'), create('Unassigned')
            response = owner.post('/api/admin/login', json={'password': OWNER_PASSWORD})
            assert response.status_code == 200, response.text
            headers = {'X-Atlas-CSRF': response.json()['csrfToken']}
            response = owner.post('/api/admin/users', headers=headers,
                json={'username': 'investigator', 'role': 'analyst', 'password': USER_PASSWORD})
            assert response.status_code == 201, response.text
            user_id = response.json()['id']
            response = owner.put(f'/api/admin/users/{user_id}/projects/{first}', headers=headers,
                                 json={'role': 'editor'})
            assert response.status_code == 200, response.text
            monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
            with TestClient(app, base_url='http://127.0.0.1:8000') as user:
                response = user.post('/api/access/login', json={
                    'username': 'investigator', 'password': USER_PASSWORD})
                assert response.status_code == 200, response.text
                csrf = {'X-Atlas-CSRF': response.json()['csrfToken']}
                yield owner, user, factory, first, other, user_id, csrf, monkeypatch
    finally:
        app.dependency_overrides.clear()
        workflows.PROVIDER_TIMES.clear()
        engine.dispose()


def revoke(factory, user_id, project_id):
    with factory() as db:
        grant = db.get(ProjectGrant, (user_id, project_id))
        assert grant is not None
        db.delete(grant)
        db.commit()


def start_run(user, project_id, csrf):
    response = user.post(f'/api/projects/{project_id}/workflows', headers=csrf,
        json={'template': 'domain-footprint', 'entityIds': ['d1'], 'maxRetries': 0})
    assert response.status_code == 202, response.text
    return response.json()['id']


def claim_job(factory):
    with factory() as db:
        job = job_queue.claim(db, owner='unit-test-worker')
        assert job is not None
        return job


def test_denial_audited_without_disclosing_target(sandbox):
    owner, user, factory, first, other, actor, csrf, _ = sandbox
    assert user.get(f'/api/projects/{other}').status_code == 404
    assert user.get('/api/system/background').status_code == 200
    assert user.get('/api/unclassified-sensitive-resource').status_code == 403
    assert user.get('/api/transforms/catalog').status_code == 200  # catalog makes no provider call
    with factory() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.operation == 'access_denied')).all()
        assert len(events) == 1
        assert events[0].project_id == 'system'
        assert other not in events[0].details
        assert actor in events[0].details


def test_queued_workflow_revoked_before_claim_makes_no_provider_calls(sandbox, monkeypatch):
    _, user, factory, first, _, actor, csrf, _ = sandbox
    run_id = start_run(user, first, csrf)
    with factory() as db:
        assert db.get(WorkflowRun, run_id).actor_user_id == actor
    calls = []
    async def provider(step, label):
        calls.append(step)
        raise AssertionError('Provider call after revocation')
    monkeypatch.setattr(workflows, 'execute_step', provider)
    revoke(factory, actor, first)
    job = claim_job(factory)
    assert asyncio.run(background_services.execute_job(job)) == 'cancelled'
    assert calls == []
    with factory() as db:
        run = db.get(WorkflowRun, run_id)
        assert run.status == 'cancelled' and run.cancel_requested
        assert run.findings == []
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == 'background_authorization_revoked')) == 1


def test_workflow_revocation_during_provider_discards_results(sandbox, monkeypatch):
    _, user, factory, first, _, actor, csrf, _ = sandbox
    run_id = start_run(user, first, csrf)
    calls = []
    async def provider(step, label):
        calls.append(step)
        revoke(factory, actor, first)
        return {'provider': step, 'findings': [{'type':'Domain', 'label':'found.example.org',
                'relation':'observation', 'sourceUrl':'https://example.org/record',
                'citation':'Public test data'}]}
    monkeypatch.setattr(workflows, 'execute_step', provider)
    job = claim_job(factory)
    assert asyncio.run(background_services.execute_job(job)) == 'cancelled'
    assert len(calls) == 1
    with factory() as db:
        run = db.get(WorkflowRun, run_id)
        assert run.status == 'cancelled' and run.cancel_requested
        assert run.findings == []


def create_monitor(user, project_id, csrf):
    response = user.post(f'/api/projects/{project_id}/monitors', headers=csrf,
        json={'entityId': 'd1', 'kind': 'dns-a', 'intervalMinutes': 1440, 'projectVersion': 2})
    assert response.status_code == 201, response.text
    return response.json()['id']


def test_queued_monitor_revoked_before_execution_is_paused(sandbox, monkeypatch):
    _, user, factory, first, _, actor, csrf, _ = sandbox
    monitor_id = create_monitor(user, first, csrf)
    with factory() as db:
        row = db.get(ResearchMonitor, monitor_id)
        assert row.actor_user_id == actor
        job_queue.enqueue(db, project_id=first, kind='monitor', target_id=monitor_id,
                          trigger='scheduled')
        db.commit()
    calls = []
    async def provider(kind, label):
        calls.append(kind)
        raise AssertionError('Provider called with revoked owner')
    monkeypatch.setattr(monitoring, 'check_public_record', provider)
    revoke(factory, actor, first)
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '1')  # Allow scheduler branch to reach the authorization gate.
    job = claim_job(factory)
    assert asyncio.run(background_services.execute_job(job)) == 'cancelled'
    assert calls == []
    with factory() as db:
        row = db.get(ResearchMonitor, monitor_id)
        assert row.status == 'error' and not row.enabled
        assert db.scalar(select(func.count()).select_from(MonitorCheck)) == 0


def test_monitor_revocation_mid_request_discards_public_data(sandbox, monkeypatch):
    _, user, factory, first, _, actor, csrf, _ = sandbox
    monitor_id = create_monitor(user, first, csrf)
    async def provider(kind, label):
        revoke(factory, actor, first)
        return {'records': ['192.0.2.4']}, 'https://example.org/record'
    monkeypatch.setattr(monitoring, 'check_public_record', provider)
    assert asyncio.run(monitoring.run_check(monitor_id)) is None
    with factory() as db:
        m = db.get(ResearchMonitor, monitor_id)
        assert m.enabled is False
        assert m.last_snapshot is None
        assert db.scalar(select(func.count()).select_from(MonitorCheck)) == 0


def test_disabling_account_blocks_job_execution(sandbox, monkeypatch):
    _, user, factory, first, _, actor, csrf, _ = sandbox
    run_id = start_run(user, first, csrf)
    with factory() as db:
        db.get(AccessUser, actor).enabled = False
        db.commit()
    calls = []
    async def provider(step, label):
        calls.append(step)
    monkeypatch.setattr(workflows, 'execute_step', provider)
    assert asyncio.run(background_services.execute_job(claim_job(factory))) == 'cancelled'
    assert calls == []


def test_missing_actor_fails_closed_in_user_mode_but_legacy_compatible(sandbox):
    _, user, factory, first, _, actor, csrf, monkeypatch = sandbox
    from app.job_authorization import editor_permitted
    with factory() as db:
        assert not editor_permitted(db, first, None)
        assert editor_permitted(db, first, actor)
        monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
        assert editor_permitted(db, first, None)


def test_migration_preserves_old_workflows_and_monitors(tmp_path):
    path = tmp_path / 'actors.db'
    env = {**os.environ, 'DATABASE_URL': f'sqlite:///{path}', 'ATLAS_MONITORING_ENABLED': '0'}
    for command in ('upgrade 0011', 'upgrade head', 'downgrade 0011', 'upgrade head'):
        run = subprocess.run([sys.executable, '-m', 'alembic', *command.split()],
                             env=env, capture_output=True, text=True, timeout=45)
        assert run.returncode == 0, (command, run.stdout, run.stderr)
    eng = create_engine(f'sqlite:///{path}')
    try:
        assert 'actor_user_id' in {column['name'] for column in inspect(eng).get_columns('workflow_runs')}
        assert 'actor_user_id' in {column['name'] for column in inspect(eng).get_columns('research_monitors')}
    finally:
        eng.dispose()


def test_docker_web_worker_scheduler_share_access_mode():
    from pathlib import Path
    import re
    source = (Path(__file__).resolve().parents[1] / 'compose.yaml').read_text()
    # No extra test dependency on PyYAML. Check each service section explicitly.
    for name in ('web', 'worker', 'scheduler'):
        match = re.search(rf'(?ms)^  {name}:\n(.*?)(?=^  [a-z]+:|^volumes:|\Z)', source)
        assert match, f'Missing Docker service: {name}'
        assert '      ATLAS_ACCESS_MODE: ${ATLAS_ACCESS_MODE:-legacy}' in match.group(1)


def test_invalid_background_access_mode_fails_closed(sandbox):
    _, _, factory, first, _, actor, _, monkeypatch = sandbox
    from app.job_authorization import editor_permitted
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'invalid')
    with factory() as db:
        assert editor_permitted(db, first, actor) is False
