"""v0.31.5 — review-gated immutable citations, provenance, isolation and migration."""
import hashlib
import json
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from app import monitoring
from app.database import Base, get_db
from app.main import app
from app.monitor_evidence import MonitorEvidenceCitation
from app.models import AuditEvent, MonitorCheck, MonitorNotification, ResearchMonitor


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    engine = create_engine(f'sqlite:///{tmp_path / "evidence.db"}',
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
            one = client.post('/api/projects', json={'title': 'First Case'}).json()['id']
            other = client.post('/api/projects', json={'title': 'Other Case'}).json()['id']
            with factory() as db:
                db.add(ResearchMonitor(id='mon', project_id=one, entity_id='domain',
                    subject_label='example.org', kind='dns-a', interval_minutes=60,
                    enabled=True, status='idle', created_at=monitoring.now()))
                db.add(MonitorCheck(id='check', project_id=one, monitor_id='mon', status='changed',
                    checked_at=monitoring.now(), baseline=False,
                    change={'removed': ['1.1.1.1'], 'added': ['2.2.2.2']},
                    source_url='https://dns.google/resolve?name=example.org&type=A', error=''))
                db.add(MonitorNotification(id='notice', project_id=one, monitor_id='mon',
                    check_id='check', title='A record changed', priority='high', read=False,
                    created_at=monitoring.now()))
                db.commit()
            yield client, factory, one, other
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_capture_requires_explicit_review_and_frozen_source(case):
    client, factory, pid, other = case
    prefix=f'/api/projects/{pid}/monitor-notifications/notice'
    capture={'expectedRevision': 1, 'analystNote': 'A source-reported DNS change; verify with another resolver.'}
    assert client.post(prefix+'/evidence', json=capture).status_code==409
    reviewed=client.post(prefix+'/review',json={'reviewed':True,'expectedReviewed':False,
        'expectedRevision':0,'note':'Resolver changed; not independent validation.'})
    assert reviewed.status_code==200,reviewed.text
    assert client.post(prefix+'/evidence', json={**capture,'expectedRevision':0}).status_code==422
    created=client.post(prefix+'/evidence',json=capture)
    assert created.status_code==201,created.text
    citation=created.json()
    assert citation['reviewRevision']==1 and citation['snapshot']['change']['removed']==['1.1.1.1']
    assert citation['snapshot']['reviewNote']=='Resolver changed; not independent validation.'
    assert citation['snapshot']['sourceUrl'].startswith('https://dns.google')
    expected=hashlib.sha256(json.dumps(citation['snapshot'],sort_keys=True,
        ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    assert citation['snapshotSha256']==expected
    assert client.post(prefix+'/evidence',json=capture).status_code==409
    assert client.get(f'/api/projects/{pid}/monitoring/evidence').json()[0]['id']==citation['id']
    assert client.get(f'/api/projects/{other}/monitoring/evidence').json()==[]
    with factory() as db:
        assert db.query(MonitorEvidenceCitation).count()==1
        assert 'monitor_evidence_captured' in [row.operation for row in db.scalars(
            select(AuditEvent).where(AuditEvent.project_id==pid))]
    # Reopening does not alter the earlier immutable review-context snapshot.
    assert client.post(prefix+'/review',json={'reviewed':False,'expectedReviewed':True,
        'expectedRevision':1,'note':'Rechecking independent source'}).status_code==200
    assert client.post(prefix+'/evidence',json=capture).status_code==409
    listed=client.get(f'/api/projects/{pid}/monitoring/evidence').json()
    assert listed[0]['snapshot']['reviewRevision']==1
    # Foreign case cannot cite alert from another investigation.
    assert client.post(f'/api/projects/{other}/monitor-notifications/notice/evidence',
                       json=capture).status_code==404


def test_legacy_ack_is_not_evidence_review(case):
    client,_,pid,_=case
    prefix=f'/api/projects/{pid}/monitor-notifications/notice'
    assert client.post(prefix+'/read').status_code==200
    response=client.post(prefix+'/evidence',json={
        'expectedRevision':1,'analystNote':'Acknowledgement is not an analyst verification note.'})
    assert response.status_code==422


def test_citations_survive_monitor_deletion(case):
    client,_,pid,_=case
    prefix=f'/api/projects/{pid}/monitor-notifications/notice'
    assert client.post(prefix+'/review',json={'reviewed':True,'expectedReviewed':False,
        'expectedRevision':0,'note':'Reviewed the source-reported record delta.'}).status_code==200
    saved=client.post(prefix+'/evidence',json={'expectedRevision':1,
        'analystNote':'Only source-reported change; not independent verification.'})
    assert saved.status_code==201,saved.text
    deletion=client.delete(f'/api/projects/{pid}/monitors/mon')
    assert deletion.status_code in (200,204),deletion.text
    listing=client.get(f'/api/projects/{pid}/monitoring/evidence').json()
    assert len(listing)==1 and listing[0]['id']==saved.json()['id']


def test_migration_0020_preserves_review_history(tmp_path):
    root=__import__('pathlib').Path(__file__).resolve().parents[1]
    dbfile=tmp_path/'migrate.sqlite'
    env={**os.environ,'DATABASE_URL':f'sqlite:///{dbfile}', 'ATLAS_MONITORING_ENABLED':'0'}
    run=subprocess.run([sys.executable,'-m','alembic','upgrade','0019'],
        cwd=root,env=env,capture_output=True,text=True,timeout=60)
    assert run.returncode==0,run.stderr
    run=subprocess.run([sys.executable,'-m','alembic','upgrade','0020'],
        cwd=root,env=env,capture_output=True,text=True,timeout=60)
    assert run.returncode==0,run.stderr
    engine=create_engine(f'sqlite:///{dbfile}')
    with engine.connect() as db:
        names=set(inspect(db).get_table_names())
        assert {'monitor_review_events','monitor_evidence_citations'} <= names
    engine.dispose()
