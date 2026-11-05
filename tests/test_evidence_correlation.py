"""v0.28.5: conservative provenance correlation; never infer shared identity or write data."""
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

from app.database import Base, get_db
from app.main import app
from make_frontend import render


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "correlations.db"}',
                           connect_args={'check_same_thread': False})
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


def project(client, edges):
    created = client.post('/api/projects', json={'title': 'Evidence review'}).json()
    pid = created['id']
    graph = {'title': 'Evidence review', 'version': created['version'],
             'nodes': [{'id': x, 'type': 'Organization', 'label': x} for x in ('a','b','c')],
             'edges': edges, 'history': []}
    saved = client.put(f'/api/projects/{pid}', json=graph)
    assert saved.status_code == 200, saved.text
    return pid


def edge(id, label, url='', source='a', target='b', citation='', provider='', confidence='Unverified', observed=''):
    return {'id': id, 'source': source, 'target': target, 'label': label,
            'url': url, 'citation': citation, 'provider': provider,
            'confidence': confidence, 'observedAt': observed}


def test_multi_publisher_repeat_and_explicit_negation_are_review_leads(client):
    es = [
        edge('e1','controls', 'https://news-one.example/story', citation='Report one', provider='Publisher One'),
        edge('e2','controls', 'https://news-two.example/story', citation='Report two', provider='Publisher Two'),
        edge('e3','does not control', 'https://news-three.example/story', citation='Denial', provider='Publisher Three'),
        edge('e4','controls', 'https://news-one.example/story#copied', citation='Copied', provider='Mirror'),
        edge('e5','does not control', 'https://reverse.example/story', source='b', target='a'),
        edge('e6','associated with', source='a', target='c'),
    ]
    pid = project(client, es)
    before = client.get(f'/api/projects/{pid}').json()
    r = client.get(f'/api/projects/{pid}/investigation/correlations')
    assert r.status_code == 200, r.text
    data = r.json()
    assert data['summary']['relationships'] == 6
    group = next(x for x in data['groups'] if x['predicate'] == 'control' and x['source']['id']=='a')
    assert group['potentialConflict'] is True
    assert group['assertionCount'] == 4
    assert group['distinctReferenceCount'] == 3
    assert group['publisherDomainCount'] == 3
    assert group['reusedReferenceCount'] == 1
    assert {'explicit_claim_tension','multiple_publisher_domains','reused_reference'} <= set(group['signals'])
    assert group['assertions'][0]['id'] == 'e1'
    assert not any(x['potentialConflict'] and x['source']['id']=='b' for x in data['groups'])
    unsupported = next(x for x in data['groups'] if x['predicate'] == 'association')
    assert unsupported['signals'] == ['missing_reference']
    assert unsupported['missingReferenceCount'] == 1
    assert 'not proof' in data['methodology']
    assert client.get(f'/api/projects/{pid}').json() == before


def test_same_publisher_is_not_independent_and_polarity_is_strict(client):
    pid = project(client, [
        edge('e1','hosts','https://same.example/a'),
        edge('e2','hosts','https://same.example/b'),
        edge('e3','has access to','https://one.example/evidence',source='b'),
        edge('e4','no access to','https://two.example/evidence',source='b'),
    ])
    data = client.get(f'/api/projects/{pid}/investigation/correlations').json()
    hosts = next(x for x in data['groups'] if x['predicate']=='hosting')
    assert 'multiple_records_single_publisher' in hosts['signals']
    assert 'multiple_publisher_domains' not in hosts['signals']
    assert 'explicit_claim_tension' not in data['summary']['signals']


def test_missing_citation_and_provider_not_counted_as_evidence(client):
    pid = project(client, [
        edge('e1','controls',provider='Provider A',confidence='Documented'),
        edge('e2','controls',provider='Provider B',confidence='Documented'),
    ])
    g = client.get(f'/api/projects/{pid}/investigation/correlations').json()['groups'][0]
    assert g['distinctReferenceCount'] == 0
    assert g['publisherDomainCount'] == 0
    assert g['missingReferenceCount'] == 2
    assert 'multiple_publisher_domains' not in g['signals']


def test_results_scoped_sorted_and_capped(client):
    pid = project(client, [edge(f'e{i:03d}',f'unique relation {i:03d}') for i in range(101)])
    data = client.get(f'/api/projects/{pid}/investigation/correlations').json()
    assert data['summary']['reviewGroups'] == 101
    assert len(data['groups']) == 80 and data['truncated']
    assert client.get('/api/projects/no-such-project/investigation/correlations').status_code == 404
    empty = project(client, [])
    assert client.get(f'/api/projects/{empty}/investigation/correlations').json()['groups'] == []


def test_long_group_caps_details_without_corrupting_counts(client):
    es=[edge(f'e{i:03d}', 'controls', f'https://example{i}.org/article') for i in range(25)]
    pid=project(client,es)
    group=client.get(f'/api/projects/{pid}/investigation/correlations').json()['groups'][0]
    assert group['assertionCount']==25
    assert len(group['assertions'])==16
    assert group['assertionsTruncated']


def test_frontend_correlation_is_reproducible_and_read_only():
    root=Path(__file__).resolve().parents[1]
    html=render()
    assert (root/'app/static/index.html').read_text()==html
    assert 'v0.28.5' in html
    source=(root/'frontend/src/advanced_investigation.js').read_text()
    assert 'investigate correlate' in source
    assert 'investigation/correlations' in html
    assert "select('edge',a.id)" in source
    assert 'project.edges.push' not in source
    assert 'innerHTML' in source  # only static modal shell
