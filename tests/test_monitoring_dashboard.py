"""v0.31.3 monitoring dashboard: deterministic triage, evidence context, authorization and no graph writes."""
from datetime import timedelta
import asyncio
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
from app.models import AuditEvent, ResearchMonitor, MonitorNotification


@pytest.fixture
def environment(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    engine = create_engine(f'sqlite:///{tmp_path / "monitoring.db"}', connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(monitoring, 'SessionLocal', factory)
    def override():
        with factory() as session:
            yield session
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            yield client, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def project(client, title='Monitoring Case'):
    created = client.post('/api/projects', json={'title': title})
    assert created.status_code == 201, created.text
    pid = created.json()['id']
    graph = {'version': 1, 'title': title,
             'nodes':[{'id':'node','type':'Domain','label':'example.org'}], 'edges':[]}
    updated = client.put(f'/api/projects/{pid}',json=graph)
    assert updated.status_code == 200, updated.text
    return pid


def monitor(client, pid):
    result = client.post(f'/api/projects/{pid}/monitors',json={
        'entityId':'node','kind':'dns-a','intervalMinutes':60,'projectVersion':2})
    assert result.status_code == 201, result.text
    return result.json()['id']


def generate_alert(client, factory, monkeypatch, pid, *, first=('1.1.1.1',), after=('2.2.2.2',)):
    mid = monitor(client, pid)
    values = iter((first, after))
    async def provider(kind, label):
        assert (kind, label) == ('dns-a','example.org')
        return {'records':list(next(values))}, 'https://dns.google/resolve?name=example.org&type=A'
    monkeypatch.setattr(monitoring,'check_public_record',provider)
    first_check = client.post(f'/api/projects/{pid}/monitors/{mid}/run')
    assert first_check.status_code == 200 and first_check.json()['status'] == 'baseline', first_check.text
    with factory() as db:
        row=db.get(ResearchMonitor,mid)
        row.last_checked_at = monitoring.now()-timedelta(minutes=2)
        db.commit()
    second_check = client.post(f'/api/projects/{pid}/monitors/{mid}/run')
    assert second_check.status_code == 200 and second_check.json()['status'] == 'changed',second_check.text
    return mid


def test_priority_is_review_urgency_not_attribution():
    assert monitoring.alert_priority('dns-a',{'removed':['1.1.1.1'],'added':[]}) == 'high'
    assert monitoring.alert_priority('dns-ns',{'removed':[],'added':['ns1.example']}) == 'medium'
    assert monitoring.alert_priority('github-profile',{'modified':{'accountId':{'previous':'1','current':'2'}}}) == 'high'
    assert monitoring.alert_priority('gitlab-profile',{'modified':{'displayName':{'previous':'A','current':'B'}}}) == 'medium'


def test_empty_dashboard_and_no_mutation(environment):
    client, _ = environment
    pid = project(client)
    before = client.get(f'/api/projects/{pid}').json()
    response = client.get(f'/api/projects/{pid}/monitoring/dashboard')
    assert response.status_code == 200,response.text
    data = response.json()
    assert data['monitorCount'] == data['unreviewedCount'] == 0
    assert data['recentAlerts'] == data['recentChecks'] == []
    assert data['monitorHealth']['pending'] == 0
    assert client.get(f'/api/projects/{pid}').json()['version'] == before['version']


def test_dashboard_priorities_reviews_reopening_and_stale_updates(environment,monkeypatch):
    client,factory=environment
    pid=project(client)
    other=project(client,'Other Case')
    mid=generate_alert(client,factory,monkeypatch,pid)
    before=client.get(f'/api/projects/{pid}').json()
    data=client.get(f'/api/projects/{pid}/monitoring/dashboard').json()
    assert data['monitorCount']==1 and data['monitorHealth']['healthy']==1
    assert data['unreviewedCount']==1 and data['unreviewedPriority']['high']==1
    alert=data['recentAlerts'][0]
    assert alert['priority']=='high' and alert['kind']=='dns-a'
    assert alert['change']['removed']==['1.1.1.1']
    assert alert['sourceUrl'].startswith('https://dns.google/resolve?')
    assert client.get(f'/api/projects/{other}/monitoring/dashboard').json()['unreviewedCount']==0
    review_path=f'/api/projects/{pid}/monitor-notifications/{alert["id"]}/review'
    assert client.post(review_path,json={'reviewed':True,'expectedReviewed':False,'note':'  '}).status_code==422
    assert client.post(review_path,json={'reviewed':True,'expectedReviewed':True,'note':'Confirmed difference'}).status_code==422
    reviewed=client.post(review_path,json={'reviewed':True,'expectedReviewed':False,'note':'Verify the old A record independently.'})
    assert reviewed.status_code==200,reviewed.text
    assert reviewed.json()['read'] and reviewed.json()['reviewedAt'] and reviewed.json()['reviewNote'].startswith('Verify')
    assert client.get(f'/api/projects/{pid}/monitoring/dashboard').json()['unreviewedCount']==0
    assert client.post(review_path,json={'reviewed':True,'expectedReviewed':False,'note':'Overwriting old review'}).status_code==409
    reopened=client.post(review_path,json={'reviewed':False,'expectedReviewed':True,'note':''})
    assert reopened.status_code==200 and not reopened.json()['read'] and reopened.json()['reviewNote']==''
    assert client.get(f'/api/projects/{pid}/monitoring/dashboard').json()['unreviewedCount']==1
    assert client.post(f'/api/projects/{other}/monitor-notifications/{alert["id"]}/review',
                       json={'reviewed':True,'expectedReviewed':False,'note':'Unsafe'}).status_code==404
    assert client.get(f'/api/projects/{pid}').json()['version']==before['version']
    with factory() as db:
        operations = [row.operation for row in db.scalars(select(AuditEvent).where(AuditEvent.project_id==pid))]
    assert 'monitor_alert_reviewed' in operations and 'monitor_alert_reopened' in operations


def test_monitor_error_does_not_create_alert_or_erase_baseline(environment, monkeypatch):
    client, factory = environment
    pid=project(client)
    mid=monitor(client,pid)
    count=[0]
    async def provider(kind,label):
        count[0]+=1
        if count[0]==2:
            raise RuntimeError('Provider down')
        return {'records':['1.1.1.1']},'https://dns.google/resolve'
    monkeypatch.setattr(monitoring,'check_public_record',provider)
    assert client.post(f'/api/projects/{pid}/monitors/{mid}/run').json()['status']=='baseline'
    with factory() as db:
        row=db.get(ResearchMonitor,mid)
        row.last_checked_at=monitoring.now()-timedelta(minutes=2)
        db.commit()
    assert client.post(f'/api/projects/{pid}/monitors/{mid}/run').json()['status']=='error'
    data=client.get(f'/api/projects/{pid}/monitoring/dashboard').json()
    assert data['monitorHealth']['attention']==1
    assert data['unreviewedCount']==0
    assert data['recentChecks'][0]['status']=='error'
    with factory() as db:
        assert db.get(ResearchMonitor,mid).last_snapshot=={'records':['1.1.1.1']}


def test_legacy_acknowledgement_remains_backward_compatible(environment,monkeypatch):
    client, factory = environment
    pid=project(client)
    generate_alert(client,factory,monkeypatch,pid,first=('1.1.1.1',),after=('1.1.1.1','2.2.2.2'))
    alert=client.get(f'/api/projects/{pid}/monitor-notifications').json()[0]
    assert alert['priority']=='medium'
    result=client.post(f'/api/projects/{pid}/monitor-notifications/{alert["id"]}/read')
    assert result.status_code==200 and result.json()['read']
    assert client.get(f'/api/projects/{pid}/monitoring/dashboard').json()['unreviewedCount']==0


def test_migration_0018_preserves_existing_alerts(tmp_path):
    root=__import__('pathlib').Path(__file__).resolve().parents[1]
    dbfile=tmp_path/'migrate.sqlite'
    env={**os.environ,'DATABASE_URL':f'sqlite:///{dbfile}','ATLAS_MONITORING_ENABLED':'0'}
    def alembic(target):
        run=subprocess.run([sys.executable,'-m','alembic','upgrade',target],cwd=root,env=env,
                           capture_output=True,text=True,timeout=45)
        assert run.returncode==0,run.stderr
    alembic('0017')
    eng=create_engine(f'sqlite:///{dbfile}')
    from sqlalchemy import text
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO projects (id,title,version,is_demo,created_at,updated_at) VALUES ('p1','Example',1,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        conn.execute(text("""INSERT INTO research_monitors (id,project_id,entity_id,subject_label,kind,interval_minutes,enabled,status,last_hash,last_error,created_at)
                 VALUES ('m1','p1','d','example.org','dns-a',60,1,'idle','','',CURRENT_TIMESTAMP)"""))
        conn.execute(text("""INSERT INTO monitor_checks (id,project_id,monitor_id,status,checked_at,baseline,change,source_url,error)
                 VALUES ('c1','p1','m1','changed',CURRENT_TIMESTAMP,0,'{}','','')"""))
        conn.execute(text("""INSERT INTO monitor_notifications (id,project_id,monitor_id,check_id,title,read,created_at)
                 VALUES ('a1','p1','m1','c1','Original notice',0,CURRENT_TIMESTAMP)"""))
    eng.dispose()
    alembic('0018')
    engine=create_engine(f'sqlite:///{dbfile}')
    with engine.connect() as conn:
        cols={c['name'] for c in inspect(conn).get_columns('monitor_notifications')}
        assert {'priority','review_note','reviewed_at','reviewed_by'} <= cols
        old=conn.execute(text("SELECT title,priority,read FROM monitor_notifications WHERE id='a1'")).one()
        assert old==('Original notice','medium',0)
    engine.dispose()
    downgrade=subprocess.run([sys.executable,'-m','alembic','downgrade','0017'],cwd=root,env=env,
                            capture_output=True,text=True,timeout=45)
    assert downgrade.returncode==0,downgrade.stderr
    alembic('0018')
    engine=create_engine(f'sqlite:///{dbfile}')
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM monitor_notifications WHERE id='a1'")).scalar_one()==1
    engine.dispose()



def test_user_mode_requires_case_grant_and_editor_review(tmp_path,monkeypatch):
    from app.admin_security import password_hash, _FAILED
    from app import security
    monkeypatch.setenv('ATLAS_ACCESS_MODE','legacy')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN','1')
    token='test-monitor-dashboard-bearer-token-abcdefghijklmnopqrstuvwxyz'
    monkeypatch.setenv('ATLAS_API_TOKEN',token)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED','1')
    owner_password='very-long-owner-password-for-the-test'
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH',password_hash(owner_password,salt=b'a'*24))
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED','0')
    engine=create_engine(f'sqlite:///{tmp_path / "users.db"}',connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    monkeypatch.setattr(security,'SessionLocal',factory)
    _FAILED.clear()
    def override():
        with factory() as session: yield session
    app.dependency_overrides[get_db]=override
    try:
        with TestClient(app,base_url='http://127.0.0.1:8000') as owner:
            h={'Authorization':'Bearer '+token}
            pid=owner.post('/api/projects',headers=h,json={'title':'A'}).json()['id']
            other=owner.post('/api/projects',headers=h,json={'title':'B'}).json()['id']
            login=owner.post('/api/admin/login',json={'password':owner_password})
            assert login.status_code==200,login.text
            csrf={'X-Atlas-CSRF':login.json()['csrfToken']}
            viewer=owner.post('/api/admin/users',headers=csrf,json={
                'username':'reviewer01','role':'viewer','password':'very-long-viewer-password-123'}).json()['id']
            editor=owner.post('/api/admin/users',headers=csrf,json={
                'username':'editor01','role':'analyst','password':'very-long-editor-password-456'}).json()['id']
            for identity,role in ((viewer,'viewer'),(editor,'editor')):
                assert owner.put(f'/api/admin/users/{identity}/projects/{pid}',headers=csrf,json={'role':role}).status_code==200
            from app.models import ResearchMonitor,MonitorCheck,MonitorNotification
            with factory() as db:
                db.add(ResearchMonitor(id='testmon',project_id=pid,entity_id='d',subject_label='example.org',
                    kind='dns-a',interval_minutes=60,enabled=True,status='idle',created_at=monitoring.now()))
                db.add(MonitorCheck(id='testcheck',project_id=pid,monitor_id='testmon',
                    status='changed',checked_at=monitoring.now(),baseline=False,
                    change={'added':[],'removed':['1.1.1.1'],'modified':{}},source_url='',error=''))
                db.add(MonitorNotification(id='testalert',project_id=pid,monitor_id='testmon',
                    check_id='testcheck',title='DNS changed',priority='high',read=False,created_at=monitoring.now()))
                db.commit()
            monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
            review=f'/api/projects/{pid}/monitor-notifications/testalert/review'
            with TestClient(app,base_url='http://127.0.0.1:8000') as c:
                assert c.get(f'/api/projects/{pid}/monitoring/dashboard').status_code==401
                assert c.post('/api/access/login',json={'username':'reviewer01','password':'very-long-viewer-password-123'}).status_code==200
                assert c.get(f'/api/projects/{pid}/monitoring/dashboard').json()['unreviewedCount']==1
                assert c.get(f'/api/projects/{other}/monitoring/dashboard').status_code==404
                assert c.post(review,json={'reviewed':True,'expectedReviewed':False,'note':'Viewer cannot write'}).status_code==403
                assert c.post(review,headers={'Authorization':'Bearer '+token},
                              json={'reviewed':True,'expectedReviewed':False,'note':'Token bypass'}).status_code==403
            with TestClient(app,base_url='http://127.0.0.1:8000') as c:
                login=c.post('/api/access/login',json={'username':'editor01','password':'very-long-editor-password-456'})
                assert login.status_code==200,login.text
                assert c.post(review,json={'reviewed':True,'expectedReviewed':False,'note':'No CSRF'}).status_code==403
                r=c.post(review,headers={'X-Atlas-CSRF':login.json()['csrfToken']},
                         json={'reviewed':True,'expectedReviewed':False,'note':'Checked provider change; investigate source.'})
                assert r.status_code==200,r.text
                assert r.json()['reviewedBy']==editor
                assert c.get(f'/api/projects/{pid}/monitoring/dashboard').json()['unreviewedCount']==0
                assert owner.delete(f'/api/admin/users/{editor}/projects/{pid}',headers=csrf).status_code in (200,204)
                assert c.get(f'/api/projects/{pid}/monitoring/dashboard').status_code==404
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()
