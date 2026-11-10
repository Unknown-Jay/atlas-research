"""Server-owned, provider-aware applicability snapshots for v0.36.6."""
from app import transform_hub as hub
from test_transform_hub import ctx


def test_nonmatching_dataset_not_counted_as_bitcoin_address():
    manifest = hub.ADAPTERS['bitcoin_address_snapshot'].manifest
    assert hub.applicability(manifest, 'Dataset', 'Quarterly sales figures')[0] == 'invalid'
    assert hub.applicability(manifest, 'Organization', 'BTC 123')[0] == 'invalid'


def test_format_checks_prevent_false_positive_nodes():
    domain = hub.ADAPTERS['rdap'].manifest
    assert hub.applicability(domain, 'Domain', 'https://example.com/path')[0] == 'invalid'
    assert hub.applicability(domain, 'Domain', 'example.com')[0] == 'ready'
    ip = hub.ADAPTERS['shodan_host'].manifest
    assert hub.applicability(ip, 'IP Address', '127.0.0.1')[0] == 'invalid'
    assert hub.applicability(ip, 'IP Address', '8.8.8.8')[0] == 'ready'
    cert = hub.ADAPTERS['censys_certificate'].manifest
    assert hub.applicability(cert, 'Dataset', 'A document about certificates')[0] == 'invalid'
    place = hub.ADAPTERS['ucdp_ged_country_events'].manifest
    assert hub.applicability(place, 'Place', 'Not a standardized country')[0] == 'needs_review'


def test_snapshot_keeps_every_transform_and_provider_readiness(ctx):
    client, _, monkeypatch, pid = ctx
    before = client.get('/api/projects/' + pid).json()
    data = client.get(f'/api/projects/{pid}/transforms/hub/applicability')
    assert data.status_code == 200, data.text
    body = data.json()
    assert body['projectVersion'] == before['version']
    assert set(body['transforms']) == set(hub.ADAPTERS)
    assert body['transforms']['gleif']['readyCount'] == 1
    assert body['transforms']['rdap']['readyCount'] == 1
    assert body['transforms']['bitcoin_address_snapshot']['readyCount'] == 0
    assert body['transforms']['virustotal']['runnableCount'] == 0
    assert 'API_KEY' not in data.text
    assert client.get('/api/projects/no-such-case/transforms/hub/applicability').status_code == 404
    assert client.get('/api/projects/' + pid).json() == before


def test_catalogue_fetches_server_snapshot_not_type_only_matches():
    from pathlib import Path
    source = (Path(__file__).resolve().parents[1] / 'frontend/src/transform_hub.js').read_text()
    assert '/transforms/hub/applicability' in source
    assert 'function hubEligible(spec)' in source
    assert 'const data=hubEligible(spec)' in source
    assert 'data.readyNodes' in source
    assert 'data.reviewNodes' in source
    assert 'eligibility.reviewNodes' in source
    assert 'spec.inputTypes.includes(n.type)' not in source
    assert 'reviewCount' in source and 'runnableCount' in source


def test_invalid_inputs_blocked_before_provider_use(ctx):
    client, _, _, pid = ctx
    graph = client.get('/api/projects/' + pid).json()
    graph['nodes'].append({'id':'bad-domain', 'type':'Domain', 'label':'https://example.org/path'})
    saved = client.put('/api/projects/' + pid, json={
        'title':graph['title'], 'version':graph['version'],
        'nodes':graph['nodes'], 'edges':graph['edges']})
    assert saved.status_code == 200, saved.text
    response = client.post(f'/api/projects/{pid}/transforms/hub/execute', json={
        'transformId':'rdap','nodeId':'bad-domain','projectVersion':saved.json()['version']})
    assert response.status_code == 422, response.text
