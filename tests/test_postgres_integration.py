"""PostgreSQL-only integration. Run against a disposable database named atlas_test.

ATLAS_TEST_DATABASE_URL=postgresql+psycopg://atlas:...@127.0.0.1/atlas_test
DATABASE_URL must point to that same database before importing app.database.
All tests are skipped locally if the explicit test connection is absent.
"""
import os
from sqlalchemy import select
from sqlalchemy.engine import make_url
from alembic.config import Config
from alembic.script import ScriptDirectory
from pathlib import Path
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
        head = ScriptDirectory.from_config(Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))).get_current_head()
        assert conn.execute(text('SELECT version_num FROM alembic_version')).scalar_one() == head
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


def test_postgres_durable_job_claim_and_recovery():
    """Run only in the disposable PostgreSQL CI database, after migration 0007."""
    from sqlalchemy import select
    from app.database import engine
    from app.models import Project, BackgroundJob
    from app import job_queue
    from sqlalchemy.orm import Session
    import uuid
    pid = str(uuid.uuid4())
    with Session(engine) as db:
        db.add(Project(id=pid, title='Disposable lease test', version=1))
        db.commit()
    try:
        with Session(engine) as db:
            row = job_queue.enqueue(db, project_id=pid,kind='workflow',target_id=str(uuid.uuid4()))
            job_id = row.id
            db.commit()
        with Session(engine) as first:
            a = job_queue.claim(first,owner='postgres-ci-1')
            assert a and a['id'] == job_id
        with Session(engine) as second:
            assert job_queue.claim(second,owner='postgres-ci-2') is None
        with Session(engine) as db:
            assert job_queue.finish(db, a['id'], a['token']) is True
            assert db.get(BackgroundJob, job_id).status == 'completed'
    finally:
        with Session(engine) as db:
            db.delete(db.get(Project,pid))
            db.commit()


def test_postgres_concurrent_full_save_only_one_writer_wins():
    """Two writers starting at one revision must never overwrite each other."""
    from concurrent.futures import ThreadPoolExecutor
    from fastapi import HTTPException
    from sqlalchemy.orm import Session
    from app.database import engine
    from app.main import save_project
    from app.models import Project, Node
    from app.schemas import GraphData
    import uuid

    if make_url(TEST_URL).database != 'atlas_test' or str(engine.url) != str(make_url(TEST_URL)):
        raise AssertionError('Refusing concurrency test outside disposable atlas_test database')
    project_id = str(uuid.uuid4())
    with Session(engine) as db:
        db.add(Project(id=project_id, title='Concurrent disposable case', version=1))
        db.commit()
    try:
        def attempt(label):
            payload = GraphData.model_validate({'version': 1, 'title': label,
                'nodes': [{'id': label, 'type': 'Domain', 'label': 'example.org'}],
                'edges': [], 'history': []})
            with Session(engine) as db:
                try:
                    save_project(project_id, payload, db)
                    return 200
                except HTTPException as exc:
                    return exc.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ('writer-one', 'writer-two')))
        assert sorted(results) == [200, 409]
        with Session(engine) as db:
            project = db.get(Project, project_id)
            assert project.version == 2
            rows = db.scalars(select(Node).where(Node.project_id == project_id)).all()
            assert len(rows) == 1
            assert rows[0].id in ('writer-one', 'writer-two')
    finally:
        with Session(engine) as db:
            record = db.get(Project, project_id)
            if record:
                db.delete(record)
                db.commit()
