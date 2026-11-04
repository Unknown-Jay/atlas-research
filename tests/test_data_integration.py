"""v0.18 — bounded, review-first dataset import contracts."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.database import Base,get_db
from app.main import app
from app.models import AuditEvent

@pytest.fixture
def client(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "import.db"}',connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    def override():
        with factory() as db:yield db
    app.dependency_overrides[get_db]=override
    with TestClient(app) as c: yield c,factory
    app.dependency_overrides.clear();engine.dispose()

def create(c):return c.post('/api/projects',json={'title':'Integration Test'}).json()['id']

DATA={'format':'csv','nodesCsv':'id,type,label,citation,url\na1,Organization,Atlas Research,,https://example.org\nb1,Domain,example.org,Reference,https://example.org\n',
      'edgesCsv':'id,source,target,label,confidence,citation,url\ne1,a1,b1,operates,Documented,Test record,https://example.org/record\n'}

def preview(c,pid,data=DATA):return c.post(f'/api/projects/{pid}/imports/preview',json=data)

def commit(c,pid,data,prev,nodes=None,edges=None,version=None,**extra):
    return c.post(f'/api/projects/{pid}/imports/commit',json={**data,'projectVersion':version or prev['projectVersion'],
        'fingerprint':prev['fingerprint'],'nodeKeys':nodes if nodes is not None else [n['sourceKey'] for n in prev['nodes']],
        'edgeKeys':edges if edges is not None else [e['sourceKey'] for e in prev['edges']],**extra})

def test_csv_review_import_and_idempotency(client):
    c,factory=client;pid=create(c)
    r=preview(c,pid);assert r.status_code==200,r.text
    p=r.json();assert p['summary']['newNodes']==2 and p['summary']['newEdges']==1
    assert c.get(f'/api/projects/{pid}').json()['nodes']==[]
    save=commit(c,pid,DATA,p);assert save.status_code==200,save.text
    assert save.json()['addedNodes']==2 and save.json()['addedEdges']==1
    graph=c.get(f'/api/projects/{pid}').json();assert graph['version']==2
    assert len(graph['nodes'])==2 and len(graph['edges'])==1
    assert graph['edges'][0]['citation']=='Test record'
    again=preview(c,pid).json();assert again['summary']['newNodes']==0 and again['summary']['newEdges']==0
    assert commit(c,pid,DATA,again).json()['addedNodes']==0
    with factory() as db:
        assert db.scalars(select(AuditEvent).where(AuditEvent.operation=='bulk_data_import')).first()

def test_selective_review_and_edge_endpoint_integrity(client):
    c,_=client;pid=create(c);p=preview(c,pid).json()
    fail=commit(c,pid,DATA,p,nodes=['a1'],edges=['e1']);assert fail.status_code==422
    assert c.get(f'/api/projects/{pid}').json()['nodes']==[]
    good=commit(c,pid,DATA,p,nodes=['a1'],edges=[])
    assert good.status_code==200;assert good.json()['addedNodes']==1
    assert len(c.get(f'/api/projects/{pid}').json()['nodes'])==1

def test_stale_revision_and_changed_data(client):
    c,_=client;pid=create(c);p=preview(c,pid).json()
    alter=dict(DATA, nodesCsv=DATA['nodesCsv']+'c1,Person,Other,,\n')
    assert commit(c,pid,alter,p).status_code==409
    c.post(f'/api/projects/{pid}/snapshots',json={'name':'Snapshot','projectVersion':1})
    graph=c.get(f'/api/projects/{pid}').json();graph['title']='Changed'
    assert c.put(f'/api/projects/{pid}',json=graph).status_code==200
    assert commit(c,pid,DATA,p).status_code==409

def test_import_with_mapping(client):
    c,_=client;pid=create(c)
    data={'format':'csv','nodesCsv':'key,kind,name\n1,company,Meridian\n2,domain,example.net\n',
          'edgesCsv':'source,target,label\n1,2,owns\n','mapping':{'id':'key','type':'kind','label':'name'}}
    p=preview(c,pid,data).json();assert len(p['nodes'])==2 and p['nodes'][0]['type']=='Organization'
    assert commit(c,pid,data,p).status_code==200
    assert c.get(f'/api/projects/{pid}').json()['edges'][0]['label']=='owns'

def test_graphml_with_key_attributes(client):
    c,_=client;pid=create(c)
    data={'format':'graphml','graphml':'''<?xml version="1.0"?>
    <graphml xmlns="http://graphml.graphdrawing.org/xmlns">
    <key id="d0" for="node" attr.name="label" attr.type="string"/>
    <key id="d1" for="node" attr.name="type" attr.type="string"/>
    <key id="d2" for="edge" attr.name="citation" attr.type="string"/>
    <graph edgedefault="undirected"><node id="x"><data key="d0">Acme</data><data key="d1">Organization</data></node>
    <node id="y"><data key="d0">hello.test</data><data key="d1">Domain</data></node>
    <edge id="z" source="x" target="y"><data key="d2">Public registry</data></edge></graph></graphml>'''}
    r=preview(c,pid,data);assert r.status_code==200,r.text;p=r.json()
    assert len(p['nodes'])==2 and len(p['edges'])==1
    assert commit(c,pid,data,p).status_code==200
    assert c.get(f'/api/projects/{pid}').json()['edges'][0]['citation']=='Public registry'

def test_reject_entities_and_oversize(client):
    c,_=client;pid=create(c)
    for text in ['<!DOCTYPE foo><graphml><graph/></graphml>','<!ENTITY x "hi"><graphml><graph/></graphml>']:
        assert preview(c,pid,{'format':'graphml','graphml':text}).status_code==422
    assert preview(c,pid,{'format':'csv','nodesCsv':'id,type,label\n1,Secret,Unrecognized\n'}).json()['issues']
    assert preview(c,pid,{'format':'csv','nodesCsv':'id,label\n1,A\n1,B\n'}).json()['issues']
    assert preview(c,pid,{'format':'csv','nodesCsv':'id,label\n1,A\n','edgesCsv':'source,target\n1,missing\n'}).json()['issues']
    huge='id,label\n'+'1,A\n'*1600
    assert preview(c,pid,{'format':'csv','nodesCsv':huge}).status_code==422


def test_no_unsourced_documented_claim(client):
    c,_=client;pid=create(c)
    data={**DATA,'edgesCsv':'id,source,target,label,confidence\ne1,a1,b1,owns,Documented\n'}
    p=preview(c,pid,data).json();assert p['edges'][0]['data']['confidence']=='Unverified'
    assert any('downgraded' in x for x in p['issues'])


def test_registry_does_not_publish_secrets(client):
    c,_=client;r=c.get('/api/connectors');assert r.status_code==200
    assert {'csv','graphml','github','gitlab'}.issubset({x['id'] for x in r.json()['connectors']})
    assert 'API_KEY' not in r.text
