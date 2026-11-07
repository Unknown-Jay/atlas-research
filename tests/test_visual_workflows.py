"""v0.31.0: typed DAGs, bounded execution, audit, provenance and user permissions."""
import asyncio
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import security, transform_hub, visual_workflows
from app.admin_security import _FAILED, password_hash
from app.database import Base, get_db
from app.main import app, CALLS
from app.models import AuditEvent, VisualWorkflowRun

TOKEN='atlas-visual-workflows-test-token-abcdefghijklmnopqrstuvwxyz'
OWNER='visual-workflows-owner-password'
STAFF='visual-workflows-analyst-password'


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER, salt=b'z'*24))
    monkeypatch.setenv('ATLAS_ACCESS_MODE','legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED','0')
    monkeypatch.delenv('ATLAS_DISABLED_CONNECTORS', raising=False)
    for adapter in transform_hub.ADAPTERS.values():
        for secret in adapter.manifest.secrets: monkeypatch.delenv(secret, raising=False)
    _FAILED.clear();CALLS.clear()
    engine=create_engine(f'sqlite:///{tmp_path / "visual.db"}',connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
    monkeypatch.setattr(security,'SessionLocal',factory)
    def override():
        with factory() as db:yield db
    app.dependency_overrides[get_db]=override
    try:
        with TestClient(app,base_url='http://127.0.0.1:8000') as client:
            client.headers.update({'Authorization':'Bearer '+TOKEN})
            pid=client.post('/api/projects',json={'title':'Visual flow test'}).json()['id']
            graph={'title':'Visual flow test','version':1,'nodes':[
                {'id':'domain','type':'Domain','label':'example.org'},
                {'id':'company','type':'Organization','label':'Example Company'}], 'edges':[]}
            assert client.put('/api/projects/'+pid,json=graph).status_code==200
            yield client,factory,monkeypatch,pid
    finally:
        app.dependency_overrides.clear();_FAILED.clear();CALLS.clear();engine.dispose()


def base(pid):return f'/api/projects/{pid}/visual-workflows'


def design():return {'name':'Domain registry chain','seedType':'Domain','steps':[
    {'id':'registration','transformId':'rdap','source':'seed'},
    {'id':'legal','transformId':'gleif','source':'registration'},
    {'id':'other','transformId':'rdap','source':'seed'}]}


def stub(monkeypatch,transform,handler):
    adapter=transform_hub.ADAPTERS[transform]
    monkeypatch.setitem(transform_hub.ADAPTERS,transform,replace(adapter,handler=handler))


def test_save_preview_cas_and_read_only_project(context):
    client,db,monkeypatch,pid=context
    p=base(pid)
    plan=client.post(p+'/plan',json=design())
    assert plan.status_code==200,plan.text
    assert plan.json()['steps'][1]['source']=='registration'
    assert plan.json()['graphModified'] is False
    response=client.post(p,json=design())
    assert response.status_code==201,response.text
    flow=response.json();assert flow['version']==1
    assert len(client.get(p).json())==1
    stale={**design(),'name':'Updated','expectedVersion':2}
    assert client.put(p+'/'+flow['id'],json=stale).status_code==409
    updated=client.put(p+'/'+flow['id'],json={**stale,'expectedVersion':1})
    assert updated.status_code==200,updated.text
    assert updated.json()['version']==2
    assert client.delete(p+'/'+flow['id']).status_code==200
    assert client.get(p).json()==[]
    with db() as session:
        events=session.scalars(select(AuditEvent).where(AuditEvent.operation=='visual_flow_saved')).all()
        assert len(events)==1 and events[0].project_id==pid
        assert 'example.org' not in events[0].details


@pytest.mark.parametrize('mutation',[
    lambda d: {**d,'steps':d['steps']+[{'id':'fourth','source':'legal','transformId':'gleif'},
                                  {'id':'fifth','source':'fourth','transformId':'gleif'}]},
    lambda d: {**d,'steps':[{**d['steps'][0],'source':'legal'},*d['steps'][1:]]},
    lambda d: {**d,'steps':[{**d['steps'][0],'transformId':'gleif'},*d['steps'][1:]]},
    lambda d: {**d,'steps':[{**d['steps'][0],'transformId':'hunter'},*d['steps'][1:]]},
    lambda d: {**d,'steps':[{**d['steps'][0],'id':'seed'},*d['steps'][1:]]},
    lambda d: {**d,'steps':[{**d['steps'][0],'id':'second'}, {**d['steps'][1],'id':'second'},d['steps'][2]]},
    lambda d: {**d,'seedType':'Somebody'},
])
def test_invalid_plans_are_rejected(context,mutation):
    client,_,_,pid=context
    assert client.post(base(pid)+'/plan',json=mutation(design())).status_code==422


def test_chained_branches_keep_original_parent_and_do_not_write_graph(context):
    client,factory,monkeypatch,pid=context
    async def rdap(label,ctx):
        assert label=='example.org'
        return {'provider':'Mock RDAP','findings':[{'type':'Organization','label':'Registry Corp',
            'relation':'registrar candidate','sourceUrl':'https://example.org/rdap',
            'citation':'Official registry snippet','confidence':'Unverified'}]}
    async def gleif(label,ctx):
        assert label=='Registry Corp'
        return {'provider':'Mock GLEIF','findings':[{'type':'Organization','label':'Legal Corp',
            'relation':'legal name candidate','sourceUrl':'https://example.org/gleif',
            'citation':'Public LEI record','confidence':'Unverified'}]}
    stub(monkeypatch,'rdap',rdap);stub(monkeypatch,'gleif',gleif)
    p=base(pid);flow=client.post(p,json=design()).json()
    before=client.get('/api/projects/'+pid).json()
    result=client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'domain','projectVersion':2})
    assert result.status_code==200,result.text
    value=result.json();assert value['findingCount']==3 and value['providerCalls']==3
    assert value['graphModified'] is False
    stages=value['stages'];assert stages[1]['findings'][0]['parentStep']=='registration'
    assert stages[1]['findings'][0]['parentLabel']=='Registry Corp'
    assert stages[1]['findings'][0]['parentNodeId'] is None
    assert stages[0]['findings'][0]['parentNodeId']=='domain'
    assert client.get('/api/projects/'+pid).json()==before
    with factory() as session:
        row=session.scalars(select(VisualWorkflowRun)).one()
        assert row.result['stages'][1]['findings'][0]['citation']=='Public LEI record'
    assert len(client.get(f"{p}/{flow['id']}/runs").json())==1
    assert client.delete(f"{p}/{flow['id']}").status_code==409  # keep provenance


def test_disabling_adapter_blocks_execution_without_remote_requests(context):
    client,factory,monkeypatch,pid=context
    calls=[]
    async def rdap(label,ctx):calls.append(label);return {'findings':[]}
    stub(monkeypatch,'rdap',rdap)
    p=base(pid);flow=client.post(p,json=design()).json()
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','rdap')
    assert client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'domain','projectVersion':2}).status_code==409
    assert not calls
    with factory() as db:assert not db.scalars(select(VisualWorkflowRun)).all()


def test_project_revision_and_execution_timeout(context):
    client,factory,monkeypatch,pid=context
    p=base(pid);flow=client.post(p,json=design()).json()
    assert client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'domain','projectVersion':1}).status_code==409
    assert client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'company','projectVersion':2}).status_code==422


def test_revocation_inflight_discards_findings(context):
    client,factory,monkeypatch,pid=context
    async def provider(label,ctx):
        # Simulate concurrent graph revision while a provider call is outstanding.
        from app.models import Project
        with factory() as db:
            item=db.get(Project,pid);item.version+=1;db.commit()
        return {'findings':[{'type':'Organization','label':'Should not leak',
                              'relation':'result','citation':'Evidence'}]}
    stub(monkeypatch,'rdap',provider)
    p=base(pid);flow=client.post(p,json=design()).json()
    response=client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'domain','projectVersion':2})
    assert response.status_code==409,response.text
    assert 'Should not leak' not in response.text
    with factory() as db:assert not db.scalars(select(VisualWorkflowRun)).all()


def test_user_mode_viewer_can_plan_but_cannot_run(context):
    client,factory,monkeypatch,pid=context
    from app.models import AccessUser,ProjectGrant
    from app.admin_security import password_hash
    from app.access_control import make_session
    from app.mfa import is_enabled
    p=base(pid)
    flow=client.post(p,json=design()).json()
    with factory() as db:
        actor=AccessUser(id='viewer-account-uuid',username='view901',role='viewer',enabled=True,
                         password_hash=password_hash(STAFF,salt=b'v'*24))
        db.add(actor);db.add(ProjectGrant(user_id=actor.id,project_id=pid,role='viewer'))
        db.commit()
        token,csrf,_=make_session(db,actor)
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    client.headers.pop('Authorization',None)
    client.cookies.set('atlas_access_session',token, path='/api')
    headers={'X-Atlas-CSRF':csrf}
    plan=client.post(p+'/plan',json=design(),headers=headers)
    assert plan.status_code==200,plan.text
    assert client.post(p,json=design(),headers=headers).status_code==403
    assert client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'domain','projectVersion':2},headers=headers).status_code==403
    assert client.get(p).status_code==200
    assert client.get('/api/projects/no-such-project/visual-workflows').status_code==404


def test_editor_grant_revoked_during_provider_call_discards_all_results(context):
    client,factory,monkeypatch,pid=context
    from app.models import AccessUser, ProjectGrant
    from app.access_control import make_session
    with factory() as db:
        actor=AccessUser(id='editor-revoked-uuid',username='editor901',role='analyst',enabled=True,
                         password_hash=password_hash(STAFF,salt=b'e'*24))
        db.add(actor)
        db.add(ProjectGrant(user_id=actor.id,project_id=pid,role='editor'))
        db.commit()
        token,csrf,_=make_session(db,actor)
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    client.headers.pop('Authorization',None)
    client.cookies.set('atlas_access_session',token,path='/api')
    headers={'X-Atlas-CSRF':csrf}
    p=base(pid)
    flow=client.post(p,json=design(),headers=headers).json()
    async def provider(label,ctx):
        with factory() as db:
            grant=db.get(ProjectGrant,(actor.id,pid));grant.role='viewer';db.commit()
        return {'findings':[{'type':'Organization','label':'Restricted data',
                             'relation':'unverified candidate','citation':'Do not expose'}]}
    stub(monkeypatch,'rdap',provider)
    response=client.post(f"{p}/{flow['id']}/execute",
                         json={'nodeId':'domain','projectVersion':2},headers=headers)
    assert response.status_code==403,response.text
    assert 'Restricted data' not in response.text
    with factory() as db:
        assert not db.scalars(select(VisualWorkflowRun)).all()
    assert client.get(p).status_code==200
    assert client.post(p,json=design(),headers=headers).status_code==403


def test_execution_skips_empty_branches_and_obeys_provider_limit(context):
    client,_,monkeypatch,pid=context
    calls=[]
    async def rdap(label,ctx):
        calls.append(label)
        return {'findings':[]}
    stub(monkeypatch,'rdap',rdap)
    p=base(pid);flow=client.post(p,json=design()).json()
    response=client.post(f"{p}/{flow['id']}/execute",json={'nodeId':'domain','projectVersion':2})
    assert response.status_code==200,response.text
    result=response.json()
    assert result['providerCalls']==2
    assert result['stages'][1]['status']=='skipped_no_matching_inputs'
    assert result['findingCount']==0 and result['graphModified'] is False
    assert calls==['example.org','example.org']
