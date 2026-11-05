"""v0.29 read-only investigation briefing: topology, provenance, project scope."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.investigation_briefing import _articulation_points, build_briefing
from app.main import app
from make_frontend import render


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "brief.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    def session():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


def example():
    nodes = [{'id': i, 'type': 'Organization', 'label': i} for i in
             ('hub-left', 'hub-right', 'connector', 'left-a', 'left-b', 'left-c',
              'right-a', 'right-b', 'right-c', 'island')]
    edges = []
    def add(i, src, dst, label='associated with', url='', citation=''):
        edges.append({'id': i, 'source': src, 'target': dst, 'label': label,
                      'url': url, 'citation': citation, 'confidence': 'Unverified'})
    for idx, leaf in enumerate(('left-a', 'left-b', 'left-c')):
        add(f'left-{idx}', 'hub-left', leaf, url=f'https://source.example/{idx}')
    for idx, leaf in enumerate(('right-a', 'right-b', 'right-c')):
        add(f'right-{idx}', 'hub-right', leaf, url=f'https://other.example/{idx}')
    add('bridge-left', 'hub-left', 'connector')
    add('bridge-right', 'connector', 'hub-right')
    add('conflict-yes', 'hub-left', 'left-a', 'controls', url='https://first.example/a')
    add('conflict-no', 'hub-left', 'left-a', 'does not control', url='https://second.example/a')
    return nodes, edges


def test_api_source_linked_and_preserves_graph(client):
    project = client.post('/api/projects', json={'title': 'Brief test'}).json()
    pid = project['id']
    nodes, edges = example()
    saved = client.put(f'/api/projects/{pid}', json={
        'title': 'Brief test', 'version': project['version'],
        'nodes': nodes, 'edges': edges, 'history': [],
    })
    assert saved.status_code == 200, saved.text
    before = client.get(f'/api/projects/{pid}').json()
    response = client.get(f'/api/projects/{pid}/investigation/briefing')
    assert response.status_code == 200, response.text
    data = response.json()
    assert data['projectId'] == pid and data['version'] == before['version']
    assert data['summary']['entities'] == 10
    assert data['summary']['relationships'] == 10
    assert data['summary']['components'] == 2
    assert data['summary']['sourceReferencedRelationships'] == 8
    assert data['summary']['explicitClaimTensions'] == 1
    assert {'hub-left', 'hub-right'} <= {h['entity']['id'] for h in data['hubs']}
    assert 'connector' in {b['entity']['id'] for b in data['connectors']}
    assert any(g['code'] == 'missing_relationship_sources' for g in data['researchGaps'])
    assert any(g['code'] == 'review_conflicting_claims' for g in data['researchGaps'])
    assert data['evidenceReviews'][0]['evidence'][0]['id'] in {'conflict-yes','conflict-no'}
    assert data['methodology'].startswith('Read-only heuristic')
    assert 'No external lookup or AI call occurs' in data['methodology']
    assert client.get(f'/api/projects/{pid}').json() == before
    assert client.get('/api/projects/not-a-project/investigation/briefing').status_code == 404


def test_connector_without_many_edges_and_no_false_conflict(client):
    project = client.post('/api/projects', json={'title': 'Simple'}).json()
    pid = project['id']
    nodes, edges = example()
    edges = [e for e in edges if e['id'].startswith('left-') or e['id'].startswith('right-') or e['id'].startswith('bridge-')]
    save = client.put(f'/api/projects/{pid}', json={'title':'Simple','version':project['version'],'nodes':nodes,'edges':edges,'history':[]})
    assert save.status_code == 200
    data = client.get(f'/api/projects/{pid}/investigation/briefing').json()
    assert data['summary']['explicitClaimTensions'] == 0
    link = next(row for row in data['connectors'] if row['entity']['id'] == 'connector')
    assert link['distinctNeighbors'] == 2
    assert link['savedRelationships'] == 2
    assert link['sourceReferencedRelationships'] == 0
    assert any(row['code'] == 'connector_evidence' and row['entityId'] == 'connector' for row in data['researchGaps'])


def test_empty_and_no_edges(client):
    created = client.post('/api/projects', json={'title': 'Empty'}).json()
    data = client.get(f'/api/projects/{created["id"]}/investigation/briefing').json()
    assert data['summary']['entities'] == 0 and data['summary']['components'] == 0
    assert not data['hubs'] and not data['connectors']
    assert data['researchGaps'][0]['code'] == 'no_relationship_evidence'


def test_iterative_articulation_handles_long_chain_and_cycles():
    adj = {str(i):set() for i in range(2000)}
    for i in range(1999):
        a, b = str(i), str(i + 1)
        adj[a].add(b)
        adj[b].add(a)
    points = _articulation_points(adj)
    assert len(points) == 1998 and '0' not in points and '1999' not in points
    triangle = {'a': {'b','c'}, 'b': {'a','c'}, 'c': {'a','b'}}
    assert _articulation_points(triangle) == set()


def test_order_is_deterministic_and_results_bounded():
    nodes, edges = example()
    def make(reverse):
        ns = reversed(nodes) if reverse else nodes
        es = reversed(edges) if reverse else edges
        return SimpleNamespace(id='demo',version=1,
            nodes=[SimpleNamespace(**{'id':n['id'],'type':n['type'],'label':n['label']}) for n in ns],
            edges=[SimpleNamespace(id=e['id'],source=e['source'],target=e['target'],label=e['label'],
                url=e['url'],citation=e['citation'],confidence=e['confidence'],notes='',provider='',observed_at='') for e in es])
    assert build_briefing(make(False)) == build_briefing(make(True))


def test_frontend_generated_and_no_auto_import():
    root = Path(__file__).resolve().parents[1]
    html = render()
    assert html == (root / 'app/static/index.html').read_text()
    assert 'v0.29.0' in html
    src = (root / 'frontend/src/advanced_investigation.js').read_text()
    assert 'investigate brief' in src
    assert 'investigation/briefing' in src
    assert 'No model-generated conclusions' in src
    assert "select('edge'" not in src.split('async function advBriefing(){',1)[1].split('const ADV_PROVIDER_BY_TYPE',1)[0]
