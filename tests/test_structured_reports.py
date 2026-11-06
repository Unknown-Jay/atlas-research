"""v0.29.2 deterministic text exports: refs, scope, redaction and revision guards."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.structured_reports import (StructuredReportRequest, generate_structured_report,
                                    MAX_ENTITIES)
from make_frontend import render

TOKEN = 'atlas-structured-report-test-token-2026-strong'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    engine = create_engine(f'sqlite:///{tmp_path / "structured.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    def dependency():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = dependency
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def setup(client):
    headers = {'Authorization': f'Bearer {TOKEN}'}
    created = client.post('/api/projects', headers=headers,
                          json={'title': 'Investigación Atlas & Review'}).json()
    pid = created['id']
    graph = {
        'title': 'Investigación Atlas & Review', 'version': created['version'],
        'nodes': [
            {'id': 'a', 'label': 'Álpha Org', 'type': 'Organization',
             'description': '<script>unsafe</script>', 'url': 'https://secret.example/node'},
            {'id': 'b', 'label': 'Beta Domain', 'type': 'Domain'},
            {'id': 'c', 'label': 'Third entity PRIVATE-C', 'type': 'Person'},
        ],
        'edges': [
            {'id': 'e1', 'source': 'a', 'target': 'b', 'label': 'controls',
             'citation': 'Registry A', 'url': 'https://secret.example/edge',
             'provider': 'Registry', 'confidence': 'Documented',
             'observedAt': '2026-04-11'},
            {'id': 'e2', 'source': 'a', 'target': 'b', 'label': 'does not control',
             'citation': 'Registry B', 'observedAt': '2026-04-12'},
            {'id': 'e3', 'source': 'b', 'target': 'c', 'label': 'mentioned in',
             'notes': 'PRIVATE-EDGE-SECRET', 'observedAt': '2026-05-10'},
        ], 'history': [],
    }
    updated = client.put(f'/api/projects/{pid}', headers=headers, json=graph)
    assert updated.status_code == 200, updated.text
    source = client.post(f'/api/projects/{pid}/sources', headers=headers, json={
        'title': 'Case reference', 'citation': 'Archival record',
        'url': 'https://secret.example/source', 'entityIds': ['a'],
        'observedAt': '2026-04-10',
    })
    assert source.status_code == 201, source.text
    client.post(f'/api/projects/{pid}/sources', headers=headers, json={
        'title': 'Unrelated PRIVATE source', 'entityIds': ['c'],
        'url': 'https://private.example/other',
    })
    version = updated.json()['version']
    return pid, version, headers


def fetch(c, pid, version, headers, **opts):
    return c.post(f'/api/projects/{pid}/reports/structured', headers=headers,
                  json={'format': 'markdown', 'projectVersion': version, **opts})


def test_markdown_report_provenance_analysis_and_no_changes(client, monkeypatch):
    pid, version, headers = setup(client)
    original = client.get(f'/api/projects/{pid}', headers=headers).json()
    audit_before = client.get('/api/audit', headers=headers).json()
    def never_call(*args, **kwargs):
        raise AssertionError('No provider or model call permitted')
    monkeypatch.setattr('app.assistant.call_ai', never_call)
    monkeypatch.setattr('httpx.AsyncClient.request', never_call)
    response = fetch(client, pid, version, headers, analystNotes='Unverified: needs primary source')
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['projectId'] == pid and data['projectVersion'] == version
    assert data['fileName'].endswith('.md') and '/' not in data['fileName']
    text = data['content']
    assert '# Atlas Investigation Report' in text
    assert '## Executive overview' in text
    assert '## Analytical observations' in text
    assert '## Research questions' in text
    assert '## Chronology of saved observations' in text
    assert '## Entity register' in text
    assert '## Relationship evidence register' in text
    assert '## Registered case sources' in text
    assert '[E0001]' in text and '[E0002]' in text and '[S0001]' in text
    assert '2026-04-11' in text and 'Archival record' in text
    assert 'No model or external' in text
    assert 'Unverified: needs primary source' in text
    assert '<script>unsafe</script>' not in text
    assert 'PRIMARY-EVIDENCE-DOES-NOT-EXIST' not in text
    assert client.get(f'/api/projects/{pid}', headers=headers).json() == original
    assert client.get('/api/audit', headers=headers).json() == audit_before


def test_plain_text_and_json_share_evidence_ids(client):
    pid, version, headers = setup(client)
    plain = fetch(client, pid, version, headers, format='text')
    assert plain.status_code == 200
    assert plain.json()['fileName'].endswith('.txt')
    assert 'RELATIONSHIP EVIDENCE REGISTER' in plain.json()['content']
    assert '[E0001]' in plain.json()['content']
    result = fetch(client, pid, version, headers, format='json')
    assert result.status_code == 200
    report = json.loads(result.json()['content'])
    assert report['schemaVersion'] == 'atlas-report/1'
    assert report['projectVersion'] == version
    assert [e['ref'] for e in report['relationships']] == ['E0001','E0002','E0003']
    assert [e['id'] for e in report['relationships']] == ['e1','e2','e3']
    assert [s['ref'] for s in report['sources']] == ['S0001','S0002']
    assert report['timeline'][0]['date'] == '2026-04-10'
    assert 'E0001' in report['analysis']['findings'][0]['evidenceRefs']
    assert report['summary']['sourceCoveragePercent'] == 67


def test_scope_limits_analysis_registered_sources_and_hidden_record(client):
    pid, version, headers = setup(client)
    response = fetch(client, pid, version, headers, selectedEntityIds=['a','b'])
    assert response.status_code == 200, response.text
    text = response.json()['content']
    assert 'PRIVATE-C' not in text
    assert 'PRIVATE-EDGE-SECRET' not in text
    assert 'Unrelated PRIVATE source' not in text
    assert '[E0003]' not in text
    report = json.loads(fetch(client, pid, version, headers,
                              format='json', selectedEntityIds=['a','b']).json()['content'])
    assert report['scope'] == 'selected_entities'
    assert report['summary']['entities'] == 2
    assert report['summary']['relationships'] == 2
    assert len(report['sources']) == 1
    assert report['analysis']['findings']
    assert set(report['analysis']['findings'][0]['evidenceRefs']) <= {'E0001','E0002'}


def test_redaction_and_selectable_sections(client):
    pid, version, headers = setup(client)
    result = fetch(client, pid, version, headers, format='json',
                   redactSourceUrls=True, includeSources=False, includeAnalysis=False,
                   includeTimeline=False, includeEntities=False)
    assert result.status_code == 200
    content = result.json()['content']
    report = json.loads(content)
    assert report['entities'] == [] and report['sources'] == []
    assert report['analysis'] is None and report['timeline'] == []
    assert all(row['url'] == '' for row in report['relationships'])
    assert 'https://secret.example' not in content
    assert report['urlFieldsRedacted'] is True
    assert report['summary']['documentedRelationships'] == 2
    assert 'free-text' in report['privacyNotice']


def test_stale_bad_selection_auth_and_no_untrusted_format(client):
    pid, version, headers = setup(client)
    assert fetch(client, pid, version - 1, headers).status_code == 409
    assert fetch(client, pid, version, {}).status_code == 401
    assert fetch(client, 'unknown', version, headers).status_code == 404
    assert fetch(client, pid, version, headers, selectedEntityIds=['missing']).status_code == 422
    assert fetch(client, pid, version, headers, selectedEntityIds=['a','a']).status_code == 422
    assert fetch(client, pid, version, headers, analystNotes='x' * 3001).status_code == 422
    assert fetch(client, pid, version, headers, format='html').status_code == 422


def test_deterministic_reference_order_and_report_limits():
    def node(i): return SimpleNamespace(id=f'n{i}', label=f'Node {i}', type='Domain',
                                        description='', citation='', url='', ordinal=i)
    graph = SimpleNamespace(id='p1', title='Narrow scope', version=4,
                            nodes=[node(i) for i in range(MAX_ENTITIES + 1)], edges=[])
    with pytest.raises(ValueError, match='safe export limits'):
        generate_structured_report(graph, [], StructuredReportRequest(projectVersion=4))
    subset = generate_structured_report(graph, [], StructuredReportRequest(
        projectVersion=4, selectedEntityIds=['n0'], includeAnalysis=False))
    assert subset['summary']['entities'] == 1
    assert '[N0001]' in subset['content']


def test_frontend_includes_report_builder_and_regenerated_build():
    root = Path(__file__).resolve().parents[1]
    html = render()
    assert (root / 'app/static/index.html').read_text() == html
    assert 'v0.29.2' in html
    assert 'Structured report builder' in html
    assert "format='json'" not in html  # UI submits user-selected allowed format
