"""Offline v0.34.4 provider contracts. No external network / paid API calls."""
import asyncio
import importlib.util
import json
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('atlas_corporate_compliance',
                                             ROOT / 'app/corporate_compliance.py')
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)
ORIGINAL_CLIENT = httpx.AsyncClient


def go(awaitable):
    return asyncio.run(awaitable)


def fake_transport(monkeypatch, handler):
    """All requests remain within an in-memory httpx MockTransport."""
    transport = httpx.MockTransport(handler)

    def client(*args, **kwargs):
        assert kwargs.get('trust_env') is False
        assert kwargs.get('follow_redirects') is False
        assert kwargs.get('timeout') is not None
        return ORIGINAL_CLIENT(*args, transport=transport, **kwargs)

    monkeypatch.setattr(cc.httpx, 'AsyncClient', client)


def oc_payload(rows):
    return {'results': {'companies': [{'company': r} for r in rows]}}


def os_payload(rows):
    return {'responses': {'company': {'status': 200, 'results': rows}}}


@pytest.mark.parametrize('bad', ['', ' ', 'http://example.com', 'Open\nCorp', 'O\x00C',
                                 'X' * 131, '<script>', '42', ' Acme', 'Acme '])
def test_disallowed_organization_labels(bad):
    with pytest.raises(HTTPException) as e:
        cc._name(bad)
    assert e.value.status_code == 422


def test_open_corporates_search_metadata_provenance_and_headers(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENCORPORATES_API_TOKEN', 'not-a-real-key')
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == 'GET'
        assert str(request.url).startswith(cc._OC)
        assert request.headers['x-api-token'] == 'not-a-real-key'
        assert 'not-a-real-key' not in str(request.url)
        assert request.url.params['q'] == 'Example International Ltd'
        assert request.url.params['per_page'] == '8'
        return httpx.Response(200, json=oc_payload([
            {'name': 'Example International Ltd', 'jurisdiction_code': 'gb',
             'company_number': '00102498', 'current_status': 'Active',
             'incorporation_date': '1999-01-01'},
            {'name': 'Example International Ltd', 'jurisdiction_code': 'gb',
             'company_number': '00102498'},  # duplicate by registry identifier
            {'name': 'Example International Limited', 'jurisdiction_code': 'us_de',
             'company_number': '123456'},
            {'name': 'Bad', 'jurisdiction_code': 'bad!', 'company_number': '123'},
        ]))

    fake_transport(monkeypatch, handler)
    result = go(cc.opencorporates_company_search('Example International Ltd'))
    assert len(requests) == 1
    assert result['subject'] == 'Example International Ltd'
    assert result['status'] == 'found'
    assert len(result['findings']) == 2
    one = result['findings'][0]
    assert one['label'] == 'Example International Ltd'
    assert one['type'] == 'Organization'
    assert one['externalId'] == 'oc:gb:00102498'
    assert one['sourceUrl'] == 'https://opencorporates.com/companies/gb/00102498'
    assert 'Active' in one['notes'] and '1999-01-01' in one['notes']
    assert one['confidence'] == 'Unverified'
    assert 'not-a-real-key' not in str(result)
    assert 'ownership' in result['notice']


def test_open_corporates_does_not_trust_provider_supplied_url(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENCORPORATES_API_TOKEN', 'private')
    fake_transport(monkeypatch, lambda r: httpx.Response(200, json=oc_payload([
        {'name': 'ACME LLC', 'jurisdiction_code': 'us_de',
         'company_number': '80/../../secret', 'opencorporates_url': 'http://127.0.0.1/'},
        {'name': 'ACME PLC', 'jurisdiction_code': 'gb',
         'company_number': '12345', 'opencorporates_url': 'http://127.0.0.1/'},
    ])))
    result = go(cc.opencorporates_company_search('ACME'))
    assert len(result['findings']) == 1
    assert result['findings'][0]['sourceUrl'].startswith('https://opencorporates.com/')


def test_open_corporates_no_results(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENCORPORATES_API_TOKEN', 'private')
    fake_transport(monkeypatch, lambda r: httpx.Response(200, json=oc_payload([])))
    result = go(cc.opencorporates_company_search('Nonexistent Entity'))
    assert result['status'] == 'no_results'
    assert result['findings'] == []


def test_open_sanctions_screen_uses_company_schema_and_sanctions_topic(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENSANCTIONS_API_KEY', 'private-key')
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == 'POST'
        assert str(request.url).startswith(cc._OS)
        assert request.headers['authorization'] == 'ApiKey private-key'
        assert 'private-key' not in str(request.url)
        assert request.url.params.get('topics') == 'sanction'
        assert request.url.params.get('limit') == '5'
        assert json.loads(request.content) == {
            'queries': {'company': {'schema': 'Company',
                                    'properties': {'name': ['Example PLC']}}}}
        return httpx.Response(200, json=os_payload([
            {'id': 'NK-test000001', 'caption': 'Example PLC', 'schema': 'Company',
             'score': .91, 'match': True, 'properties': {'topics': ['sanction']},
             'datasets': ['us_ofac_sdn']},
            {'id': 'NK-person00001', 'caption': 'Person', 'schema': 'Person',
             'score': .92},
            {'id': 'NK-test000001', 'caption': 'Repeat', 'schema': 'Company',
             'score': .99},
            {'id': '../../secrets', 'caption': 'Bad', 'schema': 'Company',
             'score': .9},
        ]))

    fake_transport(monkeypatch, handler)
    result = go(cc.opensanctions_company_screen('Example PLC'))
    assert len(calls) == 1
    assert result['status'] == 'found'
    assert len(result['findings']) == 1
    f = result['findings'][0]
    assert f['type'] == 'Dataset'  # do not automatically create sanction-target organizations
    assert f['confidence'] == 'Unverified'
    assert f['sourceUrl'] == 'https://www.opensanctions.org/entities/NK-test000001/'
    assert '0.910' in f['citation']
    assert 'provider match flag: True' in f['notes']
    assert 'not an identification' in f['notes']
    assert 'private-key' not in str(result)
    assert 'not sanctions clearance' in result['notice']


def test_sanctions_not_a_compliance_clearance(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENSANCTIONS_API_KEY', 'private-key')
    fake_transport(monkeypatch, lambda r: httpx.Response(200, json=os_payload([])))
    result = go(cc.opensanctions_company_screen('Fictional Corp'))
    assert result['status'] == 'no_results'
    assert 'not sanctions clearance' in result['notice']


@pytest.mark.parametrize('env,method', [
    ('ATLAS_OPENCORPORATES_API_TOKEN', 'opencorporates_company_search'),
    ('ATLAS_OPENSANCTIONS_API_KEY', 'opensanctions_company_screen')])
def test_missing_credentials_fail_without_network(monkeypatch, env, method):
    monkeypatch.delenv(env, raising=False)
    def forbid_request(*args, **kwargs):
        raise AssertionError('Network unexpectedly reached')
    monkeypatch.setattr(cc, '_request_json', forbid_request)
    with pytest.raises(HTTPException) as e:
        go(getattr(cc, method)('Example PLC'))
    assert e.value.status_code == 503


@pytest.mark.parametrize('status,expected', [(401,503),(403,503),(429,429),(302,502),(500,502)])
def test_provider_http_errors_redacted(monkeypatch, status, expected):
    fake_transport(monkeypatch, lambda r: httpx.Response(status, text='secret body do not show'))
    with pytest.raises(HTTPException) as e:
        go(cc._request_json('GET', cc._OC, headers={'X-API-TOKEN': 'my-secret'}))
    assert e.value.status_code == expected
    assert 'secret' not in str(e.value.detail)


@pytest.mark.parametrize('body', [b'{', b'[1,2]', b'"string"', b' ' * 600_001])
def test_bounded_json_and_malformed_payload_rejected(monkeypatch, body):
    fake_transport(monkeypatch, lambda r: httpx.Response(200, content=body))
    with pytest.raises(HTTPException) as e:
        go(cc._request_json('GET', cc._OC, headers={}))
    assert e.value.status_code == 502


def test_invalid_provider_response_shapes_rejected(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENSANCTIONS_API_KEY', 'private')
    fake_transport(monkeypatch, lambda r: httpx.Response(200, json={'not': 'a match result'}))
    with pytest.raises(HTTPException) as e:
        go(cc.opensanctions_company_screen('Example PLC'))
    assert e.value.status_code == 502


def test_static_routes_and_transform_hub_review_contract():
    source = (ROOT / 'app/transform_hub.py').read_text()
    assert "('gleif', 'GLEIF legal entities'" in source
    for transform in ('opencorporates_company_search', 'opensanctions_company_screen'):
        assert "TransformManifest('" + transform + "'" in source
    assert 'provider_usage.reserve(manifest.provider)' in source
    assert 'if manifest.cost == \'billable\' and not allow_paid' in source
    assert "'graphModified': False" in source
    assert 'return normalize_result(manifest, raw, label.strip())' in source
    assert "('Organization',)" in source


def test_does_not_allow_unsupported_http_routes():
    with pytest.raises(ValueError):
        go(cc._request_json('GET', 'https://127.0.0.1/admin', headers={}))


def test_designation_history_validates_record_and_preserves_reported_dates(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENSANCTIONS_API_KEY', 'private-key')
    candidate = 'NK-test000001'
    calls = []

    def handler(request):
        calls.append(request)
        assert request.method == 'GET'
        assert request.url.path == f'/entities/{candidate}'
        assert request.url.params['nested'] == 'true'
        assert request.headers['authorization'] == 'ApiKey private-key'
        return httpx.Response(200, json={
            'id': candidate, 'schema': 'Company', 'properties': {'sanctions': [
                {'id': 'ofac-test000001', 'schema': 'Sanction', 'datasets': ['us_ofac_sdn'],
                 'properties': {'entity': [candidate], 'authority': ['Example authority'],
                                'authorityId': ['ref-123'], 'program': ['Example program'],
                                'country': ['us'], 'listingDate': ['2020-01-01'],
                                'startDate': ['2020-02-01'], 'endDate': ['2021-01-01'],
                                'modifiedAt': ['2020-06-01']}},
                {'id': 'ofac-test000002', 'schema': 'Sanction',
                 'properties': {'entity': ['NK-other00001']}},
            ]}})

    fake_transport(monkeypatch, handler)
    result = go(cc.opensanctions_designation_history(f'OpenSanctions candidate {candidate}'))
    assert len(calls) == 1
    assert len(result['findings']) == 1
    row = result['findings'][0]
    assert row['confidence'] == 'Unverified'
    assert row['sourceUrl'] == f'https://www.opensanctions.org/entities/{candidate}/'
    assert all(value in row['citation'] for value in ('ofac-test000001', 'us_ofac_sdn', candidate))
    assert all(value in row['notes'] for value in ('Example authority', 'jurisdiction: us',
               'Example program', 'ref-123', '2020-01-01', '2020-02-01', '2021-01-01', '2020-06-01'))


@pytest.mark.parametrize('record_id', ['NK-test000001', 'NK-other00001'])
def test_designation_history_handles_missing_or_mismatched_record(monkeypatch, record_id):
    monkeypatch.setenv('ATLAS_OPENSANCTIONS_API_KEY', 'private-key')
    fake_transport(monkeypatch, lambda _: httpx.Response(200, json={
        'id': record_id, 'schema': 'Company', 'properties': {}}))
    label = 'OpenSanctions candidate NK-test000001'
    if record_id == 'NK-test000001':
        result = go(cc.opensanctions_designation_history(label))
        assert result['findings'] == []
        assert 'does not establish clearance' in result['notice']
    else:
        with pytest.raises(HTTPException) as exc:
            go(cc.opensanctions_designation_history(label))
        assert exc.value.status_code == 502
