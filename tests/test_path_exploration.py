"""v0.30.7 alternative-path guarantees: deterministic, evidence-aware, scoped, bounded."""
from types import SimpleNamespace as Obj

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.path_exploration import PathExplorer, explore_paths


def graph():
    nodes = [Obj(id=x, label=x.upper(), type='Organization') for x in 'abcde']
    def edge(uid, source, target, confidence='Documented', citation='Registry', url=''):
        return Obj(id=uid, source=source, target=target, label='observed',
                   confidence=confidence, citation=citation, url=url,
                   provider='public-registry', observed_at='2026-11-07')
    return Obj(id='case', version=7, nodes=nodes, edges=[
        edge('e1', 'a', 'b'), edge('e2', 'b', 'd'),
        edge('e3', 'a', 'c', 'Probable', 'Host log'),
        edge('e4', 'd', 'c', 'Probable', 'Host log'),
        edge('e5', 'a', 'e', 'Unverified', ''),
        edge('e6', 'e', 'd', 'Unverified', ''),
        # A parallel unsourced edge must not replace a stronger documented record.
        edge('e7', 'a', 'b', 'Unverified', ''),
    ])


def node_routes(result):
    return [tuple(n['id'] for n in p['nodes']) for p in result['paths']]


def test_deterministic_alternatives_and_provenance():
    p = graph()
    result = explore_paths(p, 'a', 'd', max_paths=5)
    assert node_routes(result) == [('a', 'b', 'd'), ('a', 'c', 'd'), ('a', 'e', 'd')]
    assert result == explore_paths(p, 'a', 'd', max_paths=5)
    assert result['projectVersion'] == 7 and result['projectId'] == 'case'
    assert [v['documentedSteps'] for v in result['paths']] == [2, 0, 0]
    assert [v['sourcedSteps'] for v in result['paths']] == [2, 2, 0]
    assert result['paths'][0]['steps'][0]['id'] == 'e1'
    assert result['paths'][1]['steps'][1]['source'] == 'd'  # undirected traversal preserves direction
    assert result['paths'][0]['steps'][0]['citation'] == 'Registry'
    assert len(p.edges) == 7 and p.version == 7
    assert result['truncated'] is False


def test_filters_direction_exclusions_and_hops():
    p = graph()
    assert node_routes(explore_paths(p, 'a', 'd', evidence='sourced')) == [
        ('a', 'b', 'd'), ('a', 'c', 'd')]
    assert node_routes(explore_paths(p, 'a', 'd', evidence='documented')) == [('a', 'b', 'd')]
    assert node_routes(explore_paths(p, 'a', 'd', direction='forward')) == [
        ('a', 'b', 'd'), ('a', 'e', 'd')]
    assert node_routes(explore_paths(p, 'a', 'd', excluded=['b'])) == [
        ('a', 'c', 'd'), ('a', 'e', 'd')]
    assert node_routes(explore_paths(p, 'a', 'd', max_paths=1)) == [('a', 'b', 'd')]
    assert not explore_paths(p, 'a', 'd', max_hops=1)['found']
    assert node_routes(explore_paths(p, 'a', 'a')) == [('a',)]
    assert explore_paths(p, 'a', 'a')['paths'][0]['steps'] == []


def test_unknown_and_excluded_endpoints_are_errors():
    p = graph()
    with pytest.raises(Exception) as err:
        explore_paths(p, 'a', 'unknown')
    assert err.value.status_code == 404
    for excluded in (['a'], ['d'], ['unknown']):
        with pytest.raises(Exception) as err:
            explore_paths(p, 'a', 'd', excluded=excluded)
        assert err.value.status_code == 422


def test_fixed_expansion_budget_reports_incomplete_result(monkeypatch):
    import app.path_exploration as mod
    monkeypatch.setattr(mod, 'MAX_EXPANSIONS', 2)
    output = explore_paths(graph(), 'a', 'd', max_paths=5)
    assert output['truncated'] is True
    assert 'budget' in output['notice'].lower()
    # With insufficient budget, never invent a verified complete result.
    assert output['found'] is False


def test_path_api_validation_access_and_no_graph_writes(tmp_path, monkeypatch):
    token = 'path-exploration-api-test-very-long-token'
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_API_TOKEN', token)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    engine = create_engine('sqlite:///' + str(tmp_path / 'path.db'), connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    def override():
        with factory() as session:
            yield session
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            auth = {'Authorization': 'Bearer ' + token}
            project_id = client.post('/api/projects', json={'title': 'Routes'}, headers=auth).json()['id']
            data = {'version': 1, 'title': 'Routes', 'nodes': [
                {'id': x, 'label': x.upper(), 'type': 'Domain'} for x in 'abcd'],
                'edges': [
                    {'id': 'e1', 'source': 'a', 'target': 'b', 'label': 'observed',
                     'confidence': 'Documented', 'citation': 'Registry'},
                    {'id': 'e2', 'source': 'b', 'target': 'd', 'label': 'observed',
                     'confidence': 'Documented', 'citation': 'Registry'},
                    {'id': 'e3', 'source': 'a', 'target': 'c', 'label': 'observed',
                     'confidence': 'Probable', 'url': 'https://example.org/a'},
                    {'id': 'e4', 'source': 'c', 'target': 'd', 'label': 'observed',
                     'confidence': 'Probable', 'url': 'https://example.org/b'},
                ]}
            assert client.put('/api/projects/'+project_id, json=data, headers=auth).status_code == 200
            endpoint = f'/api/projects/{project_id}/graph-intelligence/paths/explore'
            query = {'sourceId': 'a', 'targetId': 'd', 'maxPaths': 3}
            assert client.post(endpoint, json=query).status_code == 401
            assert client.post(endpoint, json=query, headers=auth).status_code == 200
            response = client.post(endpoint, json=query, headers=auth).json()
            assert node_routes(response) == [('a', 'b', 'd'), ('a', 'c', 'd')]
            assert response['projectVersion'] == 2
            for bad in ({'maxPaths': 6}, {'maxHops': 0}, {'evidence': 'maybe'},
                        {'direction': 'backwards'}, {'excludeNodeIds': ['b', 'b']},
                        {'excludeNodeIds': ['x'] * 51}):
                assert client.post(endpoint, json={**query, **bad}, headers=auth).status_code == 422
            assert client.post(endpoint, json={**query, 'excludeNodeIds': ['a']}, headers=auth).status_code == 422
            assert client.post('/api/projects/no-such/graph-intelligence/paths/explore',
                               json=query, headers=auth).status_code == 404
            assert client.get('/api/projects/'+project_id, headers=auth).json()['version'] == 2
            assert [a['operation'] for a in client.get('/api/audit', headers=auth).json()] == [
                'project_saved', 'project_created']
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_loopless_rank_matches_exhaustive_small_graphs():
    """Compare K-shortest ranking against all simple paths on seeded graphs."""
    from random import Random
    rng = Random(307)
    for direction in ('undirected', 'forward'):
        for _ in range(24):
            nodes = [Obj(id=str(i), label=str(i), type='Domain') for i in range(6)]
            edges = []
            for a in range(6):
                for b in range(6):
                    if a == b or rng.random() > 0.24:
                        continue
                    source_kind = rng.choice(['Documented', 'Probable', 'Unverified'])
                    edges.append(Obj(id=f'e{a}-{b}', source=str(a), target=str(b),
                                     label='related', confidence=source_kind,
                                     citation='Record' if source_kind != 'Unverified' else '',
                                     url='', provider='', observed_at=''))
            p = Obj(id='seeded', version=1, nodes=nodes, edges=edges)
            index = PathExplorer(p, direction=direction)

            def simple_paths(at, remaining, path):
                if at == '5':
                    yield tuple(path)
                elif remaining:
                    for next_id in index.adj[at]:
                        if next_id not in path:
                            yield from simple_paths(next_id, remaining-1, path+[next_id])

            expected = sorted(simple_paths('0', 5, ['0']), key=index._cost)[:5]
            actual = index.explore('0', '5', max_hops=5, max_paths=5)
            assert node_routes(actual) == expected
