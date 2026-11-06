"""Large graph reads use bounded queries; use only synthetic disposable cases."""
import subprocess
import sys
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Node, Project


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.delenv('ATLAS_API_TOKEN', raising=False)
    monkeypatch.delenv('ATLAS_REQUIRE_TOKEN', raising=False)
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    engine = create_engine(f"sqlite:///{tmp_path / 'large.db'}", connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def local_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = local_db
    statements = []

    @event.listens_for(engine, 'before_cursor_execute')
    def record(_conn, _cursor, statement, _params, _context, _executemany):
        if statement.lstrip().upper().startswith('SELECT'):
            statements.append(statement.lower())

    try:
        with TestClient(app) as client:
            pid = client.post('/api/projects', json={'title': 'Synthetic scale case'}).json()['id']
            graph = {'version': 1, 'title': 'Synthetic scale case', 'history': [],
                     'nodes': [{'id': f'n{i:03d}', 'type': 'Domain', 'label': f'Domain {i}'}
                               for i in range(13)],
                     'edges': [{'id': f'e{i:03d}', 'source': f'n{i % 13:03d}',
                                'target': f'n{(i + 1) % 13:03d}', 'label': 'observed link',
                                'citation': 'Synthetic test'} for i in range(27)]}
            assert client.put(f'/api/projects/{pid}', json=graph).status_code == 200
            yield client, pid, graph, factory, statements
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_bounded_pages_preserve_legacy_graph_content_and_order(context):
    client, pid, _graph, _factory, _sql = context
    saved = client.get(f'/api/projects/{pid}').json()
    summary = client.get(f'/api/projects/{pid}/graph-summary')
    assert summary.status_code == 200
    assert summary.json() == {'projectId': pid, 'projectVersion': 2,
                              'nodes': 13, 'edges': 27, 'history': 0}
    for kind in ('nodes', 'edges', 'history'):
        cursor = None
        records = []
        seen = set()
        while True:
            params = {'kind': kind, 'projectVersion': 2, 'limit': 5}
            if cursor is not None:
                params['cursor'] = cursor
            response = client.get(f'/api/projects/{pid}/graph-records', params=params)
            assert response.status_code == 200, response.text
            page = response.json()
            assert page['projectVersion'] == 2
            assert len(page['records']) <= 5
            records.extend(page['records'])
            if not page['hasMore']:
                assert page['nextCursor'] is None
                break
            assert page['nextCursor'] not in seen
            seen.add(page['nextCursor'])
            cursor = page['nextCursor']
        assert records == saved[kind]


def test_bad_cursors_limits_and_revision_mismatch_fail_closed(context):
    client, pid, _graph, _factory, _sql = context
    base = f'/api/projects/{pid}/graph-records'
    for params in ({'kind': 'bogus', 'projectVersion': 2},
                   {'kind': 'nodes', 'projectVersion': 2, 'limit': 0},
                   {'kind': 'nodes', 'projectVersion': 2, 'limit': 501},
                   {'kind': 'nodes', 'projectVersion': 2, 'cursor': 'bad'},
                   {'kind': 'nodes', 'projectVersion': 2, 'cursor': '-2:x'},
                   {'kind': 'nodes', 'projectVersion': 2, 'cursor': '3:'},
                   {'kind': 'history', 'projectVersion': 2, 'cursor': '2:not_an_int'}):
        assert client.get(base, params=params).status_code == 422
    assert client.get(base, params={'kind': 'nodes'}).status_code == 422
    assert client.get(base, params={'kind': 'nodes', 'projectVersion': 1}).status_code == 409
    assert client.get(f'/api/projects/{pid}/graph-summary').status_code == 200
    assert client.get('/api/projects/not-a-project/graph-summary').status_code == 404
    assert client.get('/api/projects/not-a-project/graph-records',
                      params={'kind': 'nodes', 'projectVersion': 1}).status_code == 404


def test_cursor_tiebreaker_and_cross_project_isolation(context):
    client, pid, _graph, factory, _sql = context
    other = client.post('/api/projects', json={'title': 'Different project'}).json()['id']
    with factory() as db:
        # Directly simulate legacy records with duplicate ordinal values.
        db.add(Node(project_id=pid, id='n999', ordinal=5, type='Domain', label='Legacy'))
        db.add(Node(project_id=other, id='n-other', ordinal=5, type='Domain', label='Private'))
        db.commit()
    cursor = None
    ids = []
    while True:
        params = {'kind': 'nodes', 'projectVersion': 2, 'limit': 2}
        if cursor is not None:
            params['cursor'] = cursor
        result = client.get(f'/api/projects/{pid}/graph-records', params=params)
        assert result.status_code == 200, result.text
        body = result.json()
        ids.extend(r['id'] for r in body['records'])
        cursor = body['nextCursor']
        if not body['hasMore']:
            break
    assert ids == [f'n{i:03d}' for i in range(5)] + ['n005', 'n999'] + [f'n{i:03d}' for i in range(6, 13)]
    assert 'n-other' not in ids


def test_project_lists_do_not_hydrate_nodes_or_edges(context):
    client, pid, _graph, _factory, statements = context
    for endpoint in ('sources', 'snapshots', 'workflows', 'monitors', 'background-jobs'):
        statements.clear()
        result = client.get(f'/api/projects/{pid}/{endpoint}')
        assert result.status_code == 200, (endpoint, result.text)
        assert not any('from nodes' in statement or 'from edges' in statement or
                       'from transform_runs' in statement for statement in statements), endpoint


def test_full_save_uses_atomic_revision_claim_and_preserves_data(context):
    client, pid, graph, _factory, _sql = context
    latest = {**graph, 'version': 2, 'title': 'New title',
              'nodes': graph['nodes'][:3], 'edges': graph['edges'][:2]}
    # Keep the sample edges self-contained for Pydantic validation.
    response = client.put(f'/api/projects/{pid}', json=latest)
    assert response.status_code == 200, response.text
    assert response.json()['version'] == 3
    stale = client.put(f'/api/projects/{pid}', json=latest)
    assert stale.status_code == 409
    assert client.get(f'/api/projects/{pid}/graph-summary').json()['projectVersion'] == 3
    saved = client.get(f'/api/projects/{pid}').json()
    assert saved['title'] == 'New title'
    assert saved['version'] == 3
    assert len(saved['nodes']) == 3


def test_upgrade_0008_to_0009_retains_existing_records(tmp_path):
    # Disposable SQLite file; use subprocesses to avoid global engine state.
    root = __import__('pathlib').Path(__file__).resolve().parents[1]
    path = tmp_path / 'migration.db'
    env = {**os.environ, 'DATABASE_URL': f'sqlite:///{path}'}
    def command(*args):
        result = subprocess.run([sys.executable, '-m', 'alembic', *args], cwd=root,
                                env=env, capture_output=True, text=True, timeout=45)
        assert result.returncode == 0, result.stdout + result.stderr
    command('upgrade', '0008')
    engine = create_engine(f'sqlite:///{path}')
    with Session(engine) as db:
        db.add(Project(id='keep-it', title='Migration proof', version=3))
        db.add(Node(project_id='keep-it', id='entity', ordinal=0, type='Domain', label='example.org'))
        db.commit()
    engine.dispose()
    command('upgrade', 'head')
    engine = create_engine(f'sqlite:///{path}')
    with Session(engine) as db:
        assert db.scalar(select(Project.title).where(Project.id == 'keep-it')) == 'Migration proof'
        assert db.scalar(select(Node.label).where(Node.project_id == 'keep-it')) == 'example.org'
        indexes = {r[1] for r in db.connection().exec_driver_sql("PRAGMA index_list('nodes')")}
        assert 'ix_nodes_project_ordinal_id' in indexes
    engine.dispose()
    command('downgrade', '0008')
    engine = create_engine(f'sqlite:///{path}')
    with Session(engine) as db:
        assert db.scalar(select(Node.label).where(Node.project_id == 'keep-it')) == 'example.org'
    engine.dispose()
