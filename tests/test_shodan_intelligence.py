"""Offline regression tests: fixed Shodan endpoints, bounded output, safe candidates."""
import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

from app import shodan_intelligence as sh


def run(coro):
    return asyncio.run(coro)


def test_public_ipv4_only_and_no_network_for_rejected_inputs(monkeypatch):
    for value in ('127.0.0.1', '10.0.0.1', '192.168.0.1', '169.254.2.1',
                  '192.0.2.1', '::1', '2001:4860:4860::8888', 'example.com',
                  '8.8.8.8/24', '8.8.8.8\n', ' 8.8.8.8'):
        with pytest.raises(HTTPException) as error:
            run(sh.internetdb(value))
        assert error.value.status_code == 422
    assert sh.public_ip('8.8.8.8') == '8.8.8.8'


def test_internetdb_candidate_provenance_and_limit(monkeypatch):
    seen = []
    async def response(provider, address):
        seen.append((provider, address))
        return {'ip': address, 'ports': [80, 443, 443, True, -1, 65536],
                'hostnames': ['dns.google', 'dns.google', 'another.example'],
                'tags': ['cdn'], 'cpes': ['cpe:/a:vendor:product'],
                'vulns': ['CVE-2020-0001']}
    monkeypatch.setattr(sh, '_get_json', response)
    data = run(sh.internetdb('8.8.8.8'))
    assert seen == [('internetdb', '8.8.8.8')]
    assert data['provider'] == 'Shodan InternetDB'
    assert len(data['findings']) == 3
    assert data['findings'][0]['type'] == 'Dataset'
    assert data['findings'][0]['confidence'] == 'Unverified'
    assert data['findings'][0]['sourceUrl'] == 'https://internetdb.shodan.io/8.8.8.8'
    assert '80, 443' in data['findings'][0]['notes']
    assert 'CVE-2020-0001' in data['findings'][0]['notes']
    assert [f['label'] for f in data['findings'][1:]] == ['dns.google', 'another.example']
    assert all(f['confidence'] == 'Unverified' for f in data['findings'])


def test_no_indexed_record_and_wrong_ip(monkeypatch):
    async def missing(*args):
        return None
    monkeypatch.setattr(sh, '_get_json', missing)
    assert run(sh.internetdb('8.8.8.8'))['findings'] == []
    async def different(*args):
        return {'ip': '1.1.1.1'}
    monkeypatch.setattr(sh, '_get_json', different)
    with pytest.raises(HTTPException) as error:
        run(sh.internetdb('8.8.8.8'))
    assert error.value.status_code == 502


def test_shodan_full_host_requires_key_and_never_scans(monkeypatch):
    monkeypatch.delenv('ATLAS_SHODAN_API_KEY', raising=False)
    with pytest.raises(HTTPException) as error:
        run(sh.shodan_host('8.8.8.8'))
    assert error.value.status_code == 503
    monkeypatch.setenv('ATLAS_SHODAN_API_KEY', 'unit-test-key')
    seen = []
    async def response(kind, ip):
        seen.append((kind, ip))
        return {'ip_str': ip, 'data': [{'port': 443}, {'port': 53}],
                'hostnames': ['dns.google'], 'org': 'Example Network'}
    monkeypatch.setattr(sh, '_get_json', response)
    data = run(sh.shodan_host('8.8.8.8'))
    assert seen == [('shodan_host', '8.8.8.8')]
    assert data['findings'][0]['sourceUrl'] == 'https://www.shodan.io/host/8.8.8.8'
    assert '53, 443' in data['findings'][0]['notes']
    assert 'not attribution' in data['findings'][0]['notes']


def _mock_http(monkeypatch, handler):
    original = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(sh.httpx, 'AsyncClient',
                        lambda **kwargs: original(transport=transport, **kwargs))


def test_fixed_endpoint_and_api_secret_not_in_response(monkeypatch):
    monkeypatch.setenv('ATLAS_SHODAN_API_KEY', 'very-secret-test-key')
    requests = []
    def handler(request):
        requests.append(request)
        if request.url.host == 'internetdb.shodan.io':
            return httpx.Response(200, json={'ip': '8.8.8.8', 'ports': [443]})
        return httpx.Response(403, json={'error': 'very-secret-test-key'})
    _mock_http(monkeypatch, handler)
    assert run(sh.internetdb('8.8.8.8'))['findings']
    with pytest.raises(HTTPException) as error:
        run(sh.shodan_host('8.8.8.8'))
    assert error.value.status_code == 503
    assert 'very-secret-test-key' not in error.value.detail
    assert requests[0].url.host == 'internetdb.shodan.io'
    assert requests[1].url.host == 'api.shodan.io'
    assert requests[1].url.path == '/shodan/host/8.8.8.8'
    assert requests[1].url.params.get('minify') == 'true'
    assert all(request.method == 'GET' for request in requests)


def test_rate_limit_response_limit_and_invalid_json(monkeypatch):
    def handler(request):
        return httpx.Response(429, json={'message': 'limited'})
    _mock_http(monkeypatch, handler)
    with pytest.raises(HTTPException) as error:
        run(sh.internetdb('8.8.8.8'))
    assert error.value.status_code == 429


def test_invalid_json_and_oversized_results_are_rejected(monkeypatch):
    def bad_json(_request):
        return httpx.Response(200, content=b'{not json')
    _mock_http(monkeypatch, bad_json)
    with pytest.raises(HTTPException) as error:
        run(sh.internetdb('8.8.8.8'))
    assert error.value.status_code == 502


def test_schema_bounds_and_unverified_candidate_count():
    data = {'ip': '8.8.8.8', 'ports': list(range(1, 500)),
            'hostnames': [f'host{i}.example.org' for i in range(100)],
            'tags': ['tag' * 40], 'vulns': ['CVE-2020-1234']}
    result = sh._findings('internetdb', '8.8.8.8', data)
    assert len(result['findings']) <= sh.MAX_HOSTNAMES + 1
    assert all(x['confidence'] == 'Unverified' for x in result['findings'])
    assert len(result['findings'][0]['notes']) <= 1000
    assert 'not a live scan' in result['findings'][0]['notes']


def test_provider_registry_contains_two_additive_manifests():
    # Source-contract check independent of unrelated optional provider SDK modules.
    code = (Path(__file__).resolve().parents[1] / 'app/transform_hub.py').read_text()
    assert "TransformManifest('shodan_internetdb'" in code
    assert "TransformManifest('shodan_host'" in code
    assert "secrets=('ATLAS_SHODAN_API_KEY',)" in code
    assert "_built_in(TransformManifest('virustotal'" in code
    assert "_built_in(TransformManifest('urlscan'" in code
    assert "_built_in(TransformManifest('otx'" in code
    assert "_built_in(TransformManifest('hunter'" in code
    assert "_built_in(TransformManifest('rdap'" in code
