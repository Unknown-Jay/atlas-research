"""Phase 5.2: read-only, private graph analysis and optional provider transport."""
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app import assistant

TOKEN = 'long-safe-api-test-token-1234567890'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    engine = create_engine(f"sqlite:///{tmp_path / 'assistant.db'}", connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def project(c):
    h = {'Authorization': f'Bearer {TOKEN}'}
    created = c.post('/api/projects', json={'title': 'Infrastructure investigation'}, headers=h)
    pid = created.json()['id']
    data = {'version': 1, 'title': 'Infrastructure investigation', 'nodes': [
        {'id': 'n1', 'label': 'example.org', 'type': 'Domain'},
        {'id': 'n2', 'label': '203.0.113.10', 'type': 'IP Address'},
    ], 'edges': [{'id': 'e1', 'source': 'n1', 'target': 'n2', 'label': 'resolves to',
                 'confidence': 'Unverified', 'url': 'https://example.org/source'}], 'history': []}
    assert c.put(f'/api/projects/{pid}', json=data, headers=h).status_code == 200
    return pid, h


def test_auth_schema_and_disabled_provider(client):
    pid, h = project(client)
    assert client.get('/api/assistant/status').status_code == 401
    assert client.post(f'/api/projects/{pid}/assistant', json={'question': 'Explain this graph'}).status_code == 401
    assert client.get('/api/assistant/status', headers=h).json()['configured'] is False
    assert client.post(f'/api/projects/{pid}/assistant', headers=h, json={'question': 'Why?'}).status_code == 422
    assert client.post(f'/api/projects/{pid}/assistant', headers=h,
                       json={'question': 'Explain the connections'}).status_code == 503
    assert client.get(f'/api/projects/{pid}', headers=h).json()['version'] == 2
    assert len(client.get('/api/audit', headers=h).json()) == 2  # AI did not write anything


def test_context_and_openai_request(client, monkeypatch):
    pid, h = project(client)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY', 'test-secret-not-real')
    monkeypatch.setenv('ATLAS_OPENAI_MODEL', 'gpt-6-luna')
    seen = {}

    def fake_request(request):
        seen['url'] = str(request.url)
        seen['auth'] = request.headers.get('authorization')
        seen['body'] = json.loads(request.content)
        return httpx.Response(200, json={'output': [
            {'type': 'message', 'content': [{'type': 'output_text', 'text': 'The graph records a link [R1]. Unknown [R999].'}]}]})

    transport = httpx.MockTransport(fake_request)
    real_client = httpx.AsyncClient
    monkeypatch.setattr(assistant.httpx, 'AsyncClient', lambda **kwargs: real_client(transport=transport, **kwargs))
    r = client.post(f'/api/projects/{pid}/assistant', headers=h,
                    json={'question': 'Which links are evidenced?'})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out['references'][0]['edgeId'] == 'e1'
    assert len(out['references']) == 1
    assert '[R999]' not in out['answer']
    assert out['invalidReferences'] == 1
    assert out['graphVersion'] == 2
    assert seen['url'] == 'https://api.openai.com/v1/responses'
    assert seen['auth'] == 'Bearer test-secret-not-real'
    assert seen['body']['store'] is False
    assert 'example.org' in seen['body']['input']
    assert 'test-secret-not-real' not in r.text
    assert client.get(f'/api/projects/{pid}', headers=h).json()['version'] == 2


def test_ollama_local_only_and_failed_provider(client, monkeypatch):
    pid, h = project(client)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'ollama')
    monkeypatch.setenv('ATLAS_OLLAMA_URL', 'http://attacker.example:11434')
    assert client.post(f'/api/projects/{pid}/assistant', headers=h,
                       json={'question': 'What does it show?'}).status_code == 503
    monkeypatch.setenv('ATLAS_OLLAMA_URL', 'http://localhost:11434')

    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={'response': 'Relation [R1] is unverified.'}))
    monkeypatch.setattr(assistant.httpx, 'AsyncClient', lambda **kw: real_client(transport=transport, **kw))
    result = client.post(f'/api/projects/{pid}/assistant', headers=h,
                         json={'question': 'What does it show?'})
    assert result.status_code == 200
    assert result.json()['provider'] == 'ollama'
    assert result.json()['references'][0]['ref'] == 'R1'


def test_context_limits():
    from types import SimpleNamespace as S
    nodes = [S(id=str(i), label=f'node {i}', type='Domain', description='x'*900,
               citation='', url='') for i in range(70)]
    edges = [S(id=f'e{i}', source='0', target='1', label='observed',
               confidence='Unverified', citation='', url='', notes='x'*500,
               observed_at='') for i in range(120)]
    ctx = assistant.build_context(S(nodes=nodes, edges=edges, title='Test', version=3), 'review sources')
    assert ctx.truncated is True
    assert len(ctx.payload['entities']) == 60
    assert len(ctx.payload['relationships']) == 110
    assert len(ctx.payload['relationships'][0]['notes']) == 400
    assert len(ctx.references) == 110
