"""v0.26: local search, conservative resolution, evidence audit and bounded passive enrichment.
No real provider calls; safety and source isolation are part of the API contract.
"""
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app import advanced_investigation as adv
from app.version import VERSION
from make_frontend import render


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "adv.db"}', connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    def override():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


def create_case(c, title='Test'):
    return c.post('/api/projects', json={'title':title}).json()['id']


def graph(version=1):
    return {'title':'Test Corpus', 'version':version, 'nodes':[
        {'id':'d1','type':'Domain','label':'EXAMPLE.ORG.','description':'Archive from cyber report', 'citation':'Publication A'},
        {'id':'d2','type':'Domain','label':'example.org','description':'Appears in Case A'},
        {'id':'o1','type':'Organization','label':'Example Foundation','externalId':'lei:123','citation':'Registry source'},
        {'id':'o2','type':'Organization','label':'EXAMPLE Foundation','externalId':'lei:123'},
        {'id':'p1','type':'Person','label':'Alex Smith'},
        {'id':'p2','type':'Person','label':'Alex Smith'},
        {'id':'ip1','type':'IP Address','label':'8.8.8.8'},
        {'id':'u1','type':'Username','label':'example.bsky.social'},
    ],'edges':[
        {'id':'e1','source':'d1','target':'o1','label':'Documented connection','confidence':'Documented','citation':'Book 2','url':'https://example.org/evidence','provider':'Archive','observedAt':'2025-02-01'},
        {'id':'e2','source':'p1','target':'p2','label':'Alleged same operator','confidence':'Documented','citation':'','provider':'','observedAt':''},
    ],'history':[]}


def install(c, pid):
    r = c.put(f'/api/projects/{pid}',json=graph())
    assert r.status_code == 200, r.text
    return r.json()['version']


def test_search_project_scoped_and_source_register(client):
    pid=create_case(client); install(client,pid)
    other=create_case(client, 'Private other case');install(client, other)
    response=client.post(f'/api/projects/{pid}/sources', json={'title':'Breach archive','notes':'Cyber corpus 2026','url':'https://example.org/source'})
    assert response.status_code == 201, response.text
    r=client.post(f'/api/projects/{pid}/investigation/search',json={'query':'cyber'})
    assert r.status_code == 200, r.text
    assert r.json()['totals']=={'entities':1,'relationships':0,'sources':1}
    assert r.json()['entities'][0]['id']=='d1'
    assert r.json()['sources'][0]['title']=='Breach archive'
    assert client.post(f'/api/projects/{other}/investigation/search',json={'query':'Breach archive'}).json()['totals']['sources']==0
    assert client.post(f'/api/projects/{pid}/investigation/search',json={'query':'EXAMPLE','entityType':'Domain'}).json()['totals']['entities']==2
    assert client.post(f'/api/projects/{pid}/investigation/search',json={'query':'X'}).status_code==422
    assert client.post('/api/projects/missing/investigation/search',json={'query':'example'}).status_code==404


def test_resolution_cautious_no_auto_merge(client):
    pid=create_case(client);install(client,pid)
    r=client.get(f'/api/projects/{pid}/investigation/resolve')
    assert r.status_code==200
    result=r.json();groups={tuple(sorted([row['left']['id'],row['right']['id']])):row for row in result['candidates']}
    assert groups[('d1','d2')]['strength']=='exact_value'
    assert groups[('o1','o2')]['strength']=='stable_identifier'
    assert groups[('p1','p2')]['strength']=='name_only'
    assert all(c['reviewStatus']=='candidate_only' for c in result['candidates'])
    assert all('probability' not in c for c in result['candidates'])
    assert len(client.get(f'/api/projects/{pid}').json()['nodes'])==8


def test_evidence_audit_distinguishes_unsupported_documented_edge(client):
    pid=create_case(client);install(client,pid)
    audit=client.get(f'/api/projects/{pid}/investigation/evidence-audit')
    assert audit.status_code==200
    data=audit.json()
    assert data['summary']['relationships']==2
    assert data['summary']['sourceBackedRelationships']==1
    bad=next(x for x in data['flags'] if x['id']=='e2')
    assert 'documented_without_source' in bad['reasons']
    assert 'no_observation_timestamp' in bad['reasons']
    assert all(x['id']!='e1' for x in data['flags'])


@pytest.mark.parametrize('input_data', [
    [{'entityId':'p1','provider':'gleif'}],
    [{'entityId':'d1','provider':'ripestat'}],
    [{'entityId':'missing','provider':'bluesky'}],
    [{'entityId':'u1','provider':'bluesky'}]*2,
    [{'entityId':'ip1','provider':'ripestat'}]*5,
])
def test_invalid_batch_no_provider_traffic(client,monkeypatch,input_data):
    pid=create_case(client);v=install(client,pid)
    async def forbidden(*args):
        raise AssertionError('Invalid request must not contact any provider')
    monkeypatch.setattr(adv.intelligence_sources,'inspect',forbidden)
    r=client.post(f'/api/projects/{pid}/investigation/bulk-preview',json={'projectVersion':v,'requests':input_data})
    assert r.status_code in (404,422),r.text


def test_stale_project_rejected_before_calls(client,monkeypatch):
    pid=create_case(client); v=install(client,pid)
    async def forbidden(*args):
        raise AssertionError('Stale project must not contact provider')
    monkeypatch.setattr(adv.intelligence_sources,'inspect',forbidden)
    r=client.post(f'/api/projects/{pid}/investigation/bulk-preview',json={'projectVersion':v-1,'requests':[{'entityId':'ip1','provider':'ripestat'}]})
    assert r.status_code==409


@pytest.mark.asyncio
async def test_batch_preview_is_review_only_with_partial_provider_errors(client,monkeypatch):
    pid=create_case(client);v=install(client,pid)
    before=client.get(f'/api/projects/{pid}').json()
    called=[]
    async def fake(provider,value):
        called.append((provider,value))
        if provider=='bluesky':
            raise RuntimeError('upstream private details: SHOULD NOT LEAK')
        return {'status':'found','notice':'Observation only','findings':[{'type':'Dataset','label':'AS15169', 'relation':'routing origin', 'sourceUrl':'https://stat.ripe.net', 'citation':'RIPEstat'}]}
    monkeypatch.setattr(adv.intelligence_sources,'inspect',fake)
    body={'projectVersion':v,'requests':[{'entityId':'ip1','provider':'ripestat'}, {'entityId':'u1','provider':'bluesky'}]}
    r=client.post(f'/api/projects/{pid}/investigation/bulk-preview',json=body)
    assert r.status_code==200,r.text
    data=r.json()
    assert data['totalFindings']==1
    assert data['results'][0]['entityId']=='ip1'
    assert data['results'][1]['status']=='error'
    assert data['results'][1]['error']=='Public provider request failed'
    assert called==[('ripestat','8.8.8.8'),('bluesky','example.bsky.social')]
    assert client.get(f'/api/projects/{pid}').json()==before


def test_disabled_connector_rejected_before_network(client,monkeypatch):
    pid=create_case(client);v=install(client,pid)
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','ripestat')
    async def forbidden(*args):
        raise AssertionError('disabled connector must not make outbound requests')
    monkeypatch.setattr(adv.intelligence_sources,'inspect',forbidden)
    r=client.post(f'/api/projects/{pid}/investigation/bulk-preview',json={'projectVersion':v,'requests':[{'entityId':'ip1','provider':'ripestat'}]})
    assert r.status_code==403


def test_frontend_generated_source_contract():
    root=Path(__file__).resolve().parents[1]
    html=render()
    assert html==(root/'app/static/index.html').read_text()
    assert 'Advanced investigation' in html
    assert 'investigate bulk' in html
    assert 'evidence-audit' in html
    assert 'v'+VERSION in html
    source=(root/'frontend/src/advanced_investigation.js').read_text()
    assert 'showTransformRows(result.findings' in source
    assert 'projectVersion:serverVersion' in source
    assert 'innerHTML' in source  # template markup, not untrusted results
