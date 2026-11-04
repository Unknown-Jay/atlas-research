"""v0.17 Case Management: destructive safety, recovery and provenance reports."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.database import Base, get_db
from app.models import AuditEvent, WorkflowRun, CaseSnapshot, CaseCollection, CaseSource


@pytest.fixture
def dbclient(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "case.db"}', connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine, expire_on_commit=False)
    def override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db]=override
    with TestClient(app) as client:
        yield client, factory
    app.dependency_overrides.clear()
    engine.dispose()


def create(client,title='Evidence Case'):
    pid=client.post('/api/projects',json={'title':title}).json()['id']
    graph={'title':title,'version':1,'isDemo':False,
           'nodes':[{'id':'n1','label':'Example A','type':'Organization','x':20,'y':5},
                    {'id':'n2','label':'Example B','type':'Domain','x':120,'y':5},
                    {'id':'n3','label':'Example C','type':'Person','x':220,'y':5}],
           'edges':[{'id':'e1','source':'n1','target':'n2','label':'resolves to','confidence':'Documented','citation':'Observed 2026-01-01','url':'https://example.org/record'},
                    {'id':'e2','source':'n2','target':'n3','label':'related to','confidence':'Unverified','notes':'hypothesis'}],
           'history':[]}
    assert client.put(f'/api/projects/{pid}',json=graph).status_code==200
    return pid


def post(client,pid,where,payload):
    return client.post(f'/api/projects/{pid}/{where}',json=payload)


def test_bulk_delete_is_atomic_and_recoverable(dbclient):
    c,_=dbclient;pid=create(c)
    invalid=post(c,pid,'nodes/bulk-delete',{'ids':['n2','missing'],'projectVersion':2})
    assert invalid.status_code==422
    assert len(c.get(f'/api/projects/{pid}').json()['nodes'])==3
    stale=post(c,pid,'nodes/bulk-delete',{'ids':['n2'],'projectVersion':1})
    assert stale.status_code==409
    duplicate=post(c,pid,'nodes/bulk-delete',{'ids':['n2','n2'],'projectVersion':2})
    assert duplicate.status_code==422
    deleted=post(c,pid,'nodes/bulk-delete',{'ids':['n2','n3'],'projectVersion':2})
    assert deleted.status_code==200,deleted.text
    assert deleted.json()=={'deletedNodes':2,'deletedRelationships':2,'version':3,'recoverySnapshotCreated':True}
    graph=c.get(f'/api/projects/{pid}').json()
    assert [n['id'] for n in graph['nodes']]==['n1']
    assert graph['edges']==[]
    recovery=c.get(f'/api/projects/{pid}/snapshots').json()
    assert len(recovery)==1 and recovery[0]['entities']==3
    restored=post(c,pid,'snapshots/'+recovery[0]['id']+'/restore',{'projectVersion':3})
    assert restored.status_code==200,restored.text
    graph=c.get(f'/api/projects/{pid}').json()
    assert len(graph['nodes'])==3 and len(graph['edges'])==2
    assert graph['version']==4
    assert len(c.get(f'/api/projects/{pid}/snapshots').json())==2


def test_project_delete_confirms_exact_title_and_preserves_other_projects(dbclient):
    c,factory=dbclient;a=create(c,'Case A');b=create(c,'Case B')
    post(c,a,'snapshots',{'name':'Initial','projectVersion':2})
    post(c,a,'collections',{'name':'People','entityIds':['n3'],'projectVersion':2})
    post(c,a,'sources',{'title':'Reference','url':'https://example.org/source','entityIds':['n1']})
    path=f'/api/projects/{a}'
    assert c.request('DELETE',path,json={'title':'Case A','projectVersion':1}).status_code==409
    assert c.request('DELETE',path,json={'title':'Incorrect','projectVersion':2}).status_code==422
    with factory() as db:
        db.add(WorkflowRun(id='00000000-0000-0000-0000-000000000001',project_id=a,template='domain-footprint',status='running',inputs=[],steps=[],findings=[],errors=[],max_retries=1,cancel_requested=False,approved_count=0))
        db.commit()
    assert c.request('DELETE',path,json={'title':'Case A','projectVersion':2}).status_code==409
    with factory() as db:
        run=db.get(WorkflowRun,'00000000-0000-0000-0000-000000000001');run.status='cancelled';db.commit()
    assert c.request('DELETE',path,json={'title':'Case A','projectVersion':2}).status_code==200
    assert c.get(path).status_code==404
    assert c.get(f'/api/projects/{b}').status_code==200
    with factory() as db:
        for model in (WorkflowRun,CaseSnapshot,CaseCollection,CaseSource):
            assert not db.scalars(select(model).where(model.project_id==a)).all()
        assert db.scalars(select(AuditEvent).where(AuditEvent.project_id==a,AuditEvent.operation=='project_deleted')).first()


def test_case_sources_collections_and_safe_reports(dbclient):
    c,_=dbclient;pid=create(c)
    col=post(c,pid,'collections',{'name':'Cluster 1','entityIds':['n1','n2'],'projectVersion':2})
    assert col.status_code==201
    assert post(c,pid,'collections',{'name':'Bad','entityIds':['not-here'],'projectVersion':2}).status_code==422
    src=post(c,pid,'sources',{'title':'<script>bad</script>','url':'https://example.org/?q="test"',
                              'citation':'Trusted source','notes':'<img src=x onerror=alert(1)>','entityIds':['n2']})
    assert src.status_code==201
    assert post(c,pid,'sources',{'title':'Javascript','url':'javascript:alert(1)'}).status_code==422
    assert len(c.get(f'/api/projects/{pid}/sources').json())==1
    report=c.get(f'/api/projects/{pid}/report')
    assert report.status_code==200
    data=report.json()
    assert data['summary']['sourceCoveragePercent']==50
    assert data['summary']['registeredSources']==1
    assert '&lt;script&gt;bad&lt;/script&gt;' in data['html']
    assert '<script>bad</script>' not in data['html']
    assert '<img src=x onerror=alert(1)>' not in data['html']
    assert 'Trusted source' in data['html']
    assert 'Observed 2026-01-01' in data['html']
    assert post(c,pid,'nodes/bulk-delete',{'ids':['n2'],'projectVersion':2}).status_code==200
    assert c.get(f'/api/projects/{pid}/collections').json()[0]['entityIds']==['n1']
    assert c.get(f'/api/projects/{pid}/sources').json()[0]['entityIds']==[]
    assert c.delete(f'/api/projects/{pid}/collections/{col.json()["id"]}').status_code==200
    assert c.get(f'/api/projects/{pid}/collections').json()==[]


def test_snapshot_conflict_and_cross_project_isolation(dbclient):
    c,_=dbclient;a=create(c,'A');b=create(c,'B')
    snapshot=post(c,a,'snapshots',{'name':'Original','projectVersion':2})
    assert snapshot.status_code==201
    sid=snapshot.json()['id']
    assert post(c,b,'snapshots/'+sid+'/restore',{'projectVersion':2}).status_code==404
    assert post(c,a,'snapshots/'+sid+'/restore',{'projectVersion':1}).status_code==409
    report=c.get(f'/api/projects/{a}/report').json()
    assert report['projectId']==a
    assert 'Case Management' in c.get('/').text
    assert 'v0.17' in c.get('/').text
