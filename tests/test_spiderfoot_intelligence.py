"""v0.34.1 SpiderFoot OSS local read-only completed scan adapter regression."""
import asyncio
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

from app import spiderfoot_intelligence as sf


def run(coro):
    return asyncio.run(coro)


SCAN_ID = 'abcd1234efgh5678'
IP = '8.8.8.8'


def scan(*, target=IP, status='FINISHED', sid=SCAN_ID, date='2026-11-08 20:00:00'):
    return [sid, 'Test scan', target, '2026-11-08 19:00:00', '2026-11-08 19:10:00',
            date, status, 100, {}]


def event(*, target=IP, event_type='IP_ADDRESS', data='1.1.1.1',
          module='sfp_dnsresolve', false_positive=0):
    return {'data': data, 'event_type': event_type, 'module': module,
            'source_data': IP, 'false_positive': false_positive,
            'last_seen': '2026-11-08 19:15:00', 'scan_name': 'Test scan', 'scan_target': target}


def mock_transport(monkeypatch, handler):
    original = httpx.AsyncClient
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(sf.httpx, 'AsyncClient',
                        lambda **kwargs: original(transport=transport, **kwargs))


def test_unconfigured_fails_without_request(monkeypatch):
    monkeypatch.delenv('ATLAS_SPIDERFOOT_URL', raising=False)
    with pytest.raises(HTTPException) as exc:
        run(sf.completed_scan(IP, 'IP Address'))
    assert exc.value.status_code == 503


@pytest.mark.parametrize('url', [
    'https://evil.example:5001', 'http://169.254.169.254:5001',
    'http://spiderfoot:80', 'http://admin:pass@spiderfoot:5001',
    'http://spiderfoot:5001/scanexportjsonmulti',
    'http://spiderfoot:5001?next=https://evil.example',
    'file:///etc/passwd', 'http://spiderfoot:5001#fragment',
    'http://spiderfoot:5001@evil.example:5001',
])
def test_rejects_server_side_request_forgery(url, monkeypatch):
    monkeypatch.setenv('ATLAS_SPIDERFOOT_URL', url)
    with pytest.raises(HTTPException) as exc:
        run(sf.completed_scan(IP, 'IP Address'))
    assert exc.value.status_code == 503


@pytest.mark.parametrize('value, kind', [
    ('8.8.8.8/path', 'IP Address'), ('not-an-ip', 'IP Address'),
    ('ab\ncd', 'Username'), ('other thing.com', 'Domain'),
    ('justuser', 'Email'), ('https://example.org', 'Website'),
])
def test_rejects_unsupported_or_invalid_targets(value, kind):
    with pytest.raises(HTTPException) as exc:
        sf._target(value, kind)
    assert exc.value.status_code == 422


def test_finished_scan_must_match_entity_and_excludes_running():
    rows = [scan(target='1.1.1.1'), scan(status='RUNNING'),
            scan(status='ABORTED'), scan(status='ERROR-FAILED')]
    assert sf._finished_scan(rows, IP, 'IP Address') is None
    rows.append(scan())
    assert sf._finished_scan(rows, IP, 'IP Address') == SCAN_ID


def test_newest_finished_scan_selection():
    rows = [scan(sid='older001', date='2026-11-07 08:00:00'),
            scan(sid='newer001', date='2026-11-08 20:00:00')]
    assert sf._finished_scan(rows, IP, 'IP Address') == 'newer001'


def test_read_only_fixed_routes_and_output_provenance(monkeypatch):
    monkeypatch.setenv('ATLAS_SPIDERFOOT_URL', 'http://spiderfoot:5001')
    monkeypatch.setenv('ATLAS_SPIDERFOOT_VIEW_URL', 'http://127.0.0.1:5001')
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.path == '/scanlist':
            return httpx.Response(200, json=[scan()])
        if request.url.path == '/scanexportjsonmulti':
            assert request.content == f'ids={SCAN_ID}'.encode()
            return httpx.Response(200, json=[event(event_type='INTERNET_NAME', data='dns.google'),
                                              event(event_type='EMAILADDR', data='ops@example.org')])
        return httpx.Response(404)
    mock_transport(monkeypatch, handler)
    response = run(sf.completed_scan(IP, 'IP Address'))
    assert [r.method for r in calls] == ['GET', 'POST']
    assert [r.url.path for r in calls] == ['/scanlist', '/scanexportjsonmulti']
    assert all(r.url.host == 'spiderfoot' and r.url.port == 5001 for r in calls)
    assert response['provider'] == 'SpiderFoot OSS completed scan'
    assert len(response['findings']) == 2
    assert [r['type'] for r in response['findings']] == ['Domain', 'Email']
    assert all(r['confidence'] == 'Unverified' for r in response['findings'])
    assert all(r['sourceUrl'] == f'http://127.0.0.1:5001/scaninfo?id={SCAN_ID}'
               for r in response['findings'])
    assert 'sfp_dnsresolve' in response['findings'][0]['citation']
    assert 'local time' in response['findings'][0]['citation']
    assert response['findings'][0]['externalId'] != response['findings'][1]['externalId']


def test_no_completed_scan_skips_export(monkeypatch):
    monkeypatch.setenv('ATLAS_SPIDERFOOT_URL', 'http://spiderfoot:5001')
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=[scan(status='RUNNING')])
    mock_transport(monkeypatch, handler)
    result = run(sf.completed_scan(IP, 'IP Address'))
    assert not result['findings']
    assert 'No completed' in result['notice']
    assert len(calls) == 1


def test_foreign_scan_events_false_positives_and_root_filtered():
    exported = [event(target='1.1.1.1'), event(false_positive=True),
                event(false_positive='1'), event(event_type='ROOT'),
                event(event_type='ANYTHING_UNKNOWN'), event(data='not-ip'),
                event(), event()]
    rows = sf._convert_events(exported, scan_id=SCAN_ID, target=IP, entity_type='IP Address')
    assert len(rows) == 1
    assert rows[0]['label'] == '1.1.1.1'


def test_output_type_mapping_and_bounds():
    exported = [event(event_type='INTERNET_NAME', data=f'host{i}.example.org') for i in range(60)]
    rows = sf._convert_events(exported, scan_id=SCAN_ID, target=IP, entity_type='IP Address')
    assert len(rows) == 25
    assert len({r['externalId'] for r in rows}) == 25
    assert all(r['confidence'] == 'Unverified' for r in rows)


def test_export_max_events_rejects_instead_of_truncating():
    with pytest.raises(HTTPException) as exc:
        sf._convert_events([{}] * (sf.MAX_EXPORT_EVENTS + 1), scan_id=SCAN_ID,
                           target=IP, entity_type='IP Address')
    assert exc.value.status_code == 502


@pytest.mark.parametrize('status, body', [
    (302, b'not-json'), (401, b'no'), (429, b'no'),
    (500, b'no'), (200, b'{invalid'), (200, b'{"wrong":"shape"}'),
])
def test_remote_errors_fail_closed(status, body, monkeypatch):
    monkeypatch.setenv('ATLAS_SPIDERFOOT_URL', 'http://spiderfoot:5001')
    mock_transport(monkeypatch, lambda request: httpx.Response(status, content=body))
    with pytest.raises(HTTPException) as exc:
        run(sf.completed_scan(IP, 'IP Address'))
    assert exc.value.status_code in {429, 502, 503}


def test_bounded_http_response(monkeypatch):
    monkeypatch.setenv('ATLAS_SPIDERFOOT_URL', 'http://spiderfoot:5001')
    mock_transport(monkeypatch, lambda request: httpx.Response(200, content=b'[' + b' '*sf.MAX_SCANLIST_BYTES + b']'))
    with pytest.raises(HTTPException) as exc:
        run(sf.completed_scan(IP, 'IP Address'))
    assert exc.value.status_code == 502


def test_catalog_registry_is_additive_and_ui_review_is_required():
    path = Path(__file__).resolve().parents[1] / 'app/transform_hub.py'
    code = path.read_text()
    for marker in ("TransformManifest('spiderfoot_completed'", "secrets=('ATLAS_SPIDERFOOT_URL',)",
                   "TransformManifest('shodan_internetdb'", "TransformManifest('shodan_host'",
                   "TransformManifest('virustotal'", "TransformManifest('urlscan'",
                   "TransformManifest('otx'", "TransformManifest('rdap'",
                   'return normalize_result(manifest, raw, label.strip())'):
        assert marker in code
    assert 'graphModified\': False' in code


def test_compose_keeps_ui_on_loopback_and_has_independent_database_volume():
    yaml = (Path(__file__).resolve().parents[1] / 'compose.spiderfoot.yaml').read_text()
    assert '127.0.0.1:5001:5001' in yaml
    assert 'spiderfoot_data:/var/lib/spiderfoot' in yaml
    assert 'ATLAS_SPIDERFOOT_URL:' in yaml
    assert 'postgres_data' not in yaml
