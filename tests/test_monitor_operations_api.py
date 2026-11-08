"""v0.33.0 live-route regression tests (run against the full Atlas checkout)."""
from datetime import timedelta
import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import monitoring
from app.database import Base, get_db
from app.main import app
from app.models import ResearchMonitor, MonitorCheck


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.delenv('ATLAS_MONITOR_RETRY_BACKOFF', raising=False)
    engine = create_engine(f'sqlite:///{tmp_path / "monitor_ops.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(monitoring, 'SessionLocal', factory)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def make_case(client, name='Operations'):
    created = client.post('/api/projects', json={'title': name})
    assert created.status_code == 201, created.text
    pid = created.json()['id']
    graph = {'version': 1, 'title': name, 'nodes': [
        {'id': 'node', 'label': 'example.org', 'type': 'Domain'}], 'edges': []}
    response = client.put(f'/api/projects/{pid}', json=graph)
    assert response.status_code == 200, response.text
    return pid


def test_operations_endpoint_case_scoped_and_read_only(client):
    api, factory = client
    pid, other = make_case(api), make_case(api, 'Other Case')
    created = api.post(f'/api/projects/{pid}/monitors', json={
        'entityId': 'node', 'kind': 'dns-a', 'intervalMinutes': 60, 'projectVersion': 2})
    assert created.status_code == 201, created.text
    before = api.get(f'/api/projects/{pid}').json()['version']
    response = api.get(f'/api/projects/{pid}/monitoring/operations')
    assert response.status_code == 200, response.text
    report = response.json()
    assert report['monitorCount'] == 1 and report['monitors'][0]['id'] == created.json()['id']
    assert report['dailyChecks'] and len(report['dailyChecks']) == 7
    assert report['alertGroups'] == []
    assert api.get(f'/api/projects/{other}/monitoring/operations').json()['monitorCount'] == 0
    assert api.get('/api/projects/does-not-exist/monitoring/operations').status_code == 404
    assert api.get(f'/api/projects/{pid}').json()['version'] == before
    with factory() as db:
        assert db.scalars(select(MonitorCheck)).all() == []


def test_opt_in_failure_backoff_and_recovery(client, monkeypatch):
    api, factory = client
    pid = make_case(api)
    created = api.post(f'/api/projects/{pid}/monitors', json={
        'entityId': 'node', 'kind': 'dns-a', 'intervalMinutes': 60, 'projectVersion': 2})
    assert created.status_code == 201, created.text
    mid = created.json()['id']
    monkeypatch.setenv('ATLAS_MONITOR_RETRY_BACKOFF', '1')
    results = iter([RuntimeError('provider failure 1'), RuntimeError('provider failure 2'),
                    {'records': ['192.0.2.10']}])
    async def fake_check(kind, label):
        sample = next(results)
        if isinstance(sample, BaseException):
            raise sample
        return sample, 'https://dns.google/resolve'
    monkeypatch.setattr(monitoring, 'check_public_record', fake_check)
    for expected_status, retry_minutes in [('error',60),('error',120),('baseline',60)]:
        start = monitoring.now()
        answer = asyncio.run(monitoring.run_check(mid))
        assert answer['status'] == expected_status
        with factory() as db:
            monitor = db.get(ResearchMonitor, mid)
            delay = monitoring.aware(monitor.next_due_at) - start
            assert timedelta(minutes=retry_minutes) <= delay < timedelta(minutes=retry_minutes, seconds=15)
            assert monitor.last_error == ('' if expected_status == 'baseline'
                                          else 'RuntimeError: public provider check unsuccessful')
    assert api.get(f'/api/projects/{pid}/monitoring/operations').json()['monitors'][0]['consecutiveErrors'] == 0
