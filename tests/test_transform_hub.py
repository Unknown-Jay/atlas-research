"""v0.30.9: installed SDK contracts, capability safety, authorization and revocation."""
from dataclasses import replace
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import security, transform_hub
from app.admin_security import password_hash, _FAILED
from app.database import Base, get_db
from app.main import CALLS, app
from app.models import AuditEvent, ProjectGrant

TOKEN = 'transform-hub-legacy-test-token-abcdefghijklmnopqrstuvwxyz'
OWNER = 'owner-credential-for-hub-test'
PASS = 'analyst-credential-for-hub-test'


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER, salt=b'h' * 24))
    monkeypatch.delenv('ATLAS_DISABLED_CONNECTORS', raising=False)
    monkeypatch.delenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', raising=False)
    for adapter in transform_hub.ADAPTERS.values():
        for secret in adapter.manifest.secrets:
            monkeypatch.delenv(secret, raising=False)
    _FAILED.clear();CALLS.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "hub.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(security, 'SessionLocal', factory)

    def db_override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as client:
            client.headers.update({'Authorization': 'Bearer '+TOKEN})
            project = client.post('/api/projects', json={'title':'Transform Hub test'}).json()
            graph = {'title':'Transform Hub test', 'version':1, 'nodes':[
                {'id':'company', 'type':'Organization', 'label':'Example Holdings'},
                {'id':'domain', 'type':'Domain', 'label':'example.org'},
                {'id':'phone', 'type':'Phone', 'label':'+358401234567'},
                {'id':'handle', 'type':'Username', 'label':'example.bsky.social'},
            ], 'edges':[]}
            assert client.put('/api/projects/'+project['id'], json=graph).status_code == 200
            yield client, factory, monkeypatch, project['id']
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear();CALLS.clear();engine.dispose()


def endpoint(pid):
    return f'/api/projects/{pid}/transforms/hub/execute'


def payload(node='company', transform='gleif', version=2, paid=False):
    return {'nodeId':node, 'transformId':transform, 'projectVersion':version, 'allowPaid':paid}


def install_stub(monkeypatch, transform='gleif', handler=None):
    async def fake(value, context):
        return {'provider':'Mock Registry', 'findings':[
            {'type':'Organization','label':'Example Registry Corporation','relation':'candidate LEI match',
             'sourceUrl':'https://example.org/evidence','citation':'Registry entry 42',
             'notes':'Review jurisdiction and official identifier.', 'externalId':'lei:XYZ',
             'confidence':'Unverified'},
        ], 'notice':'Candidate record only'}
    old=transform_hub.ADAPTERS[transform]
    monkeypatch.setitem(transform_hub.ADAPTERS, transform, replace(old, handler=handler or fake))


def test_catalog_is_typed_static_and_redacts_secrets(ctx):
    client, _, monkeypatch, _ = ctx
    monkeypatch.setenv('ATLAS_HUNTER_API_KEY', 'secret-must-never-leak')
    catalog=client.get('/api/transforms/hub')
    assert catalog.status_code==200
    content=catalog.json()
    assert content['execution']=='server-installed-only'
    assert len(content['transforms'])>=12
    assert 'secret-must-never-leak' not in catalog.text
    ids=[item['id'] for item in content['transforms']]
    assert len(set(ids))==len(ids)
    manifests={m['id']:m for m in content['transforms']}
    assert 'Organization' in manifests['gleif']['inputTypes']
    assert 'Email' in manifests['hunter']['outputTypes']
    assert manifests['hunter']['requiresCredentials'] is True
    assert manifests['hunter']['configured'] is True
    assert manifests['hunter']['available'] is False  # Owner disabled billable lookups.
    assert manifests['virustotal']['configured'] is False
    assert all(item['reviewRequired'] for item in content['transforms'])
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS', 'gleif,infrastructure_intel')
    data=client.get('/api/transforms/hub').json()['transforms']
    disabled={m['id']:m for m in data}
    assert disabled['gleif']['enabled'] is False
    assert disabled['rdap']['enabled'] is False
    assert disabled['ripestat']['enabled'] is True


def test_read_only_result_is_evidence_normalized_and_audited(ctx):
    client, factory, monkeypatch, pid=ctx
    install_stub(monkeypatch)
    before=client.get('/api/projects/'+pid).json()
    response=client.post(endpoint(pid),json=payload())
    assert response.status_code==200,response.text
    result=response.json()
    assert result['transformId']=='gleif'
    assert result['reviewRequired'] and result['graphModified'] is False
    assert result['findingCount']==1
    assert result['findings'][0]['citation']=='Registry entry 42'
    assert urlsplit(result['findings'][0]['sourceUrl']).hostname=='example.org'
    after=client.get('/api/projects/'+pid).json()
    assert before==after
    with factory() as db:
        rows=db.scalars(select(AuditEvent).where(AuditEvent.operation=='transform_hub_lookup')).all()
        assert len(rows)==1 and rows[0].project_id==pid
        assert 'Example Holdings' not in rows[0].details


def test_invalid_transform_entity_graph_revision_and_payload(ctx):
    client, _, monkeypatch, pid=ctx
    install_stub(monkeypatch)
    assert client.post(endpoint(pid),json=payload(transform='uninstalled')).status_code==404
    assert client.post(endpoint(pid),json=payload(node='domain')).status_code==422
    assert client.post(endpoint(pid),json=payload(node='missing')).status_code==404
    assert client.post(endpoint(pid),json=payload(version=1)).status_code==409
    assert client.post(endpoint(pid),json=payload(transform='../../bad')).status_code==422
    assert client.post(endpoint('not-a-project'),json=payload()).status_code==404
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','gleif')
    assert client.post(endpoint(pid),json=payload()).status_code==403


def test_provider_secrets_paid_confirmation_and_budget_checks(ctx):
    client, _, monkeypatch, pid=ctx
    for name in ('ATLAS_HUNTER_API_KEY','ATLAS_TWILIO_API_KEY','ATLAS_TWILIO_API_SECRET'):
        monkeypatch.setenv(name,'real-test-credential-long-enough')
    seen=[]
    async def fake(value, context):
        seen.append(context.allow_paid)
        return {'findings':[], 'notice':'No public records available'}
    install_stub(monkeypatch,'hunter',handler=fake)
    assert client.post(endpoint(pid),json=payload(node='domain', transform='hunter')).status_code==422
    assert client.post(endpoint(pid),json=payload(node='domain', transform='hunter',paid=True)).status_code==403
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    res=client.post(endpoint(pid),json=payload(node='domain',transform='hunter',paid=True))
    assert res.status_code==200,res.text
    assert seen==[True]
    assert client.post(endpoint(pid),json=payload(node='domain',transform='gleif',paid=True)).status_code==422


def test_unsafe_or_unexpected_provider_findings_are_filtered(ctx):
    client, _, monkeypatch, pid=ctx
    async def unsafe(value, context):
        return {'provider':'Mock', 'findings':[
            {'type':'Organization','label':'Allowed','relation':'candidate', 'sourceUrl':'javascript:alert(1)',
             'citation':'External report','confidence':'Dubious'},
            {'type':'Email','label':'unrelated@example.org','relation':'not declared'},
            {'type':'Organization','label':'Blank relation','relation':''},
            {'type':'Organization','label':'Valid URL','relation':'candidate','sourceUrl':'https://user:pass@example.org/'},
        ]}
    install_stub(monkeypatch,handler=unsafe)
    result=client.post(endpoint(pid),json=payload()).json()
    assert result['findingCount']==2
    assert all(not row['sourceUrl'] for row in result['findings'])
    assert result['findings'][0]['confidence']=='Unverified'


def test_project_grants_viewer_csrf_and_revocation_after_lookup(ctx):
    client, factory, monkeypatch, pid=ctx
    owner=client.post('/api/admin/login',json={'password': OWNER})
    assert owner.status_code==200,owner.text
    csrf={'X-Atlas-CSRF':owner.json()['csrfToken']}
    def user(name,role,grant):
        r=client.post('/api/admin/users',json={'username':name,'role':role,'password':PASS},headers=csrf)
        assert r.status_code==201,r.text
        user_id=r.json()['id']
        g=client.put(f'/api/admin/users/{user_id}/projects/{pid}',json={'role':grant},headers=csrf)
        assert g.status_code==200,g.text
        return user_id
    editor=user('researcher01','analyst','editor')
    user('viewer01','viewer','viewer')
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    with TestClient(app,base_url='http://127.0.0.1:8000') as guest:
        assert guest.get('/api/transforms/hub').status_code==401
        assert guest.post(endpoint(pid),json=payload()).status_code==401
        guest.headers.update({'Authorization':'Bearer '+TOKEN})
        assert guest.post(endpoint(pid),json=payload()).status_code==401
        login=guest.post('/api/access/login',json={'username':'viewer01','password':PASS})
        assert login.status_code==200
        assert guest.get('/api/transforms/hub').status_code==200
        headers={'X-Atlas-CSRF':login.json()['csrfToken']}
        assert guest.post(endpoint(pid),json=payload(),headers=headers).status_code==403
    with TestClient(app,base_url='http://127.0.0.1:8000') as analyst:
        login=analyst.post('/api/access/login',json={'username':'researcher01','password':PASS})
        assert login.status_code==200,login.text
        headers={'X-Atlas-CSRF':login.json()['csrfToken']}
        assert analyst.post(endpoint(pid),json=payload()).status_code==403
        install_stub(monkeypatch)
        assert analyst.post(endpoint(pid),json=payload(),headers=headers).status_code==200
        async def revoke(value, context):
            with factory() as db:
                grant=db.get(ProjectGrant,(editor,pid))
                db.delete(grant);db.commit()
            return {'findings':[], 'notice':'Revoked during lookup'}
        install_stub(monkeypatch,handler=revoke)
        assert analyst.post(endpoint(pid),json=payload(),headers=headers).status_code==404
        assert analyst.post(endpoint(pid),json=payload(),headers=headers).status_code==404


def test_result_discarded_when_graph_updated_during_provider_call(ctx):
    client, factory, monkeypatch, pid=ctx
    from app.models import Project
    async def modify(value, context):
        with factory() as db:
            project=db.get(Project,pid);project.version+=1;db.commit()
        return {'findings':[]}
    install_stub(monkeypatch,handler=modify)
    assert client.post(endpoint(pid),json=payload()).status_code==409


def test_gleif_structure_uses_saved_lei_and_returns_reviewable_evidence(ctx):
    from app import corporate_ownership, intelligence_sources, provider_usage

    client, _, monkeypatch, pid = ctx
    child = '5493004QI6E3PJNCEB09'
    parent = 'HWUPKR0MPOU8FGXBT394'
    transform = corporate_ownership.TRANSFORM_ID
    root = f'{intelligence_sources.GLEIF}/{child}'
    direct = f'{root}/direct-parent-relationship'
    exception = f'{root}/ultimate-parent-reporting-exception'
    graph_url = f'/api/projects/{pid}'
    calls = []

    async def fake_json(url, params=None):
        calls.append(url)
        resources = {
            root: {'type': 'lei-records', 'id': child, 'attributes': {'entity': {'jurisdiction': 'CL'}},
                   'relationships': {
                       'direct-parent': {'links': {'relationship-record': direct}},
                       'ultimate-parent': {'links': {'reporting-exception': exception}},
                   }},
            direct: {'type': 'relationship-records', 'id': 'record-42', 'attributes': {
                'relationship': {
                    'type': 'IS_DIRECTLY_CONSOLIDATED_BY', 'status': 'ACTIVE',
                    'startNode': {'type': 'LEI', 'id': child}, 'endNode': {'type': 'LEI', 'id': parent},
                    'periods': [{'type': 'DOCUMENT_FILING_PERIOD', 'startDate': '2020-02-01'}],
                },
                'registration': {'status': 'PUBLISHED', 'lastUpdateDate': '2022-03-01'},
            }},
            exception: {'type': 'reporting-exceptions', 'attributes': {
                'lei': child, 'category': 'ULTIMATE_ACCOUNTING_CONSOLIDATION_PARENT', 'reason': 'NO_LEI',
            }},
        }
        return {'data': resources[url]}

    attempts = []
    monkeypatch.setattr(intelligence_sources, 'provider_json', fake_json)
    monkeypatch.setattr(provider_usage, 'reserve', attempts.append)
    assert client.post(endpoint(pid), json=payload(transform=transform)).status_code == 422
    assert not calls and not attempts

    graph = client.get(graph_url).json()
    company = next(node for node in graph['nodes'] if node['id'] == 'company')
    company['externalId'] = f'lei:{child}'
    assert client.put(graph_url, json=graph).status_code == 200
    before = client.get(graph_url).json()
    eligibility = client.get(f'{graph_url}/transforms/hub/applicability').json()['transforms'][transform]
    assert [node['id'] for node in eligibility['readyNodes']] == ['company']

    response = client.post(endpoint(pid), json=payload(transform=transform, version=3))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['reviewRequired'] and not data['graphModified']
    assert data['findingCount'] == 1
    row = data['findings'][0]
    assert row['externalId'] == f'lei:{parent}' and row['sourceUrl'] == direct
    assert row['confidence'] == 'Unverified' and 'record-42' in row['citation']
    preview, = data['followUpPreviews']
    assert preview['findingIndex'] == 0 and preview['transformId'] == transform
    assert preview['cost'] == 'public' and preview['maxRequests'] == 3
    assert 'child jurisdiction CL' in row['notes'] and 'Document filing period: 2020-02-01' in row['notes']
    assert 'parent has no LEI' in data['notice'] and exception in data['notice']
    assert calls == [root, direct, exception] and attempts == ['gleif'] * 3
    assert client.get(graph_url).json() == before


@pytest.mark.asyncio
async def test_gleif_structure_never_follows_provider_supplied_urls(monkeypatch):
    from app import corporate_ownership, intelligence_sources

    lei = '5493004QI6E3PJNCEB09'
    calls = []

    async def fake_json(url, params=None):
        calls.append(url)
        return {'data': {'type': 'lei-records', 'id': lei, 'attributes': {},
                         'relationships': {'direct-parent': {'links': {
                             'relationship-record': 'http://127.0.0.1/private',
                         }}}}}

    monkeypatch.setattr(intelligence_sources, 'provider_json', fake_json)
    data = await corporate_ownership.inspect(lei)
    assert calls == [f'{intelligence_sources.GLEIF}/{lei}']
    assert not data['findings'] and 'no usable relationship' in data['notice']


def test_project_diagnostics_distinguish_provider_failure_quota_and_completion(ctx):
    from fastapi import HTTPException

    client, factory, monkeypatch, pid = ctx
    monkeypatch.setattr(transform_hub.provider_usage, 'SessionLocal', factory)
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'gleif=1')
    calls = []

    async def limited(value, context):
        calls.append(value)
        raise HTTPException(429, 'private-provider-detail')

    install_stub(monkeypatch, handler=limited)
    other = client.post('/api/projects', json={'title': 'Separate investigation'}).json()['id']
    diagnostics = f'/api/projects/{pid}/transforms/hub/applicability'
    assert client.get(diagnostics).json()['recentOutcomes'] == {}
    assert calls == []
    response = client.post(endpoint(pid), json=payload())
    assert response.status_code == 429 and 'private-provider-detail' not in response.text
    outcomes = client.get(diagnostics).json()['recentOutcomes']
    assert outcomes['gleif']['outcome'] == 'provider_rate_limited'
    assert outcomes['gleif']['at'].endswith('Z')
    assert client.get(f'/api/projects/{other}/transforms/hub/applicability').json()['recentOutcomes'] == {}

    quota = next(row for row in client.get('/api/transforms/hub').json()['usage']['providers']
                 if row['provider'] == 'gleif')
    assert quota['blocked'] is True and quota['attempts'] == 1
    assert client.post(endpoint(pid), json=payload()).status_code == 429
    assert client.get(diagnostics).json()['recentOutcomes']['gleif']['outcome'] == 'atlas_quota_exhausted'
    assert calls == ['Example Holdings']

    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'gleif=2')
    install_stub(monkeypatch)
    assert client.post(endpoint(pid), json=payload()).status_code == 200
    assert client.get(diagnostics).json()['recentOutcomes']['gleif']['outcome'] == 'completed'
    with factory() as db:
        failed = db.scalars(select(AuditEvent).where(AuditEvent.operation == 'transform_hub_attempt_failed')).all()
        assert {event.details for event in failed} == {
            'transform=gleif outcome=provider_rate_limited',
            'transform=gleif outcome=atlas_quota_exhausted',
        }


def test_catalog_remains_browsable_when_quota_configuration_is_invalid(ctx):
    client, _, monkeypatch, _ = ctx
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'private-invalid-config')
    response = client.get('/api/transforms/hub')
    assert response.status_code == 200
    assert response.json()['usage']['unavailable'] is True
    assert response.json()['transforms']
    assert 'private-invalid-config' not in response.text


def test_follow_up_preview_requires_cited_valid_provider_record_and_is_bounded():
    manifest = transform_hub.ADAPTERS['opensanctions_company_screen'].manifest

    def candidate(ident):
        return {'type': 'Dataset', 'label': f'OpenSanctions candidate {ident}',
                'externalId': ident, 'citation': 'Provider evidence fixture',
                'sourceUrl': f'https://www.opensanctions.org/entities/{ident}/',
                'relation': 'possible match'}

    wrong_host = {**candidate('test-wrong-host'), 'sourceUrl': 'https://example.org/entities/test-wrong-host/'}
    wrong_record = {**candidate('test-wrong-record'), 'sourceUrl': 'https://www.opensanctions.org/entities/different/'}
    missing_citation = {**candidate('test-missing-citation'), 'citation': ''}
    good = [candidate(f'test-candidate-{i}') for i in range(9)]
    rows = [wrong_host, wrong_record, missing_citation, good[0], good[0], *good[1:]]
    result = transform_hub.normalize_result(manifest, {'findings': rows}, 'Example company')
    previews = result['followUpPreviews']
    assert [item['findingIndex'] for item in previews] == [3, 5, 6, 7, 8]
    assert all(item['transformId'] == 'opensanctions_designation_history' and
               item['cost'] == 'billable' and item['maxRequests'] == 1 for item in previews)
    assert result['reviewRequired'] is True and result['graphModified'] is False
