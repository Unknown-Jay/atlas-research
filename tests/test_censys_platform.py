"""v0.34.2.1 offline contract tests: no requests to Censys, no graph writes."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi import HTTPException

from app import censys_platform as c, transform_hub as hub


FP = 'a' * 64
HOST = {'ip': '8.8.8.8', 'service_count': 3,
        'autonomous_system': {'asn': 15169, 'bgp_prefix': '8.8.8.0/24'},
        'dns': {'names': ['dns.google', 'dns.google', '*.example.org', 'example.org',
                          'bad/a.org', 'unrelated.test'],
                'reverse_dns': {'names': ['dns.google']}},
        'services': [
            {'port': 53, 'transport_protocol': 'udp', 'protocol': 'DNS', 'scan_time': '2026-11-01T00:00:00Z'},
            {'port': 443, 'transport_protocol': 'tcp', 'protocol': 'HTTP', 'scan_time': '2026-11-01T01:00:00Z',
             'tls': {'fingerprint_sha256': FP}, 'software': [{'product': 'Web server'}]},
            {'port': 443, 'transport_protocol': 'tcp', 'protocol': 'HTTP'},
            {'port': 65536, 'transport_protocol': 'tcp', 'protocol': 'BAD'},
            {'port': True, 'transport_protocol': 'tcp', 'protocol': 'BAD'},
        ]}
CERT = {'fingerprint_sha256': FP,
        'parsed': {'subject_dn': 'CN=example.org', 'issuer_dn': 'CN=Example CA',
                   'validity_period': {'not_before': '2026-01-01T00:00:00Z',
                                       'not_after': '2026-04-01T00:00:00Z'},
                   'names': ['example.org', '*.example.org', 'a.example.org',
                             'evil name', 'bad_.example.org', 'a.example.org'],
                   'subject': {'common_name': ['example.org']}}}


def _network(monkeypatch, *, resource=None, status=200, body=None, raises=None, kind='host', expected='8.8.8.8', verify_auth=True):
    real = httpx.AsyncClient
    requests = []
    def handler(request):
        requests.append(request)
        assert request.method == 'GET'
        assert request.url.scheme == 'https' and request.url.host == 'api.platform.censys.io'
        assert request.url.path == f'/v3/global/asset/{kind}/{expected}'
        assert not request.url.params
        if verify_auth:
            assert request.headers['Authorization'] == 'Bearer test_censys_token'
            assert request.headers['Accept'] == f'application/vnd.censys.api.v3.{kind}.v1+json'
        if raises:
            raise raises
        if body is not None:
            return httpx.Response(status, content=body)
        return httpx.Response(status, json={'result': {'resource': resource or (HOST if kind == 'host' else CERT)}})
    monkeypatch.setattr(c.httpx, 'AsyncClient', lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return requests


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv('ATLAS_CENSYS_API_TOKEN', 'test_censys_token')
    monkeypatch.delenv('ATLAS_CENSYS_ORGANIZATION_ID', raising=False)
    monkeypatch.delenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', raising=False)
    monkeypatch.delenv('ATLAS_DISABLED_CONNECTORS', raising=False)


@pytest.mark.parametrize('value', ['', 'localhost', '127.0.0.1', '10.0.0.2', '192.168.1.1',
    '169.254.1.1', '100.64.1.1', '::1', 'fc00::1', 'fe80::1', '8.8.8.8/x',
    '8.8.8.8 ', 'http://8.8.8.8', '8.8.8.8\n'])
def test_only_public_addresses(value):
    with pytest.raises(HTTPException) as err:
        c._public_ip(value)
    assert err.value.status_code == 422


@pytest.mark.parametrize('value', ['1.1.1.1', '8.8.8.8', '2001:4860:4860::8888'])
def test_public_addresses(value):
    assert c._public_ip(value) == value


@pytest.mark.parametrize('value', ['', 'a'*63, 'a'*65, 'b'*63+'x', 'sha256:'+'a'*64,
    'a'*64+'\n', 'https://example.org', '0'*63+'z'])
def test_only_exact_sha256(value):
    with pytest.raises(HTTPException) as err:
        c._fingerprint(value)
    assert err.value.status_code == 422


def test_casefold_sha256():
    assert c._fingerprint('A'*64) == FP


@pytest.mark.asyncio
async def test_host_parses_source_attribution_and_bound_review(monkeypatch):
    requests = _network(monkeypatch)
    result = await c.host('8.8.8.8')
    assert len(requests) == 1
    assert result['provider'] == 'Censys Platform v3 host'
    found = result['findings']
    assert any(i['type']=='Dataset' and i['label']=='Censys host observation 8.8.8.8' for i in found)
    assert any(i['type']=='Domain' and i['label']=='dns.google' for i in found)
    assert any(i['type']=='Dataset' and i['label']==FP for i in found)
    assert any(i['type']=='Dataset' and i['label']=='8.8.8.8 TCP/443 HTTP' for i in found)
    assert len([i for i in found if i['label'] == 'dns.google']) == 1
    assert not any(i['label'].startswith('*.') or '/' in i['label'] for i in found if i['type'] == 'Domain')
    assert not any('BAD' in i['label'] for i in found)
    assert all(i['confidence']=='Unverified' and i['sourceUrl'].startswith('https://platform.censys.io/') for i in found)
    assert all(i['citation'] and i['externalId'] for i in found)
    assert 'no live scanning' in result['notice'].lower()


@pytest.mark.asyncio
async def test_certificate_parses_only_actual_names(monkeypatch):
    requests = _network(monkeypatch, kind='certificate', expected=FP)
    result = await c.certificate(FP)
    assert len(requests)==1
    found = result['findings']
    assert found[0]['label'] == FP and 'Example CA' in found[0]['notes']
    assert {i['label'] for i in found if i['type']=='Domain'} == {'example.org', 'a.example.org'}
    assert all(i['confidence']=='Unverified' for i in found)


@pytest.mark.asyncio
@pytest.mark.parametrize('kind,resource,expected', [
    ('host', {'ip':'1.1.1.1'}, '8.8.8.8'),
    ('host', {'ip':None}, '8.8.8.8'),
    ('certificate', {'fingerprint_sha256':'b'*64}, FP),
    ('certificate', {'fingerprint_sha256':None}, FP),
])
async def test_reject_upstream_identity_mismatch(monkeypatch, kind, resource, expected):
    _network(monkeypatch, kind=kind, resource=resource, expected=expected)
    with pytest.raises(HTTPException) as err:
        if kind=='host':
            await c.host(expected)
        else:
            await c.certificate(expected)
    assert err.value.status_code == 502


@pytest.mark.asyncio
@pytest.mark.parametrize('status,expected', [(401,503), (403,403), (429,429),
                                             (500,502), (503,503), (302,502), (402,503), (422,502)])
async def test_status_handling_does_not_expose_credentials(monkeypatch,status,expected):
    _network(monkeypatch,status=status)
    with pytest.raises(HTTPException) as err:
        await c.host('8.8.8.8')
    assert err.value.status_code == expected
    assert 'test_censys_token' not in str(err.value.detail)


@pytest.mark.asyncio
async def test_not_found_is_ambiguous_and_zero_candidates(monkeypatch):
    requests = _network(monkeypatch,status=404)
    response = await c.host('8.8.8.8')
    assert len(requests)==1
    assert response['findings']==[]
    assert 'entitlement' in response['notice']


@pytest.mark.asyncio
@pytest.mark.parametrize('body', [b'invalid json', b'[]', b'{"result":{}}', b'{"result":{"resource":[]}}'])
async def test_reject_bad_json_or_shape(monkeypatch, body):
    _network(monkeypatch, body=body)
    with pytest.raises(HTTPException) as err:
        await c.host('8.8.8.8')
    assert err.value.status_code == 502


@pytest.mark.asyncio
async def test_body_budget(monkeypatch):
    _network(monkeypatch, body=b' '* (c.MAX_RESPONSE_BYTES+1))
    with pytest.raises(HTTPException) as err:
        await c.host('8.8.8.8')
    assert err.value.status_code == 502


@pytest.mark.asyncio
async def test_transport_error_masked(monkeypatch):
    _network(monkeypatch, raises=httpx.ConnectError('sensitive query contains token'))
    with pytest.raises(HTTPException) as err:
        await c.host('8.8.8.8')
    assert 'sensitive' not in str(err.value.detail)


@pytest.mark.asyncio
async def test_org_uuid_passed_by_header_only(monkeypatch):
    org = '12345678-9101-1213-aaaa-bbbbccccdddd'
    monkeypatch.setenv('ATLAS_CENSYS_ORGANIZATION_ID', org)
    requests = _network(monkeypatch)
    await c.host('8.8.8.8')
    assert requests[0].headers['X-Organization-ID'] == org
    assert not requests[0].url.params


@pytest.mark.asyncio
async def test_bad_org_id_rejected_before_call(monkeypatch):
    monkeypatch.setenv('ATLAS_CENSYS_ORGANIZATION_ID','https://evil.example')
    with pytest.raises(HTTPException) as err:
        await c.host('8.8.8.8')
    assert err.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize('token', ['', 'your_token', 'one\ntwo', 'hello token'])
async def test_bad_token_rejected_before_call(monkeypatch, token):
    monkeypatch.setenv('ATLAS_CENSYS_API_TOKEN', token)
    with pytest.raises(HTTPException) as err:
        await c.host('8.8.8.8')
    assert err.value.status_code == 503


def test_results_are_bounded_and_sanitize_names():
    host = {'ip':'8.8.8.8', 'services': [{'port':i,'transport_protocol':'tcp','protocol':'HTTPS',
            'tls': {'fingerprint_sha256':f'{i:064x}'}} for i in range(1,500)],
            'dns':{'names':[f'node{i}.example.com' for i in range(1,60)]}}
    findings = c._host_findings('8.8.8.8',host)
    assert len(findings)<=25
    assert len([r for r in findings if r['relation']=='service indexed on host'])<=c.MAX_SERVICES
    assert len([r for r in findings if r['relation']=='DNS name observed on indexed IP'])<=c.MAX_DNS_NAMES
    assert len([r for r in findings if r['relation']=='TLS certificate fingerprint indexed on host'])<=c.MAX_CERT_REFS
    cert = {'parsed': {'names':[f'a{i}.example.org' for i in range(50)]}}
    assert len(c._certificate_findings(FP,cert))<=1+c.MAX_CERT_NAMES


def test_transform_registry_retains_existing_integrations():
    manifests = hub.ADAPTERS
    assert {'censys_host','censys_certificate','rpki_origin_validation','ct_issuance_context',
            'ripestat','rdap','shodan_internetdb','shodan_host','spiderfoot_completed',
            'virustotal','urlscan','otx'} <= set(manifests)
    for key, entity in [('censys_host','IP Address'),('censys_certificate','Dataset')]:
        manifest = manifests[key].manifest
        assert manifest.cost == 'billable' and manifest.secrets == ('ATLAS_CENSYS_API_TOKEN',)
        assert manifest.input_types == (entity,)
        assert set(manifest.output_types) == {'Domain','Dataset'}
    assert hub.catalog()['execution'] == 'server-installed-only'


@pytest.mark.asyncio
async def test_hub_requires_explicit_consent_and_admin_gate(monkeypatch):
    with pytest.raises(HTTPException) as err:
        await hub.execute('censys_host','IP Address','8.8.8.8',project_id='case',node_id='n1',allow_paid=True)
    assert err.value.status_code == 403  # Administrator disabled billable lookups by default.
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    with pytest.raises(HTTPException) as err:
        await hub.execute('censys_host','IP Address','8.8.8.8',project_id='case',node_id='n1')
    assert err.value.status_code == 422  # Analyst must still confirm this action.
    async def fake(value):
        return {'provider':'Censys', 'subject':value,'findings':c._host_findings(value, HOST)}
    monkeypatch.setattr(c,'host',fake)
    result = await hub.execute('censys_host','IP Address','8.8.8.8',
                               project_id='case',node_id='n1',allow_paid=True)
    assert result['reviewRequired'] is True and result['graphModified'] is False
    assert result['findingCount'] > 0
    assert all(i['confidence']=='Unverified' for i in result['findings'])


@pytest.mark.asyncio
async def test_hub_rejects_wrong_node_type_and_disabled_provider(monkeypatch):
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    with pytest.raises(HTTPException) as err:
        await hub.execute('censys_host','Domain','example.org',project_id='case',node_id='n1',allow_paid=True)
    assert err.value.status_code == 422
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','censys_host')
    with pytest.raises(HTTPException) as err:
        await hub.execute('censys_host','IP Address','8.8.8.8',project_id='case',node_id='n1',allow_paid=True)
    assert err.value.status_code == 403


def test_no_db_or_scanner_or_generic_external_endpoint():
    assert not hasattr(c,'db')
    assert c.API_BASE == 'https://api.platform.censys.io/v3/global/asset/'
    assert c.MAX_RESPONSE_BYTES <= 2_000_000
