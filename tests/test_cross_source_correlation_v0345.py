"""v0.34.5 reviewed correlations: no networking, no writes, no identity attribution."""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace as S

import pytest

from app import cross_source_correlation as corr
from app import evidence_correlation
from app.version import VERSION


def node(id, name=None, type='Organization'):
    return S(id=id, label=name or id, type=type)


def edge(id, label, *, source='a', target='b', provider='', url='',
         citation='', confidence='Unverified', observed_at=''):
    return S(id=id, label=label, source=source, target=target,
             provider=provider, url=url, citation=citation,
             confidence=confidence, observed_at=observed_at, notes='')


def project(edges, nodes=None, version=5):
    return S(id='project-a', version=version,
             nodes=nodes if nodes is not None else [node('a'), node('b'), node('c')],
             edges=edges)


def test_distinct_provider_reports_are_review_leads_not_confidence_scores():
    p = project([
        edge('e1', 'hosts', provider='Shodan', url='https://www.shodan.io/host/8.8.8.8'),
        edge('e2', 'hosts', provider='Censys', url='https://search.censys.io/hosts/8.8.8.8'),
    ])
    before = deepcopy(p)
    one = corr.analyze(p)
    two = corr.analyze(p)
    assert one == two
    assert p == before
    g = one['profiles'][0]
    assert g['providerCount'] == 2
    assert g['providers'] == ['censys', 'shodan']
    assert g['publisherDomainCount'] == 2
    assert g['referenceCount'] == 2
    assert 'multiple_provider_reports' in g['signals']
    assert 'multiple_publisher_domains' in g['signals']
    assert g['reviewRequired'] and not g['potentialClaimTension']
    assert 'not independent-source verification' in one['methodology']
    assert 'confidenceScore' not in str(one)


@pytest.mark.parametrize('first,second,expected', [
    ('Shodan InternetDB', 'Shodan Host Intelligence', 'shodan'),
    ('Censys Platform', 'censys', 'censys'),
    ('urlscan.io', 'urlscan', 'urlscan'),
    ('VirusTotal IP Historical TLS Certificates', 'virustotal', 'virustotal'),
    ('SecurityTrails Historical A Records', 'SecurityTrails Historical NS Records', 'securitytrails'),
])
def test_known_provider_variants_do_not_count_as_independent(first, second, expected):
    p = project([edge('e1', 'hosts', provider=first, citation='One'),
                 edge('e2', 'hosts', provider=second, citation='Two')])
    g = corr.analyze(p)['profiles'][0]
    assert g['providers'] == [expected]
    assert g['providerCount'] == 1
    assert 'multiple_provider_reports' not in g['signals']


def test_reused_url_with_different_fragment_does_not_mean_independence():
    p = project([
        edge('e1', 'controls', provider='Provider-A', url='https://example.org/report#one'),
        edge('e2', 'controls', provider='Provider-B', url='https://EXAMPLE.org/report#two'),
    ])
    g = corr.analyze(p)['profiles'][0]
    assert g['providerCount'] == 2
    assert g['referenceCount'] == 1 and g['reusedReferenceCount'] == 1
    assert g['publisherDomainCount'] == 1
    assert 'reused_reference' in g['signals']
    assert 'multiple_publisher_domains' not in g['signals']


def test_missing_reference_not_mistaken_for_two_credible_sources():
    g = corr.analyze(project([edge('a1', 'owns', provider='A'),
                              edge('a2', 'owns', provider='B')]))['profiles'][0]
    assert g['providerCount'] == 2
    assert g['referenceCount'] == 0
    assert g['publisherDomainCount'] == 0
    assert g['missingReferenceCount'] == 2
    assert 'missing_reference' in g['signals']


def test_citation_is_reference_without_publisher_domain():
    g = corr.analyze(project([edge('e1', 'hosts', citation='Doc 24'),
                              edge('e2', 'hosts', citation='DOC 24')]))['profiles'][0]
    assert g['referenceCount'] == 1 and g['reusedReferenceCount'] == 1
    assert g['publisherDomainCount'] == 0


@pytest.mark.parametrize('bad', [
    'file:///etc/passwd', 'javascript:alert(1)', 'http://user:password@example.org/path',
    'http://127.0.0.1\n/evil', 'https://[bad', 'http://example.com:invalid',
])
def test_unsafe_source_url_is_not_exposed(bad):
    p = project([edge('one', 'hosts', provider='A', url=bad)])
    g = corr.analyze(p)['profiles'][0]
    assert g['assertions'][0]['sourceUrl'] == ''
    assert g['missingReferenceCount'] == 1


def test_direction_and_exact_predicates_are_distinct():
    p = project([
        edge('1', 'hosts', source='a', target='b'),
        edge('2', 'hosts', source='b', target='a'),
        edge('3', 'hosting', source='a', target='b'),
        edge('4', 'hosts', source='a', target='c'),
    ])
    result = corr.analyze(p)
    assert len(result['profiles']) == 4
    assert all(g['assertionCount'] == 1 for g in result['profiles'])


def test_only_explicit_same_direction_negation_is_potential_tension():
    p = project([
        edge('e1', 'controls', provider='A', citation='Report A'),
        edge('e2', 'does not control', provider='B', citation='Report B'),
        edge('e3', 'does not control', source='b', target='a', citation='Different direction'),
        edge('e4', 'might control', source='a', target='c'),
        edge('e5', 'does not control', source='a', target='c'),
    ])
    r = corr.analyze(p)
    g = next(g for g in r['profiles'] if g['source']['id'] == 'a' and g['target']['id'] == 'b')
    assert g['predicate'] == 'control'
    assert g['potentialClaimTension']
    assert {a['polarity'] for a in g['assertions']} == {'affirmed', 'denied'}
    assert sum(g['potentialClaimTension'] for g in r['profiles']) == 1
    assert r['summary']['potentialClaimTensions'] == 1


def test_determinism_independent_of_graph_edge_order():
    edges = [edge('e8', 'hosts', provider='B', url='https://b.example/r'),
             edge('e7', 'hosts', provider='A', url='https://a.example/r')]
    one = corr.analyze(project(edges))
    two = corr.analyze(project(list(reversed(edges))))
    assert one == two
    assert one['previewSha256'] == two['previewSha256']


def test_changing_hidden_thirteenth_assertion_changes_preview_digest():
    edges = [edge(f'e{i:02d}', 'hosts', provider='A', citation=f'Reference {i}') for i in range(15)]
    first = corr.analyze(project(edges))
    assert first['profiles'][0]['assertionsTruncated']
    edges[-1].citation = 'Changed later reference'
    second = corr.analyze(project(edges))
    assert first['previewSha256'] != second['previewSha256']


def test_bounded_output_cannot_claim_full_review_when_truncated():
    edges = [edge(f'e{i}', f'relation {i}') for i in range(140)]
    result = corr.analyze(project(edges))
    assert len(result['profiles']) == corr.MAX_PROFILES
    assert result['truncated']
    assert result['summary']['relationshipProfiles'] == 140


def test_excludes_orphan_edges_and_never_contacts_network(monkeypatch):
    import socket
    def blocked(*args, **kwargs):
        raise AssertionError('A cross-source preview made a network call')
    monkeypatch.setattr(socket, 'create_connection', blocked)
    p = project([edge('z', 'hosts', target='not-in-project'), edge('y', 'hosts')])
    result = corr.analyze(p)
    assert len(result['profiles']) == 1
    assert result['summary']['savedAssertionsExamined'] == 1


def test_existing_correlations_response_is_preserved_with_new_enrichment():
    p = project([
        edge('e1', 'controls', provider='Provider A', citation='Doc 1'),
        edge('e2', 'does not control', provider='Provider B', citation='Doc 2'),
    ])
    legacy = evidence_correlation.correlate(p)
    assert legacy['summary']['relationships'] == 2
    assert legacy['groups'][0]['potentialConflict']
    assert legacy['sourceIntelligence']['summary']['potentialClaimTensions'] == 1
    assert legacy['sourceIntelligence']['projectVersion'] == p.version


def test_version_is_at_least_0345():
    assert tuple(map(int, VERSION.split('.'))) >= (0, 34, 5)


def test_local_frontend_exposes_review_menu_and_does_not_call_providers():
    from pathlib import Path
    source = (Path(__file__).parents[1] / 'frontend/src/atlas.js').read_text()
    assert "opsMenu('Correlation'" in source
    assert 'Cross-source profile' in source
    assert 'sourceIntelligence' in source
    assert 'investigation/correlations' in source
    assert 'crossSourceBody.replaceChildren' in source
    assert 'atlasCrossUrl' in source
    new = source[source.index('// Atlas v0.34.5:'):]
    assert 'fetch(' not in new
    assert 'project.edges.push' not in new
    assert 'innerHTML' not in new
