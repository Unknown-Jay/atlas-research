"""v0.22 durable jobs: claims, leases, API, worker and monitoring isolation."""
from datetime import timedelta
import asyncio
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import background_services, job_queue, monitoring, workflows
from app.database import Base, get_db
from app.main import app
from app.models import BackgroundJob, WorkflowRun, MonitorCheck


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.setenv('ATLAS_BACKGROUND_MODE', 'external')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    workflows.PROVIDER_TIMES.clear()  # Shared provider-budget state must not leak across tests.
    engine = create_engine(f'sqlite:///{tmp_path / "jobs.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(background_services, 'SessionLocal', factory)
    monkeypatch.setattr(monitoring, 'SessionLocal', factory)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = override
    with TestClient(app) as client:
        p = client.post('/api/projects', json={'title':'Test durable worker'}).json()
        graph = {'title':'Test durable worker','version':1, 'nodes':[
            {'id':'d1','label':'example.org','type':'Domain'}], 'edges':[], 'history':[]}
        assert client.put(f'/api/projects/{p["id"]}',json=graph).status_code == 200
        yield client, factory, p['id']
    app.dependency_overrides.clear()
    engine.dispose()


def test_external_workflow_is_queued_and_reviewable(sample, monkeypatch):
    client, factory, pid = sample
    calls = []
    async def fake(step, label):
        calls.append(step)
        return {'provider':step,'findings':[{'type':'Domain','label':step+'.example.org',
                'relation':'observation','citation':'Public source','sourceUrl':'https://example.org/evidence'}]}
    monkeypatch.setattr(workflows, 'execute_step', fake)
    start = client.post(f'/api/projects/{pid}/workflows',json={
        'template':'domain-footprint','entityIds':['d1'],'maxRetries':1})
    assert start.status_code == 202, start.text
    wid = start.json()['id']
    assert calls == []  # The API must never call a public provider in external mode.
    listed = client.get(f'/api/projects/{pid}/background-jobs').json()
    assert len(listed) == 1 and listed[0]['status'] == 'queued'
    with factory() as db:
        job = job_queue.claim(db, owner='test')
    assert job['kind'] == 'workflow' and job['target_id'] == wid
    assert asyncio.run(background_services.execute_job(job)) == 'completed'
    with factory() as db:
        assert job_queue.finish(db, job['id'],job['token'])
    outcome = client.get(f'/api/projects/{pid}/workflows/{wid}').json()
    assert outcome['status'] == 'awaiting_review'
    assert outcome['findingCount'] == 4
    assert client.get(f'/api/projects/{pid}').json()['edges'] == []
    accepted = client.post(f'/api/projects/{pid}/workflows/{wid}/approve', json={
        'indices':[0], 'projectVersion':2})
    assert accepted.status_code == 200, accepted.text
    assert len(client.get(f'/api/projects/{pid}').json()['edges']) == 1


def test_cancel_queued_workflow_does_not_start_provider(sample, monkeypatch):
    client, factory, pid = sample
    async def no_call(*args):
        raise AssertionError('Cancelled job cannot execute')
    monkeypatch.setattr(workflows,'execute_step',no_call)
    wid=client.post(f'/api/projects/{pid}/workflows',json={
        'template':'domain-footprint','entityIds':['d1']}).json()['id']
    stop = client.post(f'/api/projects/{pid}/workflows/{wid}/cancel')
    assert stop.status_code == 200
    with factory() as db:
        assert job_queue.claim(db, owner='test') is None
        job = db.scalar(select(BackgroundJob))
        assert job.status == 'cancelled'
    assert client.get(f'/api/projects/{pid}/workflows/{wid}').json()['status'] == 'cancelled'


def test_lease_expiration_reclaim_and_fencing(sample):
    client, factory, pid = sample
    wid=client.post(f'/api/projects/{pid}/workflows',json={
        'template':'domain-footprint','entityIds':['d1']}).json()['id']
    with factory() as db:
        first=job_queue.claim(db, owner='one')
        assert first
        assert job_queue.claim(db, owner='two') is None
        row=db.get(BackgroundJob,first['id'])
        row.lease_until=job_queue.now()-timedelta(seconds=10)
        db.commit()
        second=job_queue.claim(db, owner='two')
        assert second and second['token']!=first['token']
        assert second['attempt']==2
        assert job_queue.heartbeat(db,first['id'],first['token']) is False
        assert job_queue.finish(db,first['id'],first['token']) is False
        ctx=workflows.WORKER_LEASE.set(first['token'])
        try:
            with pytest.raises(workflows.LeaseLost):
                workflows._write_state(factory,wid,status='awaiting_review')
        finally:
            workflows.WORKER_LEASE.reset(ctx)
        assert job_queue.heartbeat(db,second['id'],second['token']) is True
        assert job_queue.finish(db,second['id'],second['token']) is True


def test_monitor_check_queued_and_no_graph_mutation(sample, monkeypatch):
    client, factory, pid = sample
    result=client.post(f'/api/projects/{pid}/monitors',json={
        'kind':'dns-a','entityId':'d1','intervalMinutes':60,'projectVersion':2})
    assert result.status_code==201, result.text
    mid=result.json()['id']
    async def fake(kind,label):
        assert kind=='dns-a' and label=='example.org'
        return {'records':['192.0.2.1']},'https://dns.google/resolve?name=example.org&type=A'
    monkeypatch.setattr(monitoring,'check_public_record',fake)
    queued=client.post(f'/api/projects/{pid}/monitors/{mid}/run')
    assert queued.status_code==202 and queued.json()['status']=='queued'
    with factory() as db: job=job_queue.claim(db,owner='test')
    assert job['kind']=='monitor' and job['trigger']=='manual'
    assert asyncio.run(background_services.execute_job(job))=='completed'
    with factory() as db:
        assert job_queue.finish(db,job['id'],job['token'])
        records=db.scalars(select(MonitorCheck).where(MonitorCheck.monitor_id==mid)).all()
        assert len(records)==1 and records[0].status=='baseline'
    assert client.get(f'/api/projects/{pid}').json()['version']==2
    assert client.get(f'/api/projects/{pid}').json()['edges']==[]


def test_scheduler_queues_only_due_monitors(sample, monkeypatch):
    client, factory, pid=sample
    mid=client.post(f'/api/projects/{pid}/monitors',json={
        'kind':'dns-a','entityId':'d1','intervalMinutes':60,'projectVersion':2}).json()['id']
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED','1')
    async def once():
        stop=asyncio.Event()
        task=asyncio.create_task(background_services.scheduler(stop,interval=0.02))
        await asyncio.sleep(0.07)
        stop.set()
        await task
    asyncio.run(once())
    with factory() as db:
        jobs=db.scalars(select(BackgroundJob).where(BackgroundJob.target_id==mid)).all()
        assert len(jobs)==1 and jobs[0].trigger=='scheduled'


def test_exhausted_jobs_are_terminalized(sample):
    client,factory,pid=sample
    wid=client.post(f'/api/projects/{pid}/workflows',json={
        'template':'domain-footprint','entityIds':['d1']}).json()['id']
    with factory() as db:
        row=db.scalar(select(BackgroundJob))
        row.attempts=job_queue.MAX_JOB_ATTEMPTS
        db.commit()
        assert job_queue.maintenance(db)==1
        db.refresh(row)
        assert row.status=='failed'
        assert db.get(WorkflowRun,wid).status=='interrupted'


def test_service_heartbeat_and_status(sample):
    client,factory,pid=sample
    initial=client.get('/api/system/background')
    assert initial.status_code == 200
    assert initial.json()['mode'] == 'external'
    assert initial.json()['services']['worker']['online'] is False
    with factory() as db:
        job_queue.service_heartbeat(db,'worker','local-test-worker')
        job_queue.service_heartbeat(db,'scheduler','local-test-scheduler')
    healthy=client.get('/api/system/background').json()['services']
    assert healthy['worker']['online'] is True
    assert healthy['scheduler']['online'] is True
