"""v0.31.2 graph searches, evidence filtering, saved views and access isolation."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import security
from app.admin_security import password_hash, _FAILED
from app.database import Base, get_db
from app.main import app
from app.models import SavedGraphView, AuditEvent

TOKEN = 'atlas-graph-views-test-token-0123456789abcdef'
OWNER = 'graph-views-private-owner-password'
STAFF = 'graph-views-editor-password'
VIEWER = 'graph-views-viewer-password'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER, salt=b'v'*24))
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_AI_PROVIDER','off')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "views.sqlite3"}', connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False,autoflush=False)
    monkeypatch.setattr(security,'SessionLocal',factory)
    def override():
        with factory() as db:yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app,base_url='http://127.0.0.1:8000') as c:
            c.headers.update({'Authorization':'Bearer '+TOKEN})
            yield c, factory, monkeypatch
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def case(client,title='Search case'):
    pid=client.post('/api/projects',json={'title':title}).json()['id']
    graph={'version':1,'title':title,'nodes':[
        {'id':'domain','type':'Domain','label':'EXAMPLE.ORG','citation':'Domain report','x':-200,'y':0},
        {'id':'ip','type':'IP Address','label':'192.0.2.3','x':0,'y':30},
        {'id':'org','type':'Organization','label':'Company 100%_Test','x':200,'y':0},
        {'id':'other','type':'Domain','label':'unrelated.test','x':0,'y':200},
    ],'edges':[
        {'id':'dns','source':'domain','target':'ip','label':'DNS record','confidence':'Documented','citation':'Registry 5'},
        {'id':'owns','source':'domain','target':'org','label':'Ownership 100%_ stake','confidence':'Probable','url':'https://example.org/source'},
        {'id':'notes','source':'ip','target':'org','label':'Infrastructure mention','confidence':'Unverified','notes':'No source recorded'},
        {'id':'loose','source':'other','target':'domain','label':'Speculative link','confidence':'Documented'},
    ]}
    result=client.put(f'/api/projects/{pid}',json=graph)
    assert result.status_code==200,result.text
    return pid


def base(pid):return f'/api/projects/{pid}'


def query(client,pid,**kwargs):
    return client.post(base(pid)+'/graph-search/query',json={'projectVersion':2,**kwargs})


def definition(name='Sourced links',**filters):
    return {'name':name,'filters':{'entityText':'','relationshipText':'','entityTypes':[],
                                  'evidence':'source-backed','maxNodes':100,'maxEdges':100,**filters}}


def test_sql_bounded_entity_search_and_literal_wildcards(setup):
    c,_,_=setup;pid=case(c)
    all_rows=query(c,pid).json()
    assert all_rows['graphModified'] is False and all_rows['nodeCount']==4 and all_rows['edgeCount']==4
    assert {r['id'] for r in query(c,pid,entityText='example.org').json()['nodes']}=={'domain'}
    # SQL wildcards in analyst text are literal substring characters.
    assert [x['id'] for x in query(c,pid,entityText='100%_').json()['nodes']]==['org']
    assert query(c,pid,entityText='100%X').json()['nodeCount']==0
    assert {x['id'] for x in query(c,pid,entityTypes=['Domain']).json()['nodes']}=={'domain','other'}
    limited=query(c,pid,maxNodes=2,maxEdges=1).json()
    assert limited['truncated'] is True and limited['nodeCount']==2
    assert query(c,pid,entityTypes=['Invalid']).status_code==422
    assert query(c,pid,maxNodes=201).status_code==422
    assert query(c,pid,entityText='x'*131).status_code==422
    assert query(c,pid,projectVersion=1).status_code==409
    assert c.get(base(pid)).json()['version']==2


def test_edge_first_search_finds_rare_relationship_and_verifies_sources(setup):
    c,_,_=setup;pid=case(c)
    selected=query(c,pid,relationshipText='ownership').json()
    assert [r['id'] for r in selected['edges']]==['owns']
    assert {n['id'] for n in selected['nodes']}=={'domain','org'}
    assert [r['id'] for r in query(c,pid,relationshipText='100%_').json()['edges']]==['owns']
    assert query(c,pid,relationshipText='100%X').json()['edgeCount']==0
    assert [x['id'] for x in query(c,pid,relationshipText='DNS',evidence='documented').json()['edges']]==['dns']
    assert query(c,pid,relationshipText='Ownership',evidence='documented').json()['edgeCount']==0
    assert [x['id'] for x in query(c,pid,relationshipText='Infrastructure',evidence='source-backed').json()['edges']]==[]
    assert query(c,pid,relationshipText='Ownership',entityTypes=['Domain']).json()['edgeCount']==0
    assert query(c,pid,relationshipText='Ownership',entityText='EXAMPLE').json()['edgeCount']==1
    small=query(c,pid,relationshipText='o',maxNodes=2,maxEdges=1).json()
    assert small['nodeCount']<=2 and small['edgeCount']<=1 and small['truncated']


def test_versioned_saved_views_and_project_isolation(setup):
    c,factory,_=setup;pid=case(c);other=case(c,'Other')
    p=base(pid)+'/graph-views'
    created=c.post(p,json=definition()).json()
    assert created['version']==1 and created['name']=='Sourced links'
    assert c.get(p).json()[0]['id']==created['id']
    result=c.get(p+'/'+created['id']+'/results?projectVersion=2').json()
    assert {edge['id'] for edge in result['edges']}=={'dns','owns'}
    assert result['graphModified'] is False
    assert c.get(base(other)+'/graph-views/'+created['id']+'/results?projectVersion=2').status_code==404
    assert c.put(base(other)+'/graph-views/'+created['id'],json={**definition(), 'expectedVersion':1}).status_code==404
    assert c.delete(base(other)+'/graph-views/'+created['id']+'?expectedVersion=1').status_code==404
    assert c.get(p+'/'+created['id']+'/results?projectVersion=1').status_code==409
    assert c.put(p+'/'+created['id'],json=definition('Other name',evidence='documented')).status_code==422
    updated=c.put(p+'/'+created['id'],json={**definition('Documented only',evidence='documented'),'expectedVersion':1})
    assert updated.status_code==200,updated.text
    assert updated.json()['version']==2
    assert c.put(p+'/'+created['id'],json={**definition(),'expectedVersion':1}).status_code==409
    assert [e['id'] for e in c.get(p+'/'+created['id']+'/results?projectVersion=2').json()['edges']]==['dns']
    assert c.delete(p+'/'+created['id']+'?expectedVersion=1').status_code==409
    assert c.delete(p+'/'+created['id']+'?expectedVersion=2').status_code==200
    assert c.get(p).json()==[]
    assert c.get(p+'/'+created['id']+'/results?projectVersion=2').status_code==404
    with factory() as db:
        assert not db.scalars(select(SavedGraphView)).all()
        operations=[r.operation for r in db.scalars(select(AuditEvent).where(AuditEvent.project_id==pid)).all()]
        assert {'graph_view_saved','graph_view_updated','graph_view_deleted'}<=set(operations)
    assert c.get(base(pid)).json()['version']==2


def test_viewer_can_search_but_cannot_mutate_saved_views_and_revocation(setup):
    owner,_,monkeypatch=setup;pid=case(owner);private=case(owner,'Private')
    record=owner.post(base(pid)+'/graph-views',json=definition()).json()
    login=owner.post('/api/admin/login',json={'password':OWNER})
    assert login.status_code==200,login.text
    csrf={'X-Atlas-CSRF':login.json()['csrfToken']}
    def user(username,password,role):
        response=owner.post('/api/admin/users',json={'username':username,'password':password,'role':role},headers=csrf)
        assert response.status_code==201,response.text
        return response.json()['id']
    viewer=user('viewsearch',VIEWER,'viewer')
    editor=user('editsearch',STAFF,'analyst')
    for uid,role in [(viewer,'viewer'),(editor,'editor')]:
        assert owner.put(f'/api/admin/users/{uid}/projects/{pid}',json={'role':role},headers=csrf).status_code==200
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    with TestClient(app,base_url='http://127.0.0.1:8000') as c:
        assert c.post(base(pid)+'/graph-search/query',json={'projectVersion':2},
                      headers={'Authorization':'Bearer '+TOKEN}).status_code==401
        login=c.post('/api/access/login',json={'username':'viewsearch','password':VIEWER})
        assert login.status_code==200,login.text
        user_csrf={'X-Atlas-CSRF':login.json()['csrfToken']}
        assert c.post(base(pid)+'/graph-search/query',json={'projectVersion':2}).status_code==403
        result=c.post(base(pid)+'/graph-search/query',json={'projectVersion':2},headers=user_csrf)
        assert result.status_code==200,result.text
        assert c.get(base(pid)+'/graph-views').json()[0]['id']==record['id']
        assert c.get(base(pid)+'/graph-views/'+record['id']+'/results?projectVersion=2').status_code==200
        hubs = base(pid) + '/graph-views/' + record['id'] + '/hubs'
        assert c.get(hubs).status_code == 200
        assert c.post(hubs, json={'name':'Viewer hub','nodeIds':['domain']}, headers=user_csrf).status_code == 403
        assert c.post(base(pid)+'/graph-views',json=definition(),headers=user_csrf).status_code==403
        assert c.put(base(pid)+'/graph-views/'+record['id'],json={**definition(),'expectedVersion':1},headers=user_csrf).status_code==403
        assert c.delete(base(pid)+'/graph-views/'+record['id']+'?expectedVersion=1',headers=user_csrf).status_code==403
        assert c.get(base(private)+'/graph-views').status_code==404
        assert c.post(base(private)+'/graph-search/query',json={'projectVersion':2},headers=user_csrf).status_code==404
        assert owner.delete(f'/api/admin/users/{viewer}/projects/{pid}',headers=csrf).status_code==200
        assert c.get(base(pid)+'/graph-views').status_code==404
        assert c.post(base(pid)+'/graph-search/query',json={'projectVersion':2},headers=user_csrf).status_code==404
    with TestClient(app,base_url='http://127.0.0.1:8000') as c:
        login=c.post('/api/access/login',json={'username':'editsearch','password':STAFF})
        assert login.status_code==200,login.text
        u={'X-Atlas-CSRF':login.json()['csrfToken']}
        added=c.post(base(pid)+'/graph-views',json=definition('Editor saved'),headers=u)
        assert added.status_code==201,added.text
        assert c.put(base(pid)+'/graph-views/'+added.json()['id'],json={**definition('Edited'),'expectedVersion':1},headers=u).status_code==200


def test_saved_filters_reapply_after_graph_change_and_cleanup_with_project(setup):
    c,factory,_=setup;pid=case(c)
    root=base(pid);views=root+'/graph-views'
    row=c.post(views,json=definition('Live document')).json()
    graph=c.get(root).json()
    # A filter view is dynamic; when the investigator edits graph data, it
    # reads the newest revision rather than replaying a stale saved snapshot.
    graph['edges'][0]['citation']=''
    graph['version']=2
    saved=c.put(root,json=graph)
    assert saved.status_code==200,saved.text
    assert c.get(views+'/'+row['id']+'/results?projectVersion=2').status_code==409
    current=c.get(views+'/'+row['id']+'/results?projectVersion=3')
    assert current.status_code==200,current.text
    assert {x['id'] for x in current.json()['edges']}=={'owns'}
    assert c.get(views).json()[0]['version']==1  # view definition unaffected
    # Project deletion should cascade even on SQLite setups with FK pragma off.
    deleted=c.request('DELETE',root,json={'title':'Search case','projectVersion':3})
    assert deleted.status_code==200,deleted.text
    with factory() as db:
        assert db.get(SavedGraphView,row['id']) is None


def test_named_hub_appearance_membership_and_revision(setup):
    client, _, _ = setup
    pid, other = case(client), case(client, 'Other')
    view = client.post(base(pid) + '/graph-views', json=definition()).json()
    suffix = '/graph-views/' + view['id'] + '/hubs'
    url = base(pid) + suffix
    assert client.get(url).json() == []
    before = client.get(base(pid)).json()
    payload = {'name': 'Infrastructure', 'nodeIds': ['domain', 'ip'], 'labelSize': 22}
    assert client.post(url, json={**payload, 'nodeIds': ['foreign']}).status_code == 422
    assert client.post(url, json={**payload, 'labelSize': 80}).status_code == 422
    response = client.post(url, json=payload)
    assert response.status_code == 201, response.text
    hub = response.json()
    assert client.get(url).json() == [hub]
    assert client.get(base(other) + suffix).status_code == 404
    item = url + '/' + hub['id']
    update = {'name': 'Hosting', 'labelSize': 28, 'expectedRevision': 1}
    updated = client.put(item, json=update).json()
    assert updated['labelSize'] == 28 and updated['revision'] == 2
    assert updated['nodeIds'] == ['domain', 'ip']
    assert client.put(item, json=update).status_code == 409
    assert client.delete(item + '?expectedRevision=1').status_code == 409
    assert client.delete(item + '?expectedRevision=2').status_code == 200
    assert client.get(url).json() == []
    assert client.get(base(pid)).json() == before
