"""v0.29.1 deterministic analysis: source IDs, read-only behavior and provider boundaries."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.analysis_providers import prepare_envelope, validate_model_citations
from app.analysis_workspace import build_analysis
from app.database import Base, get_db
from app.main import app
from make_frontend import render

TOKEN = 'atlas-analysis-test-token-longer-than-24-characters'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    engine = create_engine(f'sqlite:///{tmp_path / "analysis.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def dependency():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = dependency
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def prepare(client):
    headers = {'Authorization': f'Bearer {TOKEN}'}
    project = client.post('/api/projects', json={'title': 'Analysis test'}, headers=headers).json()
    pid = project['id']
    graph = {'title': 'Analysis test', 'version': project['version'], 'history': [],
             'nodes': [{'id': k, 'type': 'Organization', 'label': k} for k in ('a','b','c','d')],
             'edges': [
                 {'id': 'claim-yes', 'source': 'a','target':'b','label':'controls',
                  'url':'https://publisher-one.example/story', 'confidence':'Unverified'},
                 {'id': 'claim-no', 'source': 'a','target':'b','label':'does not control',
                  'citation':'Public registry extract', 'confidence':'Documented'},
                 {'id': 'unsourced', 'source': 'b','target':'c','label':'related to',
                  'notes':'PRIVATE-NOTES-DO-NOT-EXPORT'},
                 {'id': 'link', 'source': 'c','target':'d','label':'connected to',
                  'url':'https://publisher-two.example/report'},
             ]}
    result = client.put(f'/api/projects/{pid}', json=graph, headers=headers)
    assert result.status_code == 200, result.text
    return pid, headers


def test_api_local_read_only_without_keys_or_external_calls(client, monkeypatch):
    pid, headers = prepare(client)
    before = client.get(f'/api/projects/{pid}', headers=headers).json()

    def forbidden(*args, **kwargs):
        raise AssertionError('Unexpected external provider call')

    monkeypatch.setattr('app.assistant.call_ai', forbidden)
    monkeypatch.setattr('httpx.AsyncClient.request', forbidden)
    result = client.get(f'/api/projects/{pid}/investigation/analysis-workspace', headers=headers)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data['projectId'] == pid and data['version'] == before['version']
    assert data['mode'] == 'deterministic'
    assert data['modelUsed'] is False and data['externalRequests'] is False
    assert data['provider']['assistantConfigured'] is False
    assert data['provider']['modelInvocationAvailableHere'] is False
    assert data['coverage']['entities'] == 4
    assert data['coverage']['relationships'] == 4
    assert '4 entities and 4 relationships' in data['overview']
    assert any(f['kind'] == 'saved_claim_review' and f['reviewStatus'] == 'priority'
               for f in data['findings'])
    assert any(q['code'] == 'missing_relationship_sources' for q in data['researchQuestions'])
    assert {r['edgeId'] for r in data['references']} <= {'claim-yes','claim-no','link'}
    assert 'unsourced' not in {r['edgeId'] for r in data['references']}
    assert 'PRIVATE-NOTES-DO-NOT-EXPORT' not in json.dumps(data)
    assert client.get(f'/api/projects/{pid}', headers=headers).json() == before


def test_auth_not_found_and_no_audit_event(client):
    pid, headers = prepare(client)
    assert client.get(f'/api/projects/{pid}/investigation/analysis-workspace').status_code == 401
    assert client.get('/api/projects/no-such-project/investigation/analysis-workspace', headers=headers).status_code == 404
    before = client.get('/api/audit', headers=headers).json()
    for _ in range(3):
        assert client.get(f'/api/projects/{pid}/investigation/analysis-workspace', headers=headers).status_code == 200
    assert client.get('/api/audit', headers=headers).json() == before


def test_existing_configured_ai_does_not_trigger_model(client, monkeypatch):
    pid, headers = prepare(client)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY', 'TOP-SECRET-FOR-TEST')
    result = client.get(f'/api/projects/{pid}/investigation/analysis-workspace', headers=headers)
    assert result.status_code == 200
    data = result.json()
    assert data['provider']['assistantConfigured'] is True
    assert data['provider']['configuredAssistant'] == 'openai'
    assert data['modelUsed'] is False
    assert 'TOP-SECRET-FOR-TEST' not in result.text


def test_future_envelope_minimal_and_citation_fail_closed(client):
    pid, headers = prepare(client)
    data = client.get(f'/api/projects/{pid}/investigation/analysis-workspace', headers=headers).json()
    envelope = prepare_envelope(data)
    assert envelope.project_id == pid and envelope.project_version == data['version']
    assert len(envelope.content.encode()) <= 18000
    assert 'PRIVATE-NOTES-DO-NOT-EXPORT' not in envelope.content
    assert 'projectTitle' not in envelope.content
    valid_tag = envelope.permitted_refs[0]
    assert validate_model_citations(f'Needs review [{valid_tag}]', envelope)
    assert not validate_model_citations('Invented [R9999]', envelope)
    assert not validate_model_citations('A' * 12001, envelope)
    with pytest.raises(ValueError):
        prepare_envelope({**data,'modelUsed':True})


def test_deterministic_reverse_order_and_no_sources():
    def graph(reverse):
        nodes = [SimpleNamespace(id=i,label=i,type='Organization') for i in ('a','b','c')]
        edges = [SimpleNamespace(id=k,source=a,target=b,label=label,confidence='Unverified',
                                 citation='',url='',provider='',observed_at='',notes='')
                 for k,a,b,label in [('1','a','b','linked'),('2','b','c','linked')]]
        return SimpleNamespace(id='project',version=5,
            nodes=list(reversed(nodes)) if reverse else nodes,
            edges=list(reversed(edges)) if reverse else edges)
    x = build_analysis(graph(False))
    y = build_analysis(graph(True))
    assert x == y
    assert not x['references']
    assert all(not finding['evidenceRefs'] for finding in x['findings'])
    assert any(question['code'] == 'missing_relationship_sources' for question in x['researchQuestions'])


def test_rendered_frontend_contains_clear_no_model_status():
    path = Path(__file__).resolve().parents[1]
    html = render()
    assert (path / 'app/static/index.html').read_text() == html
    assert 'v0.29.1' in html
    js = (path / 'frontend/src/advanced_investigation.js').read_text()
    assert 'investigate analyze' in js
    assert 'data-advtab="analysis"' in js
    assert 'analysis-workspace' in js
    panel = js.split('async function advAnalysis(){',1)[1].split('const ADV_PROVIDER_BY_TYPE=',1)[0]
    assert "model invoked" in panel
    assert '/assistant' not in panel and 'never calls /assistant' in js
    assert 'textContent' in js
