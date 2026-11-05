"""v0.20: provider snapshots, auditability, isolation and non-mutating monitoring."""
from datetime import timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db
from app import monitoring
from app.models import ResearchMonitor, MonitorNotification


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "monitor.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    local = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(monitoring, 'SessionLocal', local)
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED','0')
    def override():
        with local() as db:
            yield db
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c, local
    app.dependency_overrides.clear()
    engine.dispose()


def new_project(c):
    p=c.post('/api/projects', json={'title':'Research monitoring test'}).json()
    graph={'version':1,'title':'Research monitoring test','nodes':[
        {'id':'d','label':'example.org','type':'Domain'},
        {'id':'u','label':'exampleuser','type':'Username'},
        {'id':'p','label':'Example Inc','type':'Organization'}], 'edges':[], 'history':[]}
    assert c.put(f'/api/projects/{p["id"]}', json=graph).status_code == 200
    return p['id']


def add(c,pid,kind='dns-a',id='d',version=2):
    return c.post(f'/api/projects/{pid}/monitors',json={
        'kind':kind,'entityId':id,'intervalMinutes':60,'projectVersion':version})


def clear_manual_cooldown(local, monitor_id):
    with local() as db:
        row = db.get(ResearchMonitor, monitor_id)
        row.last_checked_at=monitoring.now()-timedelta(minutes=2)
        db.commit()


def test_monitor_baseline_change_history_and_ack(client,monkeypatch):
    c,local=client;pid=new_project(c)
    values=iter([{'records':['1.1.1.1']},{'records':['2.2.2.2']},
                 RuntimeError('offline'), {'records':['2.2.2.2']}])
    async def fake(kind,label):
        assert (kind,label)==('dns-a','example.org')
        result=next(values)
        if isinstance(result,Exception):raise result
        return result,'https://dns.google/resolve?name=example.org&type=A'
    monkeypatch.setattr(monitoring,'check_public_record',fake)
    create=add(c,pid);assert create.status_code==201,create.text
    mid=create.json()['id']
    first=c.post(f'/api/projects/{pid}/monitors/{mid}/run');assert first.status_code==200
    assert first.json()['status']=='baseline'
    assert c.get(f'/api/projects/{pid}/monitor-notifications').json()==[]
    # Enforce per-monitor manual cooldown.
    assert c.post(f'/api/projects/{pid}/monitors/{mid}/run').status_code==429
    clear_manual_cooldown(local,mid)
    second=c.post(f'/api/projects/{pid}/monitors/{mid}/run');assert second.status_code==200
    assert second.json()['status']=='changed'
    history=c.get(f'/api/projects/{pid}/monitors/{mid}/history').json()
    assert history[0]['change']=={'added':['2.2.2.2'],'removed':['1.1.1.1'],'modified':{}}
    alerts=c.get(f'/api/projects/{pid}/monitor-notifications').json();assert len(alerts)==1
    assert alerts[0]['read'] is False
    assert c.post(f'/api/projects/{pid}/monitor-notifications/{alerts[0]["id"]}/read').json()['read'] is True
    clear_manual_cooldown(local,mid)
    third=c.post(f'/api/projects/{pid}/monitors/{mid}/run');assert third.json()['status']=='error'
    # Transient provider errors don't erase the good baseline or create extra notifications.
    with local() as db:
        row=db.get(ResearchMonitor,mid)
        assert row.last_snapshot=={'records':['2.2.2.2']}
    clear_manual_cooldown(local,mid)
    fourth=c.post(f'/api/projects/{pid}/monitors/{mid}/run');assert fourth.json()['status']=='unchanged'
    assert len(c.get(f'/api/projects/{pid}/monitor-notifications').json())==1
    assert c.get(f'/api/projects/{pid}').json()['version']==2
    assert c.delete(f'/api/projects/{pid}/monitors/{mid}').status_code==200
    assert c.get(f'/api/projects/{pid}/monitors').json()==[]
    assert c.get(f'/api/projects/{pid}/monitor-notifications').json()==[]


def test_monitor_validation_and_project_scoping(client):
    c,_=client;pid=new_project(c);other=new_project(c)
    assert add(c,pid,version=1).status_code==409
    assert add(c,pid,kind='github-profile',id='d').status_code==422
    assert add(c,pid,kind='dns-mx',id='p').status_code==422
    monitor=add(c,pid,kind='github-profile',id='u')
    assert monitor.status_code==201
    mid=monitor.json()['id']
    assert add(c,pid,kind='github-profile',id='u').status_code==409
    assert c.get(f'/api/projects/{other}/monitors/{mid}/history').status_code==404
    assert c.post(f'/api/projects/{other}/monitors/{mid}/run').status_code==404
    assert c.delete(f'/api/projects/{other}/monitors/{mid}').status_code==404
    assert c.post(f'/api/projects/{pid}/monitors/{mid}/state',json={'enabled':False}).json()['enabled'] is False
    assert c.post(f'/api/projects/{pid}/monitors/{mid}/state',json={'enabled':True}).json()['enabled'] is True


def test_monitor_does_not_follow_renamed_entity(client, monkeypatch):
    c,local=client;pid=new_project(c)
    mid=add(c,pid).json()['id']
    graph=c.get(f'/api/projects/{pid}').json()
    graph['nodes'][0]['label']='other.org'
    assert c.put(f'/api/projects/{pid}',json=graph).status_code==200
    async def forbidden(kind,label):
        raise AssertionError('Provider should not be called after entity rename')
    monkeypatch.setattr(monitoring,'check_public_record',forbidden)
    result=c.post(f'/api/projects/{pid}/monitors/{mid}/run')
    assert result.status_code==409
    row=c.get(f'/api/projects/{pid}/monitors').json()[0]
    assert row['enabled'] is False
    assert 'renamed' in row['lastError']


def test_monitor_social_metadata_restrictions():
    sample={'status':'found','metadata':{'accountId':'54321','username':'sample','publicDisplayName':'Sample',
                                       'profileUrl':'https://github.com/sample','publicBio':'sensitive bio'}}
    normalized=monitoring.normalize_social(sample,'github')
    assert normalized['accountId']=='54321'
    assert 'publicBio' not in normalized
    assert monitoring.compute_delta({'records':['one','two']},{'records':['two','three']})['removed']==['one']
    with pytest.raises(ValueError):monitoring.normalize_social({'status':'not_found'},'github')
    with pytest.raises(ValueError):monitoring.normalize_dns({'Status':3},'A')
    assert monitoring.snapshot_digest({'records':['a','b']})==monitoring.snapshot_digest({'records':['a','b']})


def test_scheduled_check_opt_in_and_persistence(client,monkeypatch):
    c,local=client;pid=new_project(c)
    mid=add(c,pid).json()['id']
    async def fake(kind,label): return {'records':['203.0.113.4']},'https://dns.google/resolve'
    monkeypatch.setattr(monitoring,'check_public_record',fake)
    import asyncio
    result=asyncio.run(monitoring.run_check(mid,scheduled=True))
    assert result['status']=='baseline'
    assert asyncio.run(monitoring.run_check(mid,scheduled=True)) is None  # next_due in future
    # Persisted history is accessible even with automatic scheduling disabled.
    assert len(c.get(f'/api/projects/{pid}/monitors/{mid}/history').json())==1
    assert c.get('/api/monitoring/catalog').json()['scheduledEnabled'] is False
    assert c.get(f'/api/projects/{pid}/monitors').json()[0]['nextDueAt'] is not None


def test_project_delete_cascades_monitoring_records(client,monkeypatch):
    c,local=client;pid=new_project(c);other=new_project(c)
    mid=add(c,pid).json()['id']
    async def fake(kind,label):return {'records':['x']},'https://dns.google/resolve'
    monkeypatch.setattr(monitoring,'check_public_record',fake)
    assert c.post(f'/api/projects/{pid}/monitors/{mid}/run').status_code==200
    delete=c.request('DELETE',f'/api/projects/{pid}',json={'title':'Research monitoring test','projectVersion':2})
    assert delete.status_code==200,delete.text
    assert c.get(f'/api/projects/{pid}/monitors').status_code==404
    assert c.get(f'/api/projects/{other}/monitors').status_code==200


def test_embedded_scheduler_processes_due_check_once(client,monkeypatch):
    c,local=client;pid=new_project(c)
    mid=add(c,pid).json()['id']
    called=[]
    async def fake(kind,label):
        called.append((kind,label))
        return {'records':['192.0.2.10']},'https://dns.google/resolve'
    monkeypatch.setattr(monitoring,'check_public_record',fake)
    import asyncio
    async def monitor_cycle():
        stop=asyncio.Event()
        worker=asyncio.create_task(monitoring.scheduler(stop))
        for _ in range(30):
            if called:
                break
            await asyncio.sleep(0.03)
        stop.set()
        await asyncio.wait_for(worker,timeout=1)
    asyncio.run(monitor_cycle())
    assert called == [('dns-a','example.org')]
    assert len(c.get(f'/api/projects/{pid}/monitors/{mid}/history').json())==1



def test_stale_inflight_check_can_be_recovered(client, monkeypatch):
    c,local=client;pid=new_project(c)
    mid=add(c,pid).json()['id']
    with local() as db:
        row=db.get(ResearchMonitor,mid)
        row.status='running';row.running_since=monitoring.now()-timedelta(minutes=8)
        db.commit()
    async def fake(kind,label):return {'records':['192.0.2.10']},'https://dns.google/resolve'
    monkeypatch.setattr(monitoring,'check_public_record',fake)
    response=c.post(f'/api/projects/{pid}/monitors/{mid}/run')
    assert response.status_code==200,response.text
    assert response.json()['status']=='baseline'
    with local() as db:
        assert db.get(ResearchMonitor,mid).running_since is None
