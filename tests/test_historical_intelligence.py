"""Atlas v0.29.4 — event vs recording clocks and saved-state history."""
from datetime import datetime, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.historical_intelligence import _diff, _graph_from_snapshot, _utc, MAX_EVENTS
from app.models import CaseSource


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    engine = create_engine(f'sqlite:///{tmp_path / "historical.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as c:
            yield c, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def project(c, name='Historical case'):
    created = c.post('/api/projects', json={'title': name}).json()
    pid = created['id']
    graph = {'version': 1, 'title': name,
             'nodes': [
                 {'id': 'domain', 'type': 'Domain', 'label': 'history.example', 'x': 10},
                 {'id': 'ip', 'type': 'IP Address', 'label': '8.8.8.8', 'x': 20}],
             'edges': [{'id': 'dns', 'source': 'domain', 'target': 'ip', 'label': 'resolves to',
                        'citation': 'DNS result 2026', 'observedAt': '2026-05-03'}],
             'history': []}
    saved = c.put(f'/api/projects/{pid}', json=graph)
    assert saved.status_code == 200, saved.text
    return pid


def history(c, pid):
    return c.get(f'/api/projects/{pid}/spacetime/history')


def test_historical_dates_and_snapshot_transitions(client):
    c, _ = client
    pid = project(c)
    first = c.post(f'/api/projects/{pid}/snapshots', json={'name': 'First', 'projectVersion': 2})
    assert first.status_code == 201
    graph = c.get(f'/api/projects/{pid}').json()
    graph['nodes'][0]['x'] = 10000  # layout-only move
    graph['version'] = 2
    assert c.put(f'/api/projects/{pid}', json=graph).status_code == 200
    second = c.post(f'/api/projects/{pid}/snapshots', json={'name': 'Second', 'projectVersion': 3})
    assert second.status_code == 201

    # A new saved relationship is a graph-state change, not a confirmed DNS event.
    graph = c.get(f'/api/projects/{pid}').json()
    graph['nodes'].append({'id': 'ip2', 'label': '9.9.9.9', 'type': 'IP Address'})
    graph['edges'].append({'id': 'routing', 'source': 'domain', 'target': 'ip2',
                           'label': 'resolves to', 'observedAt': '2026-05-04T18:00:00+03:00',
                           'citation': 'Routing observation'})
    graph['version'] = 3
    result = c.put(f'/api/projects/{pid}', json=graph)
    assert result.status_code == 200, result.text
    assert c.post(f'/api/projects/{pid}/sources', json={
        'title': 'DNS historical record', 'entityIds': ['domain'],
        'observedAt': '2026-05-02', 'citation': 'Archive',
        'url': 'https://public.example/archive'}).status_code == 201

    before = c.get(f'/api/projects/{pid}').json()
    response = history(c, pid)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['projectVersion'] == 4
    assert data['summary']['snapshots'] == 2
    assert len(data['intervals']) == 2
    assert data['intervals'][0]['totalChanges'] == 0  # node coordinates ignored
    last = data['intervals'][1]
    assert last['counts']['relationships']['added'] == 1
    assert last['counts']['entities']['added'] == 1
    assert last['counts']['infrastructureRelationships'] == 1
    assert last['from']['savedAt'] is not None
    assert last['to']['savedAt'] is None  # current graph isn't a dated snapshot
    assert any('9.9.9.9' in row['title'] for row in last['changes'])
    events = {row['id']: row for row in data['events']}
    assert events['relationship:dns']['eventAt'] == '2026-05-03'
    assert events['relationship:dns']['recordedAt'] is None
    assert events['relationship:routing']['eventAt'] == '2026-05-04T15:00:00Z'
    assert events['relationship:routing']['recordedAt'] is None
    source = next(row for row in data['events'] if row['origin'] == 'Case source')
    assert source['eventAt'] == '2026-05-02'
    assert source['recordedAt'] is not None
    assert source['entityIds'] == ['domain']
    assert history(c, pid).json() == data
    assert c.get(f'/api/projects/{pid}').json() == before


def test_project_isolation_and_missing_snapshots(client):
    c, _ = client
    first = project(c, 'Case A')
    second = project(c, 'Case B')
    c.post(f'/api/projects/{first}/snapshots', json={'name': 'Private', 'projectVersion': 2})
    c.post(f'/api/projects/{first}/sources', json={'title': 'Private citation', 'observedAt': '2026-03-01'})
    other = history(c, second)
    assert other.status_code == 200
    assert other.json()['summary']['snapshots'] == 0
    assert other.json()['intervals'] == []
    assert 'Private citation' not in str(other.json())
    assert history(c, 'missing').status_code == 404


def test_bounded_event_output_and_utc_handling(client):
    c, factory = client
    pid = project(c)
    with factory() as db:
        db.add_all(CaseSource(id=f's{i:04d}', project_id=pid, title=f'Source {i:04d}',
                              url='', citation='', notes='', entity_ids=['domain'],
                              observed_at=f'2026-06-{(i % 28) + 1:02d}',
                              created_at=datetime(2026, 7, 1, tzinfo=timezone.utc))
                   for i in range(MAX_EVENTS + 15))
        db.commit()
    data = history(c, pid).json()
    assert data['summary']['truncatedRecords'] is True
    assert data['summary']['datedRecords'] == MAX_EVENTS + 16
    assert data['summary']['returnedRecords'] == MAX_EVENTS
    assert all(row['recordedAt'] for row in data['events'] if row['origin'] == 'Case source')
    assert _utc(datetime(2026, 1, 1, 0, 0)) == '2026-01-01T00:00:00Z'


def test_no_false_changes_from_layout_or_record_order():
    old = ({'a': {'label': 'A', 'type': 'Domain'}},
           {'e': {'label': 'resolves to', 'source': 'a', 'target': 'b'}})
    same = ({'a': {'type': 'Domain', 'label': 'A'}},
            {'e': {'target': 'b', 'source': 'a', 'label': 'resolves to'}})
    assert _diff(old, same)['totalChanges'] == 0
    changed = ({'a': {'type': 'Domain', 'label': 'A'}},
               {'e': {'target': 'b', 'source': 'a', 'label': 'no longer resolves to'}})
    assert _diff(old, changed)['counts']['relationships']['modified'] == 1
