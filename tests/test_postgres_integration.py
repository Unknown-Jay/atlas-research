"""PostgreSQL-only integration. Run against a disposable database named atlas_test.

ATLAS_TEST_DATABASE_URL=postgresql+psycopg://atlas:...@127.0.0.1/atlas_test
DATABASE_URL must point to that same database before importing app.database.
All tests are skipped locally if the explicit test connection is absent.
"""
import os
from sqlalchemy.engine import make_url
import pytest

TEST_URL = os.getenv('ATLAS_TEST_DATABASE_URL', '')
pytestmark = pytest.mark.skipif(not TEST_URL, reason='Requires disposable PostgreSQL atlas_test database')


def test_postgres_persistence_and_optimistic_revision():
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app.database import engine
    from app.main import app
    if make_url(TEST_URL).database != 'atlas_test':
        raise AssertionError('Refusing integration tests outside disposable atlas_test database')
    if str(engine.url) != str(make_url(TEST_URL)):
        raise AssertionError('DATABASE_URL must be the same as ATLAS_TEST_DATABASE_URL')
    assert engine.dialect.name == 'postgresql'
    with engine.connect() as conn:
        assert conn.execute(text('SELECT current_database()')).scalar_one() == 'atlas_test'
        # CI must run Alembic before test collection.
        assert conn.execute(text('SELECT version_num FROM alembic_version')).scalar_one() == '0006'
    headers = {}
    if os.environ.get('ATLAS_API_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['ATLAS_API_TOKEN']
    with TestClient(app) as client:
        assert client.get('/api/ready').status_code == 200
        created = client.post('/api/projects', json={'title': 'v0.21 disposable PostgreSQL integration'}, headers=headers)
        assert created.status_code == 201, created.text
        pid = created.json()['id']
        try:
            graph = {'title':'v0.21 disposable PostgreSQL integration','version':1,'nodes':[
                {'id':'n1','type':'Organization','label':'Fictional organization'},
                {'id':'n2','type':'Domain','label':'example.org'}], 'edges':[
                {'id':'e1','source':'n1','target':'n2','label':'reports domain',
                 'confidence':'Documented','citation':'Fictional source'}], 'history':[]}
            first = client.put(f'/api/projects/{pid}', json=graph, headers=headers)
            assert first.status_code == 200, first.text
            assert client.put(f'/api/projects/{pid}', json=graph, headers=headers).status_code == 409
            stored = client.get(f'/api/projects/{pid}', headers=headers).json()
            assert stored['version'] == 2 and len(stored['edges']) == 1
            snapshot = client.post(f'/api/projects/{pid}/snapshots', json={
                'name':'Before test deletion','projectVersion':2}, headers=headers)
            assert snapshot.status_code == 201, snapshot.text
            deletion = client.post(f'/api/projects/{pid}/nodes/bulk-delete', json={
                'ids':['n2'],'projectVersion':2}, headers=headers)
            assert deletion.status_code == 200, deletion.text
            after = client.get(f'/api/projects/{pid}', headers=headers).json()
            assert len(after['nodes']) == 1 and not after['edges']
            assert len(client.get(f'/api/projects/{pid}/snapshots',headers=headers).json()) >= 2
        finally:
            current = client.get(f'/api/projects/{pid}', headers=headers)
            if current.status_code == 200:
                removal = client.request('DELETE',f'/api/projects/{pid}', json={
                    'title':'v0.21 disposable PostgreSQL integration',
                    'projectVersion':current.json()['version']}, headers=headers)
                assert removal.status_code == 200, removal.text
