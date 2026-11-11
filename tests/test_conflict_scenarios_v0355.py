"""v0.35.5 regression: evidence-bound scenarios, no forecasts or graph writes."""
from __future__ import annotations

from types import SimpleNamespace
import copy

import pytest
from fastapi import HTTPException, FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import conflict_scenarios as s
from app.database import Base, get_db
from app.models import Edge, Node, Project


def proposal(**overrides):
    value = {
        'title':'Regional security outlook', 'scope':'Selected regional actors and economic context',
        'horizon':'Next quarter', 'expectedProjectVersion':5,
        'drivers':[{'id':'security','title':'Security environment',
                    'mechanism':'Public security conditions could affect the possible trajectories.',
                    'evidenceEdgeIds':['e1'],'direction':'uncertain'}],
        'causalLinks':[],
        'alternatives':[
            {'id':'baseline','title':'Status quo persists',
             'mechanism':'A continuation scenario assuming no major change in conflict drivers.',
             'supportingEdgeIds':['e1'],'challengingEdgeIds':['e2'],
             'indicators':[{'title':'Changes in reporting','observableSignal':'Watch for documented changes in official statements.','evidenceEdgeIds':['e2']}]},
            {'id':'change','title':'Rapid change follows',
             'mechanism':'A distinct alternative scenario conditional on different drivers.',
             'supportingEdgeIds':['e2'],'challengingEdgeIds':['e1'],
             'indicators':[{'title':'Changing assistance','observableSignal':'Watch for changes in the published assistance figures.','evidenceEdgeIds':[]}]}
        ]
    }
    value.update(overrides)
    return s.PreviewRequest(**value)


def edge(id, *, source='n1', target='n2', citation='Primary record', url='https://example.org/source', confidence='Unverified'):
    return SimpleNamespace(id=id, source=source, target=target, label='associated with', provider='UCDP',
                           citation=citation, url=url, observed_at='2025-12-01', confidence=confidence)


def nodes():
    return {'n1':SimpleNamespace(id='n1',label='Actor one'), 'n2':SimpleNamespace(id='n2',label='Actor two')}


def test_preview_is_deterministic_and_never_claims_probability():
    plan=proposal()
    first=s.evaluate('p1',5,plan,{'e1':edge('e1'),'e2':edge('e2')},nodes())
    second=s.evaluate('p1',5,plan,{'e2':edge('e2'),'e1':edge('e1')},nodes())
    assert first == second
    assert len(first['previewSha256']) == 64
    assert first['summary']['alternativeCount'] == 2
    assert first['summary']['indicatorCount'] == 2
    assert first['summary']['distinctSavedAssertions'] == 2
    assert first['alternatives'][0]['assessment'] == 'analyst_review_required'
    assert first['alternatives'][0]['indicators'][0]['status'] == 'not_evaluated'
    assert 'probabilities' not in first
    assert 'No predictions' in first['methodology']


def test_preview_rejects_stale_project_revision():
    with pytest.raises(HTTPException) as exc:
        s.evaluate('p1',6,proposal(),{'e1':edge('e1'),'e2':edge('e2')},nodes())
    assert exc.value.status_code == 409


def test_preview_rejects_unknown_or_foreign_project_evidence():
    with pytest.raises(HTTPException) as exc:
        s.evaluate('p1',5,proposal(),{'e1':edge('e1')},nodes())
    assert exc.value.status_code == 422
    assert 'e2' not in str(exc.value.detail)


def test_support_and_challenge_same_alternative_refused():
    data=proposal().model_dump()
    data['alternatives'][0]['challengingEdgeIds']=['e1']
    with pytest.raises(ValidationError):s.PreviewRequest(**data)


def test_duplicate_ids_and_invalid_links_refused():
    data=proposal().model_dump();data['alternatives'][1]['id']='baseline'
    with pytest.raises(ValidationError):s.PreviewRequest(**data)
    data=proposal().model_dump();data['drivers'][0]['id']='bad/driver'
    with pytest.raises(ValidationError):s.PreviewRequest(**data)
    data=proposal().model_dump();data['causalLinks']=[{
        'fromDriverId':'security','toDriverId':'nonexistent','rationale':'The relationship must refer to two named drivers.'}]
    with pytest.raises(ValidationError):s.PreviewRequest(**data)


def test_hypothesis_with_no_evidence_is_flagged_not_silently_supported():
    plan=proposal(drivers=[{'id':'security','title':'Security environment','mechanism':'An uncertain driver with no evidence.'}],
                  alternatives=[dict(a, supportingEdgeIds=[],challengingEdgeIds=[], indicators=[dict(i, evidenceEdgeIds=[]) for i in a['indicators']]) for a in proposal().model_dump()['alternatives']])
    output=s.evaluate('p1',5,plan,{},nodes())
    assert output['summary']['distinctSavedAssertions']==0
    assert any('unsupported analyst hypotheses' in n for n in output['notices'])
    assert all(a['coverage']['supporting']==0 for a in output['alternatives'])


def test_missing_citations_and_unverified_status_reported():
    result=s.evaluate('p1',5,proposal(),{'e1':edge('e1',citation='',url=''), 'e2':edge('e2')},nodes())
    assert result['summary']['missingSources']==1
    assert result['summary']['unverifiedAssertions']==2
    assert any('lack a usable source' in n for n in result['notices'])


@pytest.mark.parametrize('url', ['file:///etc/passwd','javascript:alert(1)','http://localhost:4000','https://x.invalid/a\nHeader:evil','https://user:pass@example.com', 'https://localhost.local', 'https://127.0.0.1', 'https://10.0.0.1'])
def test_unsafe_links_are_not_displayed(url):
    assert s.safe_source_url(url)==''


def test_preview_data_is_not_an_immutability_seal():
    result=s.evaluate('p1',5,proposal(),{'e1':edge('e1'),'e2':edge('e2')},nodes())
    assert 'not approval or authenticity' in result['methodology']
    assert 'verified' not in result['alternatives'][0]['assessment']


def test_inputs_are_bounded():
    data=proposal().model_dump();data['title']='A'*141
    with pytest.raises(ValidationError):s.PreviewRequest(**data)
    data=proposal().model_dump();data['drivers']=[data['drivers'][0]]*9
    with pytest.raises(ValidationError):s.PreviewRequest(**data)
    data=proposal().model_dump();data['alternatives']=data['alternatives'][:1]
    with pytest.raises(ValidationError):s.PreviewRequest(**data)
    data=proposal().model_dump();data['unexpected']='ignore me'
    with pytest.raises(ValidationError):s.PreviewRequest(**data)


def test_edge_data_not_modified_by_preview():
    edges={'e1':edge('e1'), 'e2':edge('e2')}
    before=copy.deepcopy(edges)
    s.evaluate('p1',5,proposal(),edges,nodes())
    assert vars(edges['e1'])==vars(before['e1'])


@pytest.fixture
def db():
    engine=create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([Project(id='p1',title='Case One',version=5), Project(id='p2',title='Case Two',version=2)])
        session.add_all([Node(project_id='p1',id='n1',ordinal=1,type='Organization',label='Actor one'),
                         Node(project_id='p1',id='n2',ordinal=2,type='Place',label='Actor two'),
                         Node(project_id='p2',id='n1',ordinal=1,type='Organization',label='Other actor')])
        session.add_all([Edge(project_id='p1',id='e1',ordinal=1,source='n1',target='n2',label='linked to',
                              confidence='Unverified',citation='Public source',url='https://example.org/p1',provider='UCDP'),
                         Edge(project_id='p1',id='e2',ordinal=2,source='n1',target='n2',label='not linked to',
                              confidence='Unverified',citation='Another source',url='https://example.org/p2',provider='ACLED'),
                         Edge(project_id='p2',id='secret',ordinal=1,source='n1',target='n1',label='hidden')])
        session.commit()
        yield session
    engine.dispose()


def test_evidence_endpoint_is_scoped_and_readonly(db):
    result=s.scenario_evidence('p1',db)
    assert [r['edgeId'] for r in result['edges']] == ['e1','e2']
    assert result['projectVersion']==5
    assert all(row['sourceNode']['label']=='Actor one' for row in result['edges'])
    with pytest.raises(HTTPException) as exc:s.scenario_evidence('missing',db)
    assert exc.value.status_code==404


def test_api_preview_foreign_edge_id_rejected_and_no_write(db):
    data=proposal().model_dump()
    data['drivers'][0]['evidenceEdgeIds']=['secret']
    plan=s.PreviewRequest(**data)
    before=db.get(Project,'p1').version
    with pytest.raises(HTTPException) as exc:s.scenario_preview('p1',plan,db)
    assert exc.value.status_code==422
    assert db.get(Project,'p1').version==before
    assert not db.dirty


def test_api_preview_fetches_only_current_project_evidence(db):
    result=s.scenario_preview('p1',proposal(),db)
    assert list(result['evidence'])==['e1','e2']
    assert result['projectVersion']==5
    assert not db.dirty


def test_api_preview_stale_project_rejected_before_evidence_read(db):
    data=proposal().model_dump();data['expectedProjectVersion']=2
    with pytest.raises(HTTPException) as exc:s.scenario_preview('p1',s.PreviewRequest(**data),db)
    assert exc.value.status_code==409


def test_router_is_available_with_proper_route_methods():
    routes={(r.path,tuple(sorted(r.methods))) for r in s.router.routes}
    assert ('/api/projects/{project_id}/scenarios/evidence',('GET',)) in routes
    assert ('/api/projects/{project_id}/scenarios/preview',('POST',)) in routes


def test_fastapi_endpoint_validation_and_json_output(db):
    web=FastAPI();web.include_router(s.router)
    def override():yield db
    web.dependency_overrides[get_db]=override
    with TestClient(web) as client:
        r=client.get('/api/projects/p1/scenarios/evidence')
        assert r.status_code==200
        ok=client.post('/api/projects/p1/scenarios/preview',json=proposal().model_dump())
        assert ok.status_code==200
        assert ok.json()['summary']['alternativeCount']==2
        invalid=client.post('/api/projects/p1/scenarios/preview',json={'bad':'data'})
        assert invalid.status_code==422
        invalid_case=client.post('/api/projects/p2/scenarios/preview',json=proposal().model_dump())
        assert invalid_case.status_code==409


def test_source_label_and_direction_do_not_become_certainty():
    result=s.evaluate('p1',5,proposal(),{'e1':edge('e1'),'e2':edge('e2')},nodes())
    assert result['drivers'][0]['direction']=='uncertain'
    assert result['alternatives'][0]['indicators'][0]['expectedDirection']=='unknown'
    assert 'mechanism' in result['alternatives'][0]


def fusion_plan():
    return proposal(
        evidenceDomains=[
            {'edgeId': 'e1', 'domain': 'corporate', 'rationale': 'Filing describes the reported corporate structure.',
             'effectiveFrom': '2025-01-01'},
            {'edgeId': 'e2', 'domain': 'humanitarian', 'rationale': 'Report describes the humanitarian operating context.'},
        ],
        evidenceLinks=[{'alternativeId': 'baseline', 'fromEdgeId': 'e1', 'toEdgeId': 'e2',
                        'relationship': 'possible_influence',
                        'rationale': 'Corporate restructuring could affect assistance delivery; this needs independent corroboration.'}],
    )


def test_cross_domain_hypothesis_preserves_sources_dates_and_export_without_changing_graph():
    plan = fusion_plan()
    edges = {'e1': edge('e1'), 'e2': edge('e2', confidence='Documented')}
    before = copy.deepcopy(edges)
    result = s.evaluate('p1', 5, plan, edges, nodes())
    link, = result['crossDomainLinks']
    assert link['assessment'] == 'analyst_hypothesis'
    assert link['fromEvidence']['citation'] == edges['e1'].citation
    assert link['fromEvidence']['observedAt'] == '2025-12-01'
    assert link['fromEvidence']['analystDomain']['effectiveFrom'] == '2025-01-01'
    assert link['toEvidence']['analystDomain']['effectiveFrom'] is None
    assert result['alternatives'][0]['domainCoverage']['corporate']['supporting'] == 1
    assert result['alternatives'][0]['domainCoverage']['humanitarian']['challenging'] == 1
    assert result['alternatives'][1]['crossDomainLinks'] == []
    assert s.PreviewRequest(**result['export']['plan']) == plan
    assert edges == before
    assert any('do not establish independence or confidence' in notice for notice in result['notices'])
    changed = plan.model_copy(deep=True)
    changed.evidenceLinks[0].rationale = 'A different explicit mechanism with separate uncertainty.'
    assert s.evaluate('p1', 5, changed, edges, nodes())['previewSha256'] != result['previewSha256']


@pytest.mark.parametrize('mutation', ['same-domain', 'missing-domain', 'foreign-edge', 'bad-date', 'unknown-alternative', 'duplicate'])
def test_cross_domain_plan_rejects_invalid_assignments_and_hypotheses(mutation):
    data = fusion_plan().model_dump(mode='json')
    if mutation == 'same-domain':
        data['evidenceDomains'][1]['domain'] = 'corporate'
    elif mutation == 'missing-domain':
        data['evidenceDomains'].pop()
    elif mutation == 'foreign-edge':
        data['evidenceLinks'][0]['toEdgeId'] = 'foreign'
    elif mutation == 'bad-date':
        data['evidenceDomains'][0]['effectiveTo'] = '2024-01-01'
    elif mutation == 'unknown-alternative':
        data['evidenceLinks'][0]['alternativeId'] = 'unknown'
    else:
        data['evidenceLinks'].append(data['evidenceLinks'][0])
    with pytest.raises(ValidationError):
        s.PreviewRequest(**data)


def test_cross_domain_preview_rejects_missing_saved_evidence():
    with pytest.raises(HTTPException) as exc:
        s.evaluate('p1', 5, fusion_plan(), {'e1': edge('e1')}, nodes())
    assert exc.value.status_code == 422


def test_cross_domain_api_rejects_foreign_assignment_and_preserves_annotated_dates(db):
    before = db.get(Project, 'p1').version
    plan = fusion_plan()
    result = s.scenario_preview('p1', plan, db)
    assert result['crossDomainLinks'][0]['fromEvidence']['analystDomain']['effectiveFrom'] == '2025-01-01'
    data = plan.model_dump(mode='json')
    data['evidenceDomains'][1]['edgeId'] = 'secret'
    data['evidenceLinks'][0]['toEdgeId'] = 'secret'
    with pytest.raises(HTTPException) as exc:
        s.scenario_preview('p1', s.PreviewRequest(**data), db)
    assert exc.value.status_code == 422
    assert db.get(Project, 'p1').version == before and not db.dirty


def test_scenario_draft_round_trip_revision_conflict_and_stale_graph(db):
    from app import scenario_drafts as drafts

    before = db.get(Project, 'p1').version
    plan = fusion_plan()
    created = drafts.create_scenario_draft('p1', plan, db)
    draft_id = created['id']
    assert created['revision'] == 1
    reopened = drafts.get_scenario_draft('p1', draft_id, db)
    assert s.PreviewRequest(**reopened['plan']) == plan
    assert drafts.list_scenario_drafts('p2', db)['drafts'] == []
    with pytest.raises(HTTPException) as exc:
        drafts.get_scenario_draft('p2', draft_id, db)
    assert exc.value.status_code == 404

    change = drafts.DraftUpdate(expectedRevision=1, plan=plan.model_copy(update={'title': 'Revised scenario'}))
    updated = drafts.update_scenario_draft('p1', draft_id, change, db)
    assert updated['revision'] == 2 and updated['title'] == 'Revised scenario'
    with pytest.raises(HTTPException) as exc:
        drafts.update_scenario_draft('p1', draft_id, change, db)
    assert exc.value.status_code == 409
    assert db.get(Project, 'p1').version == before

    db.get(Project, 'p1').version += 1
    db.commit()
    assert drafts.get_scenario_draft('p1', draft_id, db)['projectVersion'] == before
    with pytest.raises(HTTPException) as exc:
        drafts.update_scenario_draft('p1', draft_id, drafts.DraftUpdate(expectedRevision=2, plan=plan), db)
    assert exc.value.status_code == 409
