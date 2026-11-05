"""v0.28.2 infrastructure source tests: no real network access."""
from pathlib import Path
import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import infrastructure_intel as intel
from app import providers
from app.main import app
from make_frontend import render


@pytest.fixture(autouse=True)
def keys_and_budget(monkeypatch):
    intel._usage.clear()
    monkeypatch.setenv('ATLAS_OTX_API_KEY', 'test-otx-private-key')
    monkeypatch.setenv('ATLAS_ABUSEIPDB_API_KEY', 'test-abuse-private-key')
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS', '')


@pytest.mark.parametrize('provider,raw', [
    ('otx', '127.0.0.1'), ('otx', '10.4.0.1'), ('otx', '::1'),
    ('otx', '192.0.2.3'), ('otx', 'https://example.org'), ('otx', 'example.org/path'),
    ('otx', 'localhost'), ('otx', 'foo.local'), ('otx', 'one two.org'),
    ('abuseipdb', 'example.org'), ('abuseipdb', '169.254.0.1'),
    ('rdap', '8.8.8.8'), ('rdap', 'example.org?q=1'),
])
@pytest.mark.asyncio
async def test_unsafe_input_rejected_without_requests(monkeypatch, provider, raw):
    async def forbid(*a, **k):
        raise AssertionError('Unsafe input reached external provider')
    monkeypatch.setattr(intel, 'provider_json', forbid)
    with pytest.raises(HTTPException) as e:
        await intel.inspect(provider, raw)
    assert e.value.status_code == 422


@pytest.mark.asyncio
async def test_missing_keys_and_disabled_provider_fail_closed(monkeypatch):
    async def forbid(*a, **k):
        raise AssertionError('Disabled provider reached external API')
    monkeypatch.setattr(intel, 'provider_json', forbid)
    monkeypatch.delenv('ATLAS_OTX_API_KEY')
    with pytest.raises(HTTPException) as e:
        await intel.inspect('otx', 'example.org')
    assert e.value.status_code == 503
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS', 'abuseipdb,rdap')
    for provider, subject in [('abuseipdb', '8.8.8.8'), ('rdap', 'example.org')]:
        with pytest.raises(HTTPException) as e:
            await intel.inspect(provider, subject)
        assert e.value.status_code == 403


@pytest.mark.asyncio
async def test_otx_is_evidence_mention_not_actor_attribution(monkeypatch):
    async def fake(provider, url, *, params=None, key=''):
        assert provider == 'otx' and key == 'test-otx-private-key'
        assert url == 'https://otx.alienvault.com/api/v1/indicators/domain/example.org/general'
        assert params is None
        return {'pulse_info': {'count': 12, 'pulses': [
            {'id': '0123456789abcdef01234567', 'name': 'Example malware investigation'},
            {'id': '0123456789abcdef01234567', 'name': 'Duplicate'},
            {'id': 'evil/path', 'name': 'Dangerous ID'}]}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    result = await intel.inspect('otx', 'example.org')
    assert result['metadata']['pulseCount'] == 12
    assert len(result['findings']) == 1
    row = result['findings'][0]
    assert row['type'] == 'Dataset' and row['confidence'] == 'Unverified'
    assert row['sourceUrl'] == 'https://otx.alienvault.com/pulse/0123456789abcdef01234567'
    assert 'not proof' in row['notes'].lower()
    assert 'test-otx-private-key' not in str(result)


@pytest.mark.asyncio
async def test_otx_ipv6_and_no_pulse_does_not_imply_safe(monkeypatch):
    seen = []
    async def fake(provider, url, *, params=None, key=''):
        seen.append(url)
        return {'pulse_info': {'count': 0, 'pulses': []}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    result = await intel.inspect('otx', '2001:4860:4860::8888')
    assert '%3A' in seen[0] and '/IPv6/' in seen[0]
    assert result['metadata']['pulseCount'] == 0
    assert result['findings'] == []
    assert 'not proof' in result['notice']


@pytest.mark.asyncio
async def test_otx_wrong_indicator_rejected(monkeypatch):
    async def fake(*a, **kw):
        return {'indicator': 'wrong.org', 'pulse_info': {'count': 1, 'pulses': []}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    with pytest.raises(HTTPException) as error:
        await intel.inspect('otx', 'example.org')
    assert error.value.status_code == 502


@pytest.mark.asyncio
async def test_ipv6_normalized_response_is_accepted(monkeypatch):
    async def fake(*a, **kw):
        return {'data': {'ipAddress': '2001:4860:4860:0:0:0:0:8888',
                         'abuseConfidenceScore': 0, 'totalReports': 0}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    out = await intel.inspect('abuseipdb', '2001:4860:4860::8888')
    assert out['metadata']['totalReports'] == 0
    assert out['metadata']['abuseConfidenceScore'] == 0


@pytest.mark.asyncio
async def test_abuseipdb_score_is_context_not_an_identity(monkeypatch):
    async def fake(provider, url, *, params=None, key=''):
        assert provider == 'abuseipdb' and key == 'test-abuse-private-key'
        assert url == intel.ABUSE_CHECK
        assert params == {'ipAddress': '8.8.8.8', 'maxAgeInDays': '90'}
        return {'data': {'ipAddress': '8.8.8.8', 'abuseConfidenceScore': 25,
                         'totalReports': 6, 'lastReportedAt': '2026-11-01T08:00:00Z',
                         'isp': 'Example Network Company', 'countryCode': 'US',
                         'usageType': 'Data Center/Web Hosting/Transit'}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    data = await intel.inspect('abuseipdb', '8.8.8.8')
    assert data['metadata']['abuseConfidenceScore'] == 25
    assert data['metadata']['totalReports'] == 6
    assert data['metadata']['maxAgeInDays'] == 90
    assert len(data['findings']) == 1
    assert data['findings'][0]['type'] == 'Organization'
    assert data['findings'][0]['confidence'] == 'Unverified'
    assert 'not attribution' in data['findings'][0]['relation']
    assert 'test-abuse-private-key' not in str(data)


@pytest.mark.asyncio
async def test_abuseipdb_mismatch_rejected(monkeypatch):
    async def fake(*a, **k):
        return {'data': {'ipAddress': '1.1.1.1', 'abuseConfidenceScore': 50}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    with pytest.raises(HTTPException) as e:
        await intel.inspect('abuseipdb', '8.8.8.8')
    assert e.value.status_code == 502


@pytest.mark.asyncio
async def test_rdap_metadata_and_no_private_contacts(monkeypatch):
    async def fake_fetch(url, **kw):
        if url == providers.IANA:
            return {'services': [[['com'], ['https://rdap.example-registry.com/rdap/']]]}
        assert url == 'https://rdap.example-registry.com/rdap/domain/example.com'
        return {'events': [
            {'eventAction': 'registration', 'eventDate': '2005-01-01T10:00:00Z'},
            {'eventAction': 'expiration', 'eventDate': '2027-01-01T10:00:00Z'}],
            'status': ['active', 'client transfer prohibited'],
            'nameservers': [{'ldhName': 'ns1.example.com'}],
            'entities': [{'roles': ['registrant'], 'vcardArray': ['vcard', [['email', {}, 'text', 'private@example.com']]]}]}
    monkeypatch.setattr(providers, 'fetch_json', fake_fetch)
    data = await intel.inspect('rdap', 'example.com')
    assert data['provider'] == 'RDAP'
    assert data['metadata']['registeredAt'].startswith('2005-01-01')
    assert data['metadata']['expiresAt'].startswith('2027-01-01')
    assert data['metadata']['rdapStatus'] == ['active', 'client transfer prohibited']
    assert 'private@example.com' not in str(data)
    assert data['findings'][0]['label'] == 'ns1.example.com'


@pytest.mark.asyncio
async def test_provider_transport_is_bounded_and_credentials_in_headers_only(monkeypatch):
    original = httpx.AsyncClient
    seen = []
    def mocked(*args, **kwargs):
        assert kwargs['trust_env'] is False
        assert kwargs['follow_redirects'] is False
        assert kwargs['headers']['Key'] == 'secret-not-in-url'
        def request(req):
            seen.append(str(req.url))
            return httpx.Response(200, headers={'content-type': 'application/json'},
                                  json={'data': {'ipAddress': '8.8.8.8'}})
        return original(*args, transport=httpx.MockTransport(request), **kwargs)
    monkeypatch.setattr(intel.httpx, 'AsyncClient', mocked)
    data = await intel.provider_json('abuseipdb', intel.ABUSE_CHECK, key='secret-not-in-url',
                                     params={'ipAddress': '8.8.8.8'})
    assert data['data']['ipAddress'] == '8.8.8.8'
    assert seen == ['https://api.abuseipdb.com/api/v2/check?ipAddress=8.8.8.8']
    assert 'secret' not in seen[0]
    with pytest.raises(HTTPException):
        await intel.provider_json('abuseipdb', 'http://127.0.0.1:8000/api/v2/check', key='abc')


@pytest.mark.asyncio
async def test_budget_is_local_conservative_and_bounded(monkeypatch):
    async def fake(*a, **k):
        return {'pulse_info': {'count': 0, 'pulses': []}}
    monkeypatch.setattr(intel, 'provider_json', fake)
    monkeypatch.setitem(intel.BUDGETS, 'otx', (1, 3600))
    await intel.inspect('otx', 'example.org')
    with pytest.raises(HTTPException) as e:
        await intel.inspect('otx', 'example.org')
    assert e.value.status_code == 429


def test_authenticated_api_and_catalog(monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', 'atlas-infrastructure-test-token-123456789')
    async def fake(provider, raw):
        return {'provider': provider, 'subject': raw, 'findings': [], 'status': 'not_found'}
    monkeypatch.setattr(intel, 'inspect', fake)
    headers = {'Authorization': 'Bearer atlas-infrastructure-test-token-123456789'}
    with TestClient(app) as client:
        assert client.post('/api/transforms/infrastructure', json={'provider': 'otx', 'value': '8.8.8.8'}).status_code == 401
        ok = client.post('/api/transforms/infrastructure', json={'provider': 'otx', 'value': '8.8.8.8'}, headers=headers)
        assert ok.status_code == 200
        assert ok.json()['status'] == 'not_found'
        catalog = client.get('/api/connectors', headers=headers).json()['connectors']
        assert {r['id'] for r in catalog} >= {'otx', 'abuseipdb', 'rdap'}
        assert all(item['configured'] for item in catalog if item['id'] in {'otx', 'abuseipdb'})
        assert not any('test-abuse-private-key' in str(item) for item in catalog)


def test_frontend_version_and_source_consistency():
    root = Path(__file__).resolve().parents[1]
    html = render()
    assert html == (root / 'app/static/index.html').read_text()
    for marker in ('v0.28.2', 'AlienVault OTX', 'AbuseIPDB', '/api/transforms/infrastructure',
                   'AbuseIPDB community confidence score', 'enrich abuseipdb'):
        assert marker in html
