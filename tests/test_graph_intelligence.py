"""Atlas v0.15: structural analysis, provenance, read-only API and bounds."""
from types import SimpleNamespace as Obj

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.graph_intelligence import intelligence_overview, intelligence_path, intelligence_shared


def fake_graph():
    types = [('a','Organization'),('b','Organization'),('ip','IP Address'),
             ('domain','Domain'),('c','Organization'),('alone','Person')]
    nodes=[Obj(id=id, type=kind, label=id.upper()) for id, kind in types]
    def edge(id, a, b, conf='Documented', url='https://source.example/item', citation='Registry'):
        return Obj(id=id, source=a, target=b, label='observed via',confidence=conf,url=url,
                   citation=citation, provider='test-provider',observed_at='2026-11-04')
    edges=[edge('e1','a','ip'),edge('e2','b','ip'),edge('e3','a','domain'),
           edge('e4','b','domain',conf='Unverified',citation='',url=''),
           edge('e5','c','ip',conf='Probable',citation='',url='')]
    return Obj(id='test-project',version=7,title='Research', nodes=nodes,edges=edges)


def test_overlap_is_only_research_lead_with_original_sources():
    project=fake_graph()
    result=intelligence_overview(project)
    assert result['version']==7
    assert result['summary']['connectedComponents']==2
    assert result['summary']['isolatedEntities']==1
    pair=next(c for c in result['candidates'] if {c['left']['id'],c['right']['id']}=={'a','b'})
    assert pair['sharedCount']==2
    assert pair['fullySourcedPaths']==1
    assert pair['documentedPaths']==1
    assert pair['findingType']=='shared_neighbor_lead'
    assert pair['reviewStatus']=='research_lead_only'
    assert 'not' in pair['notice'].lower()
    assert {e['id'] for via in pair['via'] for e in via['edges']}=={'e1','e2','e3','e4'}
    assert pair['via'][0]['edges'][0]['citation']=='Registry'
    assert intelligence_overview(project)==result
    assert project.version==7 and len(project.edges)==5


def test_path_and_documented_only_evidence_filter():
    p=fake_graph()
    path=intelligence_path(p,'a','b')
    assert path['found'] and path['hops']==2
    assert [n['id'] for n in path['nodes']]==['a','ip','b']
    assert all(step['citation']=='Registry' for step in path['steps'])
    assert intelligence_path(p,'a','b',True)['found']
    assert not intelligence_path(p,'a','c',True)['found']
    assert not intelligence_path(p,'a','alone')['found']
    assert intelligence_path(p,'a','a')['hops']==0
    with pytest.raises(Exception) as err:intelligence_path(p,'missing','a')
    assert err.value.status_code==404


def test_shared_neighbors_and_no_identity_assumptions():
    p=fake_graph()
    result=intelligence_shared(p,'a')
    matches={x['entity']['id']:x for x in result['matches']}
    assert matches['b']['sharedCount']==2
    assert matches['c']['sharedCount']==1
    assert matches['b']['fullySourcedPaths']==1
    assert 'not identity matches' in result['notice'].lower()
    assert intelligence_shared(p,'a',True)['matches'][0]['entity']['id']=='b'


def test_empty_disconnected_and_dense_graph_limits():
    p=Obj(id='empty',version=1,nodes=[],edges=[],title='Empty')
    empty=intelligence_overview(p)
    assert empty['summary']['connectedComponents']==0
    assert empty['candidates']==[]
    p.nodes=[Obj(id=str(i),label=str(i),type='Domain') for i in range(201)]
    p.edges=[Obj(id='e'+str(i),source='0',target=str(i),label='resolves to',
                 confidence='Unverified',citation='',url='',provider='',observed_at='') for i in range(1,201)]
    big=intelligence_overview(p)
    assert big['truncated'] is True
    assert len(big['candidates'])==0  # avoid spurious matches via high-degree hubs
    assert big['summary']['connectedComponents']==1


def test_project_graph_intelligence_endpoints_require_auth_and_do_not_write(tmp_path,monkeypatch):
    token='graph-intelligence-test-secret-over-32-chars'
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN','1')
    monkeypatch.setenv('ATLAS_API_TOKEN',token)
    engine=create_engine('sqlite:///'+str(tmp_path/'graph.db'),connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    def override_db():
        with factory() as session:yield session
    app.dependency_overrides[get_db]=override_db
    try:
        with TestClient(app) as client:
            hdr={'Authorization':'Bearer '+token}
            pid=client.post('/api/projects',json={'title':'Graph Intelligence'},headers=hdr).json()['id']
            graph={'version':1,'title':'Graph Intelligence','nodes':[
                {'id':'a','type':'Organization','label':'Organization A'},
                {'id':'b','type':'Organization','label':'Organization B'},
                {'id':'ip','type':'IP Address','label':'192.0.2.7'}],
                'edges':[{'id':'ab','source':'a','target':'ip','label':'uses','confidence':'Documented','citation':'source A'},
                         {'id':'bb','source':'b','target':'ip','label':'uses','confidence':'Unverified','url':'https://source.example/b'}]}
            assert client.put('/api/projects/'+pid,json=graph,headers=hdr).status_code==200
            base='/api/projects/'+pid+'/graph-intelligence'
            for suffix in ['', '/shared?entity_id=a']:
                assert client.get(base+suffix).status_code==401
            assert client.post(base+'/path',json={'sourceId':'a','targetId':'b'}).status_code==401
            overview=client.get(base,headers=hdr)
            assert overview.status_code==200
            assert overview.json()['candidates'][0]['reviewStatus']=='research_lead_only'
            shared=client.get(base+'/shared?entity_id=a',headers=hdr).json()
            assert shared['matches'][0]['entity']['id']=='b'
            path=client.post(base+'/path',headers=hdr,json={'sourceId':'a','targetId':'b'})
            assert path.status_code==200 and path.json()['hops']==2
            filtered=client.post(base+'/path',headers=hdr,json={'sourceId':'a','targetId':'b','documentedOnly':True})
            assert filtered.status_code==200 and not filtered.json()['found']
            assert client.post(base+'/path',headers=hdr,json={'sourceId':'a','targetId':'b','maxHops':0}).status_code==422
            assert client.post(base+'/path',headers=hdr,json={'sourceId':'?','targetId':'b'}).status_code==404
            assert client.get('/api/projects/no-such-id/graph-intelligence',headers=hdr).status_code==404
            assert client.get('/api/projects/'+pid,headers=hdr).json()['version']==2
            audits=client.get('/api/audit',headers=hdr).json()
            assert [a['operation'] for a in audits]==['project_saved','project_created']
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_frontend_layer_is_reproducible_and_secure():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    source=(root/'make_frontend.py').read_text()
    assert source.index('frontend_phase12_social_patch.py')<source.index('frontend_phase13_graph_intelligence_patch.py')
    html=(root/'app/static/index.html').read_text()
    for token in ['Network analysis','intel candidates','Graph intelligence','/graph-intelligence',
                  'atlas-intel-backdrop','atlas-intel-evidence','v0.15']:
        assert token in html
    assert 'runpy.run_path' not in (root/'ui/graph_intelligence.js').read_text()
    assert 'exec(' not in (root/'app/graph_intelligence.py').read_text()
