"""v0.29.5: explicit exact-identifier project comparison and its limitations."""
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    engine = create_engine(f'sqlite:///{tmp_path / "compare.db"}',
                           connect_args={'check_same_thread': False})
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


def project(c, title, nodes, edges=()):
    response = c.post('/api/projects', json={'title': title})
    assert response.status_code == 201
    pid = response.json()['id']
    data = {'title': title, 'version': 1, 'nodes': nodes, 'edges': list(edges), 'history': []}
    save = c.put(f'/api/projects/{pid}', json=data)
    assert save.status_code == 200, save.text
    return pid


def node(id, label, type='Domain', **kwargs):
    return {'id': id, 'label': label, 'type': type, **kwargs}


def compare(c, base, target, **options):
    return c.post(f'/api/projects/{base}/investigation/compare',
                  json={'targetProjectId': target, **options})


def test_exact_domain_ip_and_external_id_with_source_evidence(client):
    c = client
    base = project(c, 'Alpha', [
        node('d1', 'EXAMPLE.org.', citation='Recorded DNS', url='https://example.org/src'),
        node('i1', '8.8.8.8', 'IP Address'),
        node('q1', 'Entity A', 'Organization', externalId='Q42'),
        node('user', '@shared_user', 'Username')],
        [{'id': 'e1', 'source': 'd1', 'target': 'i1', 'label': 'resolves to',
          'citation': 'DNS record', 'url': 'https://dns.example/data', 'confidence': 'Probable'}])
    target = project(c, 'Beta', [
        node('d2', 'example.ORG'), node('i2', '8.8.8.8', 'IP Address'),
        node('q2', 'Entity B', 'Organization', externalId='Q42'),
        node('user2', 'shared_user', 'Username')])
    before = c.get(f'/api/projects/{base}').json(), c.get(f'/api/projects/{target}').json()
    result = compare(c, base, target)
    assert result.status_code == 200, result.text
    data = result.json()
    assert data['summary'] == {'overlappingIndicators': 3, 'totalEntityPairs': 3,
                                'sharedIdentifierPairs': 3, 'handleCandidatePairs': 0,
                                'shown': 3, 'truncated': False}
    assert {x['kind'] for x in data['matches']} == {'domain', 'ip', 'wikidata'}
    domain = next(x for x in data['matches'] if x['kind'] == 'domain')
    assert domain['canonicalValue'] == 'example.org'
    assert domain['source']['citation'] == 'Recorded DNS'
    assert domain['source']['relatedRelationshipCount'] == 1
    assert domain['source']['relationshipEvidence'][0]['citation'] == 'DNS record'
    assert data['scope']['includeHandleCandidates'] is False
    assert 'not proof' in data['methodology']
    assert before == (c.get(f'/api/projects/{base}').json(), c.get(f'/api/projects/{target}').json())


def test_usernames_opt_in_are_weak_and_private_ips_excluded(client):
    c = client
    a = project(c, 'One', [node('u1', '@Some_User', 'Username'),
                           node('p', '10.0.0.1', 'IP Address'),
                           node('person', 'Alex Smith', 'Person'),
                           node('private', 'localhost', 'Domain')])
    b = project(c, 'Two', [node('u2', 'some_user', 'Username'),
                           node('p2', '10.0.0.1', 'IP Address'),
                           node('person2', 'Alex Smith', 'Person'),
                           node('private2', 'localhost', 'Domain')])
    assert compare(c, a, b).json()['matches'] == []
    data = compare(c, a, b, includeHandleCandidates=True).json()
    assert len(data['matches']) == 1
    assert data['matches'][0]['signal'] == 'review_candidate'
    assert data['summary']['sharedIdentifierPairs'] == 0
    assert data['summary']['handleCandidatePairs'] == 1


def test_cross_type_labels_and_unselected_third_project_are_excluded(client):
    c = client
    a = project(c, 'A', [node('a', 'example.net')])
    b = project(c, 'B', [node('b', 'example.net', 'Person')])
    third = project(c, 'Secret other', [node('c', 'example.net')])
    data = compare(c, a, b).json()
    assert data['matches'] == []
    assert 'Secret other' not in str(data)
    data2 = compare(c, a, third).json()
    assert len(data2['matches']) == 1
    assert 'B' not in str(data2['targetProject']['title'])


def test_bounded_duplicate_pairs_and_deterministic_order(client):
    c = client
    a = project(c, 'A', [node(f'a{i}', 'same.example') for i in range(25)])
    b = project(c, 'B', [node(f'b{i}', 'same.example') for i in range(25)])
    r = compare(c, a, b, limit=7)
    assert r.status_code == 200
    data = r.json()
    assert data['summary']['totalEntityPairs'] == 625
    assert data['summary']['truncated'] is True
    assert len(data['matches']) == 7
    assert data['matches'][0]['source']['id'] == 'a0'
    assert data['matches'][0]['target']['id'] == 'b0'
    assert compare(c, a, b, limit=7).json() == data


def test_invalid_request_missing_project_and_self_compare(client):
    c = client
    a = project(c, 'A', [node('a', 'first.example')])
    assert compare(c, a, a).status_code == 422
    assert compare(c, a, 'not-found').status_code == 404
    assert compare(c, 'not-found', a).status_code == 404
    assert compare(c, a, a, limit=0).status_code == 422
    assert compare(c, a, a, limit=151).status_code == 422
    assert compare(c, a, a, includeHandleCandidates='not-a-bool').status_code == 422


def test_idna_domain_match_and_no_catch_all_text(client):
    c = client
    a = project(c, 'A', [node('a', 'bücher.example'), node('x', 'https://foo.example', 'Domain')])
    b = project(c, 'B', [node('b', 'xn--bcher-kva.example'), node('y', 'https://foo.example', 'Domain')])
    matches = compare(c, a, b).json()['matches']
    assert len(matches) == 1
    assert matches[0]['canonicalValue'] == 'xn--bcher-kva.example'
