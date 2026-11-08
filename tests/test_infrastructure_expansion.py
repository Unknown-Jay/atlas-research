"""v0.34.2 offline tests: no external requests, no graph writes."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi import HTTPException

from app import infrastructure_expansion as ie


def cert(ident=123, names='www.example.org\napi.example.org', cn='www.example.org', **kwargs):
    return {'id': ident, 'name_value': names, 'common_name': cn,
            'issuer_name': 'C=US, O=Example CA', 'not_before': '2024-01-01',
            'not_after': '2024-04-01', 'entry_timestamp': '2024-01-01 09:00:00', **kwargs}


@pytest.mark.parametrize('name', [
    '', 'example', 'example..org', '.example.org', 'example.org/path',
    'x' * 131 + '.org', ' example.org', 'example.org ', '*.example.org',
    'a.-bad.org', 'bad_.example.org', 'example.12', 'exa%mple.org',
    'examp\nle.org', 'https://example.org', 'localhost', '192.168.0.1',
])
def test_rejects_invalid_ct_domain(name):
    with pytest.raises(HTTPException) as e:
        ie._domain(name)
    assert e.value.status_code == 422


def test_domain_case_and_terminal_dot():
    assert ie._domain('WWW.Example.ORG.') == 'www.example.org'


def test_ct_scope_and_provenance():
    data = [
        cert(123, names='www.example.org\napi.example.org\nother.example.net\n*.example.org'),
        cert(124, names='api.example.org\nwww.example.org'),
        cert(125, names='unrelated.org', cn='unrelated.org'),
        cert(123, names='www.example.org'),
    ]
    rows = ie._ct_findings('example.org', data)
    labels = [r['label'] for r in rows]
    assert 'www.example.org' in labels and 'api.example.org' in labels
    assert 'other.example.net' not in labels and '*.example.org' not in labels
    assert len([r for r in rows if r['type'] == 'Dataset']) == 2
    assert len([r for r in rows if r['type'] == 'Domain']) == 2
    assert all(r['confidence'] == 'Unverified' for r in rows)
    assert all(r['sourceUrl'].startswith('https://crt.sh/?id=') for r in rows)
    assert 'unknown' not in rows[0]['citation']


def test_ct_root_and_wildcard_only_certificates():
    data = [cert(1, names='example.org', cn='elsewhere.org'),
            cert(2, names='*.example.org', cn='*.example.org')]
    findings = ie._ct_findings('example.org', data)
    assert len(findings) == 2
    assert all(item['type'] == 'Dataset' for item in findings)


def test_ct_drops_untrusted_cert_ids_and_markup():
    data = [cert(ident='1&inject=1'), cert(ident=8, names='safe.example.org',
                                          issuer_name='<script>alert(1)</script>')]
    rows = ie._ct_findings('example.org', data)
    assert len(rows) == 3
    assert all('script' not in r['notes'].lower() or '<' not in r['notes'] for r in rows)
    assert all('1&inject' not in r['sourceUrl'] for r in rows)


def test_ct_cap_and_determinism():
    rows = [cert(n, names=f'node{n}.example.org') for n in range(1, 150)]
    first = ie._ct_findings('example.org', rows)
    second = ie._ct_findings('example.org', rows)
    assert first == second
    assert len(first) <= 23
    assert len([r for r in first if r['type'] == 'Dataset']) <= 8
    assert len([r for r in first if r['type'] == 'Domain']) <= 15


@pytest.mark.asyncio
async def test_ct_live_adapter_uses_only_fixed_endpoint(monkeypatch):
    seen = []
    async def fake(url, params, *, is_list):
        seen.append((url, params, is_list))
        return [cert()]
    monkeypatch.setattr(ie, '_get_json', fake)
    result = await ie.certificate_issuance('EXAMPLE.ORG')
    assert seen == [(ie.CT_ENDPOINT, {'q': '%.example.org', 'output': 'json'}, True)]
    assert result['findings'] and 'No graph writes' in result['notice']


@pytest.mark.parametrize('ip', [
    '', '127.0.0.1', '10.0.0.1', '192.168.1.1', '169.254.0.1',
    '100.64.1.2', '::1', 'fe80::1', 'ff02::1', '1.2.3.4/24',
    '1.1.1.1?q=1', '1.1.1.1 ', 'not-an-ip',
])
def test_rejects_invalid_or_nonpublic_ip(ip):
    with pytest.raises(HTTPException) as e:
        ie._public_ip(ip)
    assert e.value.status_code == 422


@pytest.mark.parametrize('ip', ['1.1.1.1', '8.8.8.8', '2001:4860:4860::8888'])
def test_accepts_globally_routable_ip(ip):
    assert ie._public_ip(ip) == ip


def test_network_prefix_must_contain_ip():
    assert ie._network_prefix('1.1.1.0/24', '1.1.1.1') == '1.1.1.0/24'
    with pytest.raises(HTTPException) as e:
        ie._network_prefix('9.9.9.0/24', '1.1.1.1')
    assert e.value.status_code == 502


def test_asn_parsing_filters_invalid_and_caps():
    assert ie._asns([13335, 'AS15169', '15169', True, -1, 0, 'ASnotnumber', 65001, 3333]) == [13335, 15169, 65001]


@pytest.mark.asyncio
async def test_rpki_statuses_and_relationship_provenance(monkeypatch):
    calls = []
    async def fake(url, params, *, is_list):
        calls.append((url, params))
        if 'network-info' in url:
            return {'status': 'ok', 'data': {'prefix': '1.1.1.0/24', 'asns': [13335, 15169, 64496]}}
        states = {13335: 'valid', 15169: 'invalid_asn', 64496: 'unknown'}
        asn = int(params['resource'])
        return {'status': 'ok', 'data': {'status': states[asn], 'prefix': '1.1.1.0/24', 'resource': f'AS{asn}'}}
    monkeypatch.setattr(ie, '_get_json', fake)
    result = await ie.rpki_origin('1.1.1.1')
    findings = result['findings']
    assert len(calls) == 4 and len(findings) == 3
    assert all(i['type'] == 'Dataset' and i['confidence'] == 'Unverified' for i in findings)
    assert all(i['relation'] == 'observed route-origin validation for IP' for i in findings)
    assert all('data/rpki-validation' in i['sourceUrl'] for i in findings)
    assert 'does not mean malicious' in findings[2]['notes']
    assert not hasattr(ie, 'db')


@pytest.mark.asyncio
async def test_rpki_no_route_found(monkeypatch):
    async def fake(url, params, *, is_list):
        return {'status': 'ok', 'data': {'prefix': None, 'asns': []}}
    monkeypatch.setattr(ie, '_get_json', fake)
    result = await ie.rpki_origin('1.1.1.1')
    assert result['findings'] == []


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', ['unexpected', None, 'invalid_prefix'])
async def test_rpki_rejects_unsupported_status(monkeypatch, bad):
    async def fake(url, params, *, is_list):
        if 'network-info' in url:
            return {'status': 'ok', 'data': {'prefix': '1.1.1.0/24', 'asns': [13335]}}
        return {'status': 'ok', 'data': {'status': bad}}
    monkeypatch.setattr(ie, '_get_json', fake)
    with pytest.raises(HTTPException) as ex:
        await ie.rpki_origin('1.1.1.1')
    assert ex.value.status_code == 502


@pytest.mark.asyncio
@pytest.mark.parametrize('field,value', [('prefix', '2.2.2.0/24'), ('resource', 'AS555')])
async def test_rpki_rejects_mismatched_response_identity(monkeypatch, field, value):
    async def fake(url, params, *, is_list):
        if 'network-info' in url:
            return {'status': 'ok', 'data': {'prefix': '1.1.1.0/24', 'asns': [13335]}}
        return {'status': 'ok', 'data': {'status': 'valid', field: value}}
    monkeypatch.setattr(ie, '_get_json', fake)
    with pytest.raises(HTTPException) as ex:
        await ie.rpki_origin('1.1.1.1')
    assert ex.value.status_code == 502


@pytest.mark.asyncio
async def test_rpki_rejects_unrelated_network(monkeypatch):
    async def fake(url, params, *, is_list):
        return {'status': 'ok', 'data': {'prefix': '8.8.8.0/24', 'asns': [15169]}}
    monkeypatch.setattr(ie, '_get_json', fake)
    with pytest.raises(HTTPException) as ex:
        await ie.rpki_origin('1.1.1.1')
    assert ex.value.status_code == 502


def _transport(monkeypatch, *, status=200, response=None, body=None, exception=None):
    real = httpx.AsyncClient
    def handler(request):
        assert request.url.host in {'crt.sh', 'stat.ripe.net'}
        if exception:
            raise exception
        if body is not None:
            return httpx.Response(status, content=body)
        return httpx.Response(status, json=response if response is not None else {'status': 'ok', 'data': {}})
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(ie.httpx, 'AsyncClient', lambda **kwargs: real(transport=transport, **kwargs))


@pytest.mark.asyncio
async def test_network_http_json_ok(monkeypatch):
    _transport(monkeypatch, response={'status': 'ok', 'data': {'prefix': '1.1.1.0/24'}})
    data = await ie._get_json(ie.RIPE_ENDPOINT + 'network-info/data.json', {'resource': '1.1.1.1'}, is_list=False)
    assert data['status'] == 'ok'


@pytest.mark.asyncio
@pytest.mark.parametrize('status,expected', [(301, 502), (429, 429), (503, 503), (401, 502)])
async def test_http_status_not_silent(monkeypatch, status, expected):
    _transport(monkeypatch, status=status)
    with pytest.raises(HTTPException) as ex:
        await ie._get_json(ie.CT_ENDPOINT, {'q': '%.example.org'}, is_list=True)
    assert ex.value.status_code == expected


@pytest.mark.asyncio
async def test_http_oversize_response(monkeypatch):
    _transport(monkeypatch, body=b'x' * (ie.MAX_RESPONSE_BYTES + 1))
    with pytest.raises(HTTPException) as ex:
        await ie._get_json(ie.CT_ENDPOINT, {'q': '%.example.org'}, is_list=True)
    assert ex.value.status_code == 502


@pytest.mark.asyncio
async def test_http_bad_json_and_type(monkeypatch):
    _transport(monkeypatch, body=b'<html>Error</html>')
    with pytest.raises(HTTPException):
        await ie._get_json(ie.CT_ENDPOINT, {'q': '%.example.org'}, is_list=True)


@pytest.mark.asyncio
async def test_http_no_implicit_outbound_redirect(monkeypatch):
    _transport(monkeypatch, status=302, body=b'')
    with pytest.raises(HTTPException):
        await ie._get_json(ie.CT_ENDPOINT, {'q': '%.example.org'}, is_list=True)


def test_unapproved_endpoint_rejected():
    import asyncio
    with pytest.raises(ValueError):
        asyncio.run(ie._get_json('http://127.0.0.1/', {}, is_list=False))


def test_transform_registry_manifest_and_normalization():
    from app import transform_hub as hub
    assert {'ripestat', 'rdap', 'shodan_internetdb', 'shodan_host',
            'spiderfoot_completed', 'ct_issuance_context', 'rpki_origin_validation'} <= set(hub.ADAPTERS)
    assert hub.ADAPTERS['ct_issuance_context'].manifest.input_types == ('Domain',)
    assert hub.ADAPTERS['rpki_origin_validation'].manifest.input_types == ('IP Address',)
    for key in ('ct_issuance_context', 'rpki_origin_validation'):
        manifest = hub.ADAPTERS[key].manifest
        assert manifest.secrets == () and manifest.cost == 'public'
        item = {'type': 'Dataset', 'label': 'Observed context', 'relation': 'listed',
                'confidence': 'Unverified', 'sourceUrl': 'https://crt.sh/?id=123'}
        out = hub.normalize_result(manifest, {'findings': [item]}, 'example.org')
        assert out['reviewRequired'] is True and out['graphModified'] is False
        assert out['findings'][0]['confidence'] == 'Unverified'
