"""Entity resolution: no automatic attribution, atomic merge, evidence-preserving inverse."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import (EntityMerge, CaseSource, CaseCollection, TemporalObservation,
                        AuditEvent, ResearchMonitor)


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_API_TOKEN', 'entity-resolution-test-token-0123456789')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    engine = create_engine('sqlite:///' + str(tmp_path/'resolve.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    def db_override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = db_override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as raw:
            raw.headers.update({'Authorization': 'Bearer entity-resolution-test-token-0123456789'})
            yield raw, factory
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def sample(client, *, source_type='Domain', target_type='Domain', source_external='', target_external=''):
    pid = client.post('/api/projects', json={'title':'Entity Resolution Case'}).json()['id']
    payload = {'title':'Entity Resolution Case', 'version':1,
        'nodes':[
            {'id':'target','type':target_type,'label':'EXAMPLE.COM','externalId':target_external},
            {'id':'source','type':source_type,'label':'example.com.','externalId':source_external,
             'citation':'Original entity claim', 'url':'https://example.org/original'},
            {'id':'other','type':'Organization','label':'Archive Corp'},
        ],
        'edges':[
            {'id':'loop','source':'source','target':'target','label':'duplicate candidate','confidence':'Unverified'},
            {'id':'observed','source':'other','target':'source','label':'recorded ownership','confidence':'Documented',
             'citation':'Registry ID 42','url':'https://example.org/registry'},
            {'id':'stable','source':'other','target':'target','label':'contrasting record','confidence':'Probable'}],
        'history':[]}
    assert client.put(f'/api/projects/{pid}', json=payload).status_code == 200
    return pid


def ep(pid, tail):
    return f'/api/projects/{pid}/entity-resolution/{tail}'


def pair(version=2):
    return {'sourceId':'source', 'targetId':'target', 'projectVersion':version}


def approved(client, pid, version=2):
    token = client.post(ep(pid,'preview'), json=pair(version)).json()['previewToken']
    return {**pair(version), 'previewToken':token, 'reason':'Analyst reviewed matching DNS records', 'confirmed':True}


def test_suggestions_are_bounded_and_never_auto_merge(ctx):
    c, factory = ctx
    pid=sample(c)
    result=c.get(ep(pid,'suggestions')).json()
    assert result['total']==1 and result['suggestions'][0]['matchKind']=='normalized-domain'
    assert result['suggestions'][0]['reviewRequired'] is True
    assert c.get(ep(pid,'suggestions')+'?limit=101').status_code==422
    assert c.get(f'/api/projects/{pid}').json()['version']==2
    assert len(c.get(f'/api/projects/{pid}').json()['nodes'])==3
    assert c.post(ep(pid,'merge'),json=approved(c,pid)).status_code==200
    assert len(c.get(f'/api/projects/{pid}').json()['nodes'])==2


def test_merge_preview_preserves_sources_and_undo_restores_every_reference(ctx):
    c, factory=ctx; pid=sample(c)
    assert c.post(f'/api/projects/{pid}/collections',json={
        'name':'Focus','entityIds':['source','target','other'],'projectVersion':2}).status_code==201
    assert c.post(f'/api/projects/{pid}/sources',json={
        'title':'Original source','entityIds':['source','other']}).status_code==201
    with factory() as db:
        db.add(TemporalObservation(id='date-1',project_id=pid,title='DNS event',kind='Observation',
          start_at='2026-10-01',end_at='',location_label='',latitude=None,longitude=None,
          entity_ids=['source','target'],confidence='Unverified',citation='',source_url='',notes=''))
        db.commit()
    preview=c.post(ep(pid,'preview'),json=pair())
    assert preview.status_code==200, preview.text
    assert preview.json()['redirectedRelationships']==1
    assert preview.json()['collapsedSelfRelationships']==1
    assert preview.json()['linkedCollections']==1
    assert preview.json()['linkedSources']==1
    assert preview.json()['linkedObservations']==1
    assert c.post(ep(pid,'merge'),json={**approved(c,pid),'confirmed':False}).status_code==422
    assert c.post(ep(pid,'merge'),json={**approved(c,pid),'projectVersion':1}).status_code==409
    merged=c.post(ep(pid,'merge'),json=approved(c,pid))
    assert merged.status_code==200,merged.text
    body=merged.json()
    assert body['version']==3 and body['snapshotId']
    journal=c.get(ep(pid,'merges/'+body['mergeId']))
    assert journal.status_code==200
    assert journal.json()['originalEntity']['citation']=='Original entity claim'
    assert journal.json()['originalRelationships'][0]['id']=='loop'
    graph=c.get(f'/api/projects/{pid}').json()
    assert {n['id'] for n in graph['nodes']}=={'target','other'}
    assert {e['id'] for e in graph['edges']}=={'observed','stable'}
    observed=next(e for e in graph['edges'] if e['id']=='observed')
    assert observed['target']=='target' and observed['citation']=='Registry ID 42'
    assert c.get(f'/api/projects/{pid}/collections').json()[0]['entityIds']==['target','other']
    assert c.get(f'/api/projects/{pid}/sources').json()[0]['entityIds']==['target','other']
    with factory() as db:
        assert db.get(TemporalObservation,'date-1').entity_ids==['target']
        record=db.get(EntityMerge,body['mergeId'])
        assert record.before['sourceNode']['citation']=='Original entity claim'
        assert len(record.before['originalEdges'])==2
    undone=c.post(ep(pid,'merges/'+body['mergeId']+'/undo'),json={'projectVersion':3,'confirmed':True})
    assert undone.status_code==200,undone.text
    assert undone.json()['version']==4
    restored=c.get(f'/api/projects/{pid}').json()
    assert {n['id'] for n in restored['nodes']}=={'target','source','other'}
    assert {e['id'] for e in restored['edges']}=={'loop','observed','stable'}
    assert next(e for e in restored['edges'] if e['id']=='observed')['target']=='source'
    assert c.get(f'/api/projects/{pid}/collections').json()[0]['entityIds']==['source','target','other']
    assert c.get(f'/api/projects/{pid}/sources').json()[0]['entityIds']==['source','other']
    with factory() as db:
        assert db.get(TemporalObservation,'date-1').entity_ids==['source','target']
        assert db.get(EntityMerge,body['mergeId']).undone_at is not None
        assert len(db.scalars(select(AuditEvent).where(AuditEvent.project_id==pid,
                    AuditEvent.operation.in_(['entity_merged','entity_merge_reversed']))).all())==2
    assert c.post(ep(pid,'merges/'+body['mergeId']+'/undo'),json={'projectVersion':4,'confirmed':True}).status_code==409


def test_merge_blocked_on_identifier_conflict_type_or_active_monitor(ctx):
    c,factory=ctx
    pid=sample(c,source_external='COMPANY-B',target_external='COMPANY-A')
    assert c.post(ep(pid,'preview'),json=pair()).status_code==422
    pid2=sample(c,source_type='Person')
    assert c.post(ep(pid2,'preview'),json=pair()).status_code==422
    pid3=sample(c)
    with factory() as db:
        db.add(ResearchMonitor(id='monitor',project_id=pid3,entity_id='source',subject_label='example.com.',
            kind='domain',interval_minutes=60,status='idle',enabled=False))
        db.commit()
    assert c.post(ep(pid3,'merge'),json={**pair(), 'previewToken':'0'*64, 'reason':'Analyst reviewed both records', 'confirmed':True}).status_code==409
    assert len(c.get(f'/api/projects/{pid3}').json()['nodes'])==3


def test_undo_refuses_newer_revision_and_link_changes(ctx):
    c,factory=ctx; pid=sample(c)
    merge=c.post(ep(pid,'merge'),json=approved(c,pid)).json()
    assert c.post(ep(pid,'merges/'+merge['mergeId']+'/undo'),json={'projectVersion':2,'confirmed':True}).status_code==409
    current=c.get(f'/api/projects/{pid}').json()
    assert c.put(f'/api/projects/{pid}',json={**current,'version':3}).status_code==200
    assert c.post(ep(pid,'merges/'+merge['mergeId']+'/undo'),json={'projectVersion':4,'confirmed':True}).status_code==409
    pid2=sample(c)
    assert c.post(f'/api/projects/{pid2}/sources',json={
        'title':'Citation', 'entityIds':['source']}).status_code==201
    merge2=c.post(ep(pid2,'merge'),json=approved(c,pid2)).json()
    with factory() as db:
        source=db.scalars(select(CaseSource).where(CaseSource.project_id==pid2)).one()
        source.entity_ids=['other'];db.commit()
    assert c.post(ep(pid2,'merges/'+merge2['mergeId']+'/undo'),json={
        'projectVersion':3,'confirmed':True}).status_code==409
    assert len(c.get(f'/api/projects/{pid2}').json()['nodes'])==2


def test_cross_investigation_history_is_scoped(ctx):
    c,_=ctx;a=sample(c);b=sample(c)
    merge=c.post(ep(a,'merge'),json=approved(c,a)).json()
    assert c.get(ep(b,'history')).json()==[]
    assert c.get(ep(b,'merges/'+merge['mergeId'])).status_code==404
    assert c.post(ep(b,'merges/'+merge['mergeId']+'/undo'),json={'projectVersion':2,'confirmed':True}).status_code==404
    assert c.get(ep(a,'history')).json()[0]['id']==merge['mergeId']


def test_preview_token_rejects_changed_evidence_without_graph_version(ctx):
    c,factory=ctx; pid=sample(c)
    source=c.post(f'/api/projects/{pid}/sources',json={
        'title':'Reference','entityIds':['source']})
    assert source.status_code==201
    approval=approved(c,pid)
    with factory() as db:
        row=db.scalars(select(CaseSource).where(CaseSource.project_id==pid)).one()
        row.entity_ids=['other','source']
        db.commit()
    stale=c.post(ep(pid,'merge'),json=approval)
    assert stale.status_code==409, stale.text
    assert len(c.get(f'/api/projects/{pid}').json()['nodes'])==3
