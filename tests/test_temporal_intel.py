"""v0.19: UTC dates, geographical accuracy, isolation, snapshot comparisons."""
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest
from app.main import app
from app.database import Base, get_db
from app.temporal_intel import parse_date, canonical_date


@pytest.fixture
def tc(tmp_path):
    engine=create_engine(f'sqlite:///{tmp_path / "temporal.db"}',connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    def override():
        with factory() as db:yield db
    app.dependency_overrides[get_db]=override
    with TestClient(app) as c: yield c
    app.dependency_overrides.clear()
    engine.dispose()


def project(c):
    p=c.post('/api/projects',json={'title':'Temporal test'}).json()
    pid=p['id']
    graph={'version':1,'title':'Temporal test','nodes':[
        {'id':'org','type':'Organization','label':'Company'},
        {'id':'place','type':'Place','label':'Research location'}],
        'edges':[{'id':'edge1','source':'org','target':'place','label':'observed at',
                  'observedAt':'2026-05-12','url':'https://example.org/reference'}], 'history':[]}
    assert c.put(f'/api/projects/{pid}',json=graph).status_code==200
    return pid


def observation(version=2,**kw):
    return {'title':'Public event','kind':'Event','startAt':'2026-05-12T12:00:00+03:00',
            'latitude':60.16,'longitude':24.94,'locationLabel':'Helsinki',
            'entityIds':['org'],'citation':'Published programme','sourceUrl':'https://example.org/a',
            'confidence':'Documented','projectVersion':version,**kw}


def test_dates_and_timezones():
    assert canonical_date('2026-05-12T12:00:00+03:00')=='2026-05-12T09:00:00Z'
    assert canonical_date('2026-05-12')=='2026-05-12'
    for val in ['2026-02-30', '2026-05-12T12:00:00', 'not a date']:
        with pytest.raises(ValueError):parse_date(val)


def test_observation_map_timeline_and_persistence(tc):
    pid=project(tc);url=f'/api/projects/{pid}/spacetime'
    first=tc.get(url).json()
    assert first['summary']['total']==1 and first['summary']['geolocated']==0
    res=tc.post(url+'/observations',json=observation());assert res.status_code==201,res.text
    assert res.json()['version']==3
    entries=tc.get(url).json()
    assert len(entries['observations'])==1
    assert entries['observations'][0]['startAt']=='2026-05-12T09:00:00Z'
    assert entries['summary']['geolocated']==1
    assert entries['summary']['sourceLinked']==2
    assert {x['origin'] for x in entries['items']}=={'Graph relationship','Analyst observation'}
    assert entries['observations'][0]['latitude']==60.16
    assert tc.get(f'/api/projects/{pid}').json()['version']==3
    assert tc.post(url+'/observations',json=observation()).status_code==409
    obs=entries['observations'][0]['id']
    assert tc.post(url+f'/observations/{obs}/delete',json={'projectVersion':2}).status_code==409
    assert tc.post(url+f'/observations/{obs}/delete',json={'projectVersion':3}).status_code==200
    assert tc.get(url).json()['summary']['geolocated']==0


def test_reject_bad_coordinates_and_dates_and_ids(tc):
    pid=project(tc);url=f'/api/projects/{pid}/spacetime/observations'
    cases=[{'latitude':101,'longitude':20}, {'latitude':60,'longitude':None},
           {'startAt':'2026-05-12T11:00:00'}, {'endAt':'2026-05-11'},
           {'entityIds':['unknown']}, {'sourceUrl':'javascript:alert(1)'},
           {'entityIds':['org','org']}, {'kind':'Impossible kind'},
           {'citation':'','sourceUrl':'','confidence':'Documented'}]
    for issue in cases:
        value=observation();value.update(issue)
        assert tc.post(url,json=value).status_code==422,(issue,tc.post(url,json=value).text)
    assert tc.get(f'/api/projects/{pid}/spacetime').json()['observations']==[]


def test_snapshot_comparison_and_isolation(tc):
    pid=project(tc);other=project(tc)
    snap=tc.post(f'/api/projects/{pid}/snapshots',json={'name':'Baseline','projectVersion':2}).json()['id']
    assert tc.get(f'/api/projects/{other}/spacetime/compare/{snap}').status_code==404
    graph=tc.get(f'/api/projects/{pid}').json()
    graph['nodes'].append({'id':'added','type':'Domain','label':'example.org'})
    graph['edges']=[];graph['version']=2
    assert tc.put(f'/api/projects/{pid}',json=graph).status_code==200
    comparison=tc.get(f'/api/projects/{pid}/spacetime/compare/{snap}').json()
    assert comparison['entities']['added']==['added']
    assert comparison['relationships']['removed']==['edge1']
    assert comparison['snapshotVersion']==2


def test_deleted_project_cascades_observations(tc):
    pid=project(tc);other=project(tc)
    assert tc.post(f'/api/projects/{pid}/spacetime/observations',json=observation()).status_code==201
    assert tc.request('DELETE',f'/api/projects/{pid}',json={'title':'Temporal test','projectVersion':3}).status_code==200
    assert tc.get(f'/api/projects/{pid}/spacetime').status_code==404
    assert tc.get(f'/api/projects/{other}/spacetime').status_code==200
