"""v0.36.5: catalogue discovery and authorized read-only blockchain handoff."""
from pathlib import Path
from app import transform_hub
from app.version import VERSION
from test_transform_hub import ctx  # shared project-scoped auth fixture


def test_catalog_displays_every_registered_transform_without_a_node():
    data = transform_hub.catalog()
    assert tuple(map(int, VERSION.split('.'))) >= (0, 36, 5)
    assert {m['id'] for m in data['transforms']} == set(transform_hub.ADAPTERS)
    categories = {c['id'] for c in data['categories']}
    assert {'blockchain', 'organizations', 'domains', 'infrastructure'} <= categories
    assert all(m['categories'] and set(m['categories']) <= categories for m in data['transforms'])
    for transform_id in ('bitcoin_address_snapshot', 'bitcoin_transaction_detail', 'ethereum_address_snapshot'):
        assert 'blockchain' in next(m['categories'] for m in data['transforms'] if m['id'] == transform_id)
    assert 'secrets' not in repr(data)


def test_hub_frontend_has_catalogue_first_controls():
    root = Path(__file__).resolve().parents[1]
    ui = (root / 'frontend/src/transform_hub.js').read_text()
    assert 'atlasHubCategory' in ui
    assert 'Compatible investigation data points' in ui
    assert 'atlasHubNode' in ui
    assert 'atlasHubAvailable' in ui
    assert 'button.disabled=!spec.available' not in ui
    assert 'hubAttachBlockchainReview' in ui


def test_handoff_requires_saved_dataset_and_never_mutates_graph(ctx):
    # Reuse the existing authenticated transform-hub API test fixture.
    from test_blockchain_review_packet_v0363 import bitcoin_result
    client, _, _, pid = ctx
    graph = client.get('/api/projects/' + pid).json()
    assert graph['id'] == pid
    original_nodes = list(graph['nodes'])
    source = bitcoin_result()
    node = {'id': 'chain-source', 'type': 'Dataset', 'label': source['subject'], 'x': 0, 'y': 0}
    graph['nodes'].append(node)
    put = client.put('/api/projects/' + pid, json={
        'title': graph['title'], 'version': graph['version'],
        'nodes': graph['nodes'], 'edges': graph['edges']})
    assert put.status_code == 200, put.text
    updated = client.get('/api/projects/' + pid).json()
    evidence_id = source['findings'][0]['externalId']
    endpoint = f'/api/projects/{pid}/transforms/blockchain/review-handoff'
    payload = {'transformId': 'bitcoin_address_snapshot', 'nodeId': node['id'],
               'projectVersion': updated['version'], 'result': source,
               'selectedIds': [evidence_id], 'acknowledgedIds': [evidence_id]}
    response = client.post(endpoint, json=payload)
    assert response.status_code == 200, response.text
    handoff = response.json()
    assert handoff['persisted'] is False and handoff['graphModified'] is False
    assert handoff['sourceTrust'] == 'client_submitted_unverified'
    assert handoff['packet']['findings'][0]['confidence'] == 'Unverified'
    after = client.get('/api/projects/' + pid).json()
    assert after['nodes'] == updated['nodes'] and after['edges'] == updated['edges']
    assert after['version'] == updated['version']
    payload['acknowledgedIds'] = []
    assert client.post(endpoint, json=payload).status_code == 422
    payload['acknowledgedIds'] = [evidence_id]
    payload['projectVersion'] = updated['version'] + 1
    assert client.post(endpoint, json=payload).status_code == 409
