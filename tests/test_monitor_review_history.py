"""v0.31.4 — append-only review history, concurrency, compatibility, and scoped reads."""
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from app import monitoring
from app.database import Base, get_db
from app.main import app
from app.models import ResearchMonitor, MonitorCheck, MonitorNotification, MonitorReviewEvent


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    engine = create_engine(f'sqlite:///{tmp_path / "history.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(monitoring, 'SessionLocal', factory)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            one = client.post('/api/projects',json={'title':'Case One'}).json()['id']
            two = client.post('/api/projects',json={'title':'Case Two'}).json()['id']
            with factory() as db:
                db.add(ResearchMonitor(id='mon',project_id=one,entity_id='d',subject_label='example.org',
                    kind='dns-a',interval_minutes=60,enabled=True,status='idle',created_at=monitoring.now()))
                db.add(MonitorCheck(id='check',project_id=one,monitor_id='mon',status='changed',
                    checked_at=monitoring.now(),baseline=False,change={'removed':['1.1.1.1']},source_url='',error=''))
                db.add(MonitorNotification(id='notice',project_id=one,monitor_id='mon',check_id='check',
                    title='DNS record changed',priority='high',read=False,created_at=monitoring.now()))
                db.commit()
            yield client, factory, one, two
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_review_and_reopen_preserve_previous_note(context):
    client,factory,one,two=context
    path=f'/api/projects/{one}/monitor-notifications/notice'
    original=client.get(f'/api/projects/{one}/monitor-notifications').json()[0]
    assert original['reviewRevision']==0
    note='Verified with second DNS source before graph changes.'
    a=client.post(path+'/review',json={'reviewed':True,'expectedReviewed':False,
        'expectedRevision':0,'note':note})
    assert a.status_code==200,a.text
    assert a.json()['reviewRevision']==1
    assert client.post(path+'/review',json={'reviewed':False,'expectedReviewed':True,
        'expectedRevision':0,'note':'stale'}).status_code==409
    b=client.post(path+'/review',json={'reviewed':False,'expectedReviewed':True,
        'expectedRevision':1,'note':'New source differs.'})
    assert b.status_code==200,b.text
    assert b.json()['reviewRevision']==2 and b.json()['reviewNote']==''
    rows=client.get(path+'/reviews').json()
    assert [(r['revision'],r['action']) for r in rows]==[(2,'reopened'),(1,'reviewed')]
    assert rows[0]['note']=='New source differs.' and rows[1]['note']==note
    assert rows[1]['reviewerId']=='legacy'
    assert rows[0]['fromReviewed'] and not rows[0]['toReviewed']
    # ABA-protection: a stale client that saw the original "unreviewed" state still fails.
    assert client.post(path+'/review',json={'reviewed':True,'expectedReviewed':False,
        'expectedRevision':0,'note':'Stale after ABA'}).status_code==409
    assert client.get(f'/api/projects/{two}/monitor-notifications/notice/reviews').status_code==404
    assert client.get(f'/api/projects/{one}/monitor-notifications/no-such-alert/reviews').status_code==404
    with factory() as db:
        assert db.query(MonitorReviewEvent).count()==2


def test_legacy_read_is_idempotent_and_logged_once(context):
    client, factory, one,_=context
    path=f'/api/projects/{one}/monitor-notifications/notice'
    assert client.post(path+'/read').status_code==200
    assert client.post(path+'/read').status_code==200
    assert client.get(path+'/reviews').json()[0]['action']=='acknowledged'
    with factory() as db:
        assert db.query(MonitorReviewEvent).count()==1
        assert db.get(MonitorNotification,'notice').review_revision==1


def test_history_limit_bounded(context):
    client,_,one,_=context
    path=f'/api/projects/{one}/monitor-notifications/notice'
    assert client.get(path+'/reviews?limit=-100').status_code==200
    assert client.get(path+'/reviews?limit=100000').status_code==200


def test_migration_0019_preserves_prior_current_note(tmp_path):
    root=__import__('pathlib').Path(__file__).resolve().parents[1]
    dbfile=tmp_path/'migrate.sqlite'
    env={**os.environ,'DATABASE_URL':f'sqlite:///{dbfile}','ATLAS_MONITORING_ENABLED':'0'}
    def alembic(target):
        res=subprocess.run([sys.executable,'-m','alembic','upgrade',target],cwd=root,env=env,
            capture_output=True,text=True,timeout=60)
        assert res.returncode==0,res.stderr
    alembic('0018')
    eng=create_engine(f'sqlite:///{dbfile}')
    with eng.begin() as db:
        db.execute(text("INSERT INTO projects (id,title,version,is_demo,created_at,updated_at) VALUES ('p1','Example',1,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        db.execute(text("""INSERT INTO research_monitors (id,project_id,entity_id,subject_label,kind,interval_minutes,enabled,status,last_hash,last_error,created_at)
             VALUES ('m1','p1','d','example.org','dns-a',60,1,'idle','','',CURRENT_TIMESTAMP)"""))
        db.execute(text("""INSERT INTO monitor_checks (id,project_id,monitor_id,status,checked_at,baseline,change,source_url,error)
             VALUES ('c1','p1','m1','changed',CURRENT_TIMESTAMP,0,'{}','','')"""))
        db.execute(text("""INSERT INTO monitor_notifications (id,project_id,monitor_id,check_id,title,read,priority,review_note,reviewed_by,created_at)
             VALUES ('n1','p1','m1','c1','Prior alert',1,'medium','Original v0.31.3 note','legacy',CURRENT_TIMESTAMP)"""))
    eng.dispose()
    alembic('0019')
    eng=create_engine(f'sqlite:///{dbfile}')
    with eng.connect() as db:
        columns={row['name'] for row in inspect(db).get_columns('monitor_notifications')}
        assert 'review_revision' in columns
        current=db.execute(text("SELECT review_note, review_revision FROM monitor_notifications WHERE id='n1'")).one()
        assert current==('Original v0.31.3 note',0)
        assert db.execute(text('SELECT count(*) FROM monitor_review_events')).scalar_one()==0
    eng.dispose()
