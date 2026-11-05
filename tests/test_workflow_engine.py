"""v0.16 workflow lifecycle: bounded batches, cancellation, retries and approval."""
import asyncio
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app import workflows


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    workflows.PROVIDER_TIMES.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "workflow.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as cli:
        yield cli
        for task in list(workflows.TASKS.values()):
            task.cancel()
    app.dependency_overrides.clear()
    engine.dispose()


def project(client, kind='Domain'):
    pid = client.post('/api/projects', json={'title': 'Workflow sandbox'}).json()['id']
    graph = {'version': 1, 'title': 'Workflow sandbox',
             'nodes': [{'id': 'n1', 'type': kind, 'label':
                        {'Domain': 'example.org', 'Username': 'exampletest',
                         'Phone': '+358401234567', 'Email':'research@example.org'}[kind]}],
             'edges': [], 'history': []}
    assert client.put(f'/api/projects/{pid}', json=graph).status_code == 200
    return pid


def start(client, pid, template='domain-footprint', retries=1):
    return client.post(f'/api/projects/{pid}/workflows', json={
        'template': template, 'entityIds': ['n1'], 'maxRetries': retries})


def done(client, pid, rid, timeout=4):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        data = client.get(f'/api/projects/{pid}/workflows/{rid}').json()
        if data['status'] not in ('queued', 'running'):
            return data
        time.sleep(.025)
    raise AssertionError('Workflow did not finish: ' + repr(data))


def fake_finding(step, label):
    return {'provider': step, 'findings': [{
        'type':'Domain', 'label':f'{step}.example.org', 'relation':'public observation',
        'sourceUrl':f'https://records.example.org/{step}', 'citation':f'{step} record',
        'notes':'A public infrastructure observation, not ownership.', 'externalId':''}]}


def test_bounded_chain_stages_findings_then_approves_selected_only(client, monkeypatch):
    async def fake(step, label):
        return fake_finding(step,label)
    monkeypatch.setattr(workflows,'execute_step',fake)
    pid=project(client)
    start_response=start(client,pid)
    assert start_response.status_code==202, start_response.text
    rid=start_response.json()['id']
    result=done(client,pid,rid)
    assert result['status']=='awaiting_review'
    assert result['totalSteps']==4 and result['stepCount']==4
    assert len(result['findings'])==4
    assert all(row['entityId']=='n1' and row['citation'] for row in result['findings'])
    original=client.get(f'/api/projects/{pid}').json()
    assert original['version']==2 and len(original['edges'])==0
    bad=client.post(f'/api/projects/{pid}/workflows/{rid}/approve',json={'indices':[0,0],'projectVersion':2})
    assert bad.status_code==422
    result=client.post(f'/api/projects/{pid}/workflows/{rid}/approve',json={'indices':[0,2],'projectVersion':2})
    assert result.status_code==200, result.text
    assert result.json()['imported']==2
    stored=client.get(f'/api/projects/{pid}').json()
    assert stored['version']==3 and len(stored['edges'])==2 and len(stored['nodes'])==3
    assert stored['edges'][0]['provider']=='rdap'
    assert 'Workflow' in stored['edges'][0]['notes']
    assert client.post(f'/api/projects/{pid}/workflows/{rid}/approve',json={'indices':[0],'projectVersion':3}).status_code==409


def test_retry_is_bounded_and_only_transient(client,monkeypatch):
    attempts={}
    async def flaky(step,label):
        attempts[step]=attempts.get(step,0)+1
        if attempts[step]==1:raise HTTPException(503,'Temporary provider error')
        return {'provider':step,'findings':[]}
    monkeypatch.setattr(workflows,'execute_step',flaky)
    pid=project(client)
    run=start(client,pid,retries=1).json()
    result=done(client,pid,run['id'])
    assert result['status']=='completed'
    assert all(x['attempts']==2 for x in result['steps'])
    assert sum(attempts.values())==8
    assert len(client.get(f'/api/projects/{pid}').json()['edges'])==0


def test_cancel_and_manual_retry(client,monkeypatch):
    waiting=asyncio.Event()
    async def slow(step,label):
        waiting.set()
        await asyncio.sleep(3)
        return fake_finding(step,label)
    monkeypatch.setattr(workflows,'execute_step',slow)
    pid=project(client)
    rid=start(client,pid).json()['id']
    stop=client.post(f'/api/projects/{pid}/workflows/{rid}/cancel')
    assert stop.status_code==200
    result=done(client,pid,rid)
    assert result['status']=='cancelled'
    assert not client.get(f'/api/projects/{pid}').json()['edges']
    async def empty(step,label):return {'provider':step,'findings':[]}
    monkeypatch.setattr(workflows,'execute_step',empty)
    retry=client.post(f'/api/projects/{pid}/workflows/{rid}/retry')
    assert retry.status_code==202
    assert retry.json()['id']!=rid
    assert done(client,pid,retry.json()['id'])['status']=='completed'


def test_invalid_inputs_and_wrong_project_are_rejected(client,monkeypatch):
    pid=project(client)
    other=project(client,'Username')
    assert start(client,pid,'username-profiles').status_code==422
    assert client.post(f'/api/projects/{pid}/workflows',json={'template':'domain-footprint','entityIds':['n1']*5}).status_code==422
    async def empty(step,label):return {'provider':step,'findings':[]}
    monkeypatch.setattr(workflows,'execute_step',empty)
    rid=start(client,pid).json()['id']
    assert client.get(f'/api/projects/{other}/workflows/{rid}').status_code==404
    assert done(client,pid,rid)['status']=='completed'
    assert len(client.get(f'/api/projects/{pid}/workflows').json())==1


def test_approval_version_conflict_and_dismissal(client,monkeypatch):
    async def fake(step,label):return fake_finding(step,label)
    monkeypatch.setattr(workflows,'execute_step',fake)
    pid=project(client)
    rid=start(client,pid).json()['id']
    assert done(client,pid,rid)['status']=='awaiting_review'
    res=client.post(f'/api/projects/{pid}/workflows/{rid}/approve',json={'indices':[0],'projectVersion':1})
    assert res.status_code==409
    res=client.post(f'/api/projects/{pid}/workflows/{rid}/approve',json={'indices':[],'projectVersion':2})
    assert res.status_code==200 and res.json()['status']=='dismissed'
    assert client.get(f'/api/projects/{pid}').json()['version']==2


def test_workflow_dashboard_and_bounded_source(client):
    catalog=client.get('/api/workflows/catalog').json()
    assert {x['id'] for x in catalog}==set(workflows.TEMPLATES)
    assert all(len(x['steps'])<=5 for x in catalog)
    assert 'domain-infrastructure-chain' in {x['id'] for x in catalog}
    frontend=client.get('/').text
    assert 'atlas-workflow-backdrop' in frontend
    assert 'v0.16' in frontend
    assert 'workflow run domain-footprint' in frontend


def test_provider_budget_prevents_extra_network_calls(client, monkeypatch):
    called=[]
    async def fake(step, label):
        called.append(step)
        return fake_finding(step, label)
    monkeypatch.setattr(workflows, 'execute_step', fake)
    # Saturate RDAP in this process: skip it, run other allowed providers.
    from collections import deque
    import time
    workflows.PROVIDER_TIMES['rdap'] = deque([time.monotonic()] * workflows.PROVIDER_REQUESTS_PER_MINUTE)
    pid=project(client)
    rid=start(client,pid).json()['id']
    data=done(client,pid,rid)
    assert 'rdap' not in called
    assert data['steps'][0]['status']=='rate_limited'
    assert any(e['message'].startswith('Local provider') for e in data['errors'])
    assert data['status']=='awaiting_review'  # other transforms still produced reviewable findings
