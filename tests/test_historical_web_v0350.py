"""v0.35.0: offline historical-web index security and provenance regression tests."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import types
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

from app import historical_web_intelligence as h

ROOT = Path(__file__).resolve().parents[1]


def go(task):
    return asyncio.run(task)


@pytest.mark.parametrize('value,entity,wanted', [
    ('example.org', 'Domain', 'https://example.org/'),
    ('www.example.org', 'Domain', 'https://www.example.org/'),
    ('https://example.org/a/b', 'Website', 'https://example.org/a/b'),
    ('http://Example.org', 'Website', 'http://example.org/'),
    ('https://example.org/a', 'Website', 'https://example.org/a'),
])
def test_valid_targets(value, entity, wanted):
    assert h.target(value, entity) == wanted


@pytest.mark.parametrize('value,entity', [
    ('localhost', 'Domain'), ('internal.local', 'Domain'), ('host.internal', 'Domain'),
    ('example.test', 'Domain'), ('example.invalid', 'Domain'),
    ('127.0.0.1', 'Domain'), ('1.2.3.4', 'Domain'),
    ('169.254.169.254', 'Domain'), ('example.org/path', 'Domain'),
    ('https://example.org', 'Domain'), ('example.org?token=secret', 'Domain'),
    ('https://127.0.0.1/', 'Website'), ('https://169.254.169.254/', 'Website'),
    ('http://host.local', 'Website'), ('file:///etc/passwd', 'Website'),
    ('http://user:secret@example.org/', 'Website'),
    ('https://example.org/path?apikey=secret', 'Website'),
    ('https://example.org/#token', 'Website'),
    ('https://example.org:8080/', 'Website'),
    ('https://example.org:443/', 'Website'),
    ('https://example.org\\@evil.com/', 'Website'),
    ('https://example.org/\npath', 'Website'),
    ('example.org', 'Document'),
])
def test_invalid_targets(value, entity):
    with pytest.raises(HTTPException) as exc:
        h.target(value, entity)
    assert exc.value.status_code == 422


def test_archive_record_original_must_match_exact_target():
    assert h._same_target('http://example.org/a/', 'https://example.org/a')
    for other in ('https://other.org/a', 'https://www.example.org/a',
                  'https://example.org/b', 'https://example.org/a?token=1',
                  'https://user:pw@example.org/a', 'file:///example.org/a'):
        assert not h._same_target(other, 'https://example.org/a')


def cdx(*records):
    keys = ['timestamp', 'original', 'statuscode', 'mimetype', 'digest']
    return json.dumps([keys, *[[r[k] for k in keys] for r in records]])


def record(ts='20240102030405', url='https://example.org/',
           status='200', mime='text/html', digest='SAMEFINGERPRINT'):
    return dict(timestamp=ts, original=url, statuscode=status, mimetype=mime, digest=digest)


def mock_archive(monkeypatch, result):
    calls = []
    async def fake(url, *, params=None):
        calls.append((url, params))
        return result
    monkeypatch.setattr(h, '_get', fake)
    return calls


def test_wayback_provenance_and_chronological_change_hints(monkeypatch):
    calls = mock_archive(monkeypatch, cdx(
        record('20240502000000', digest='ANOTHERFINGERPRINT'),
        record('20240302000000', digest='SAMEFINGERPRINT'),
        record('20240402000000', digest='SAMEFINGERPRINT')))
    result = go(h.wayback('example.org', 'Domain'))
    assert result['provider'] == 'Internet Archive Wayback Machine'
    assert result['status'] == 'found'
    assert len(result['findings']) == 3
    assert calls[0][0] == h._WAYBACK
    assert calls[0][1]['matchType'] == 'exact'
    assert calls[0][1]['limit'].startswith('-')
    assert all(f['confidence'] == 'Unverified' for f in result['findings'])
    assert all(f['type'] == 'Website' for f in result['findings'])
    assert all(f['sourceUrl'].startswith('https://web.archive.org/web/') for f in result['findings'])
    assert 'Same provider digest' in result['findings'][1]['notes']
    assert 'Different provider digest' in result['findings'][2]['notes']
    assert 'not Atlas evidence hashes' in result['notice']
    assert '2024-03-02' in result['findings'][0]['citation']


def test_wayback_rejects_injected_urls_and_non_success(monkeypatch):
    mock_archive(monkeypatch, cdx(
        record(url='https://evil.example/'),
        record('20240103030405', status='404'),
        record('20240104030405', mime='image/png'),
        record('20240105030405', url='https://example.org/?secret=1'),
        record('20240106030405', url='http://example.org/', digest='VALID1234')))
    r = go(h.wayback('example.org', 'Domain'))
    assert len(r['findings']) == 1
    assert r['findings'][0]['sourceUrl'] == 'https://web.archive.org/web/20240106030405/http://example.org/'


def test_wayback_rejects_bad_provider_shape(monkeypatch):
    for content in ('not-json', '{}', '[{"timestamp":"bad"}]',
                    '[[],["weird"]]'):
        mock_archive(monkeypatch, content)
        with pytest.raises(HTTPException) as exc:
            go(h.wayback('example.org', 'Domain'))
        assert exc.value.status_code == 502


def test_wayback_missing_is_not_negative_evidence(monkeypatch):
    mock_archive(monkeypatch, None)
    result = go(h.wayback('example.org', 'Domain'))
    assert result['status'] == 'no_results'
    assert 'do not prove' in result['notice']


def test_wayback_limits_record_count(monkeypatch):
    rows = [record(f'2024{(i//28)+1:02d}{(i%28)+1:02d}000000',digest=f'FINGERPRINT{i:03}')
            for i in range(32)]
    mock_archive(monkeypatch, cdx(*rows))
    result = go(h.wayback('example.org', 'Domain'))
    assert len(result['findings']) == h._RESULTS_MAX


def collections():
    return json.dumps([{'id': 'CC-MAIN-2025-09', 'cdx-api': 'https://evil.example/xxx'},
                       {'id': 'CC-MAIN-2026-10', 'cdx-api': 'http://evil.local'},
                       {'id': 'untrusted-collection/path'}])


def ccrow(ts='20260304050607', url='https://example.org/', status='200', mime='text/html'):
    return dict(timestamp=ts,url=url,status=status,mime=mime,digest='ABCDEF123456',filename='crawl-data/xxx')


def test_commoncrawl_latest_index_and_fixed_endpoint(monkeypatch):
    calls=[]
    async def fake(url, *, params=None):
        calls.append((url,params))
        return collections() if url==h._COLLECTIONS else json.dumps(ccrow())+'\n'
    monkeypatch.setattr(h,'_get',fake)
    result=go(h.common_crawl('example.org','Domain'))
    assert len(calls)==2
    assert calls[0][0] == h._COLLECTIONS
    assert calls[1][0]=='https://index.commoncrawl.org/CC-MAIN-2026-10-index'
    assert len(result['findings'])==1
    row = result['findings'][0]
    assert row['type']=='Dataset' and row['confidence']=='Unverified'
    assert 'CC-MAIN-2026-10' in row['citation']
    assert 'not an archived-page playback URL' in row['notes']
    assert 'Two public index requests' in result['notice']
    assert row['sourceUrl'].startswith('https://index.commoncrawl.org/CC-MAIN-2026-10-index?')
    assert 'evil.local' not in str(result)


def test_commoncrawl_excludes_mismatched_records(monkeypatch):
    rows=[ccrow(url='http://localhost/'),ccrow(url='https://example.org/other'),
          ccrow(status='301'),ccrow(mime='image/png'),ccrow('20260304050607')]
    async def fake(url, *, params=None):
        return collections() if url == h._COLLECTIONS else '\n'.join(map(json.dumps,rows))
    monkeypatch.setattr(h,'_get',fake)
    result=go(h.common_crawl('example.org','Domain'))
    assert len(result['findings'])==1


def test_commoncrawl_collections_and_jsonl_schema_errors(monkeypatch):
    async def bad_collection(url, *, params=None):
        return '{}' if url==h._COLLECTIONS else '{}'
    monkeypatch.setattr(h,'_get',bad_collection)
    with pytest.raises(HTTPException) as exc:
        go(h.common_crawl('example.org','Domain'))
    assert exc.value.status_code==502
    async def missing(url, *, params=None):
        return '[]' if url==h._COLLECTIONS else None
    monkeypatch.setattr(h,'_get',missing)
    with pytest.raises(HTTPException) as exc:
        go(h.common_crawl('example.org','Domain'))
    assert exc.value.status_code==503
    async def bad_line(url, *, params=None):
        return collections() if url==h._COLLECTIONS else '{broken json'
    monkeypatch.setattr(h,'_get',bad_line)
    with pytest.raises(HTTPException) as exc:
        go(h.common_crawl('example.org','Domain'))
    assert exc.value.status_code==502


def test_request_allowlist_refuses_arbitrary_urls():
    for evil in ('https://evil.example.org/',
                 'https://index.commoncrawl.org/CC-MAIN-2026-10-index/../../evil',
                 'http://index.commoncrawl.org/CC-MAIN-2026-10-index',
                 'https://web.archive.org/web/20260304050607/https://localhost/'):
        with pytest.raises(ValueError):
            go(h._get(evil))


def test_network_bounds_and_redirect_rejection(monkeypatch):
    seen=[]
    real_client=httpx.AsyncClient
    def make_client(*args,**kwargs):
        seen.append(kwargs)
        def mock(req):
            if req.url.host == 'web.archive.org':
                return httpx.Response(302,headers={'Location':'https://localhost/private'})
            return httpx.Response(200,text='x' * (h._BODY_MAX+1))
        return real_client(*args,**kwargs,transport=httpx.MockTransport(mock))
    monkeypatch.setattr(h.httpx,'AsyncClient',make_client)
    with pytest.raises(HTTPException) as exc:
        go(h._get(h._WAYBACK))
    assert exc.value.status_code==502
    with pytest.raises(HTTPException) as exc:
        go(h._get(h._COLLECTIONS))
    assert exc.value.status_code==502
    assert all(c['follow_redirects'] is False and c['trust_env'] is False for c in seen)


def test_archive_rate_limit_and_missing_record(monkeypatch):
    real=httpx.AsyncClient
    def client(status):
        return real(transport=httpx.MockTransport(lambda req: httpx.Response(status)),trust_env=False)
    monkeypatch.setattr(h.httpx,'AsyncClient',lambda *a,**kw:client(429))
    with pytest.raises(HTTPException) as exc:
        go(h._get(h._WAYBACK))
    assert exc.value.status_code==429
    monkeypatch.setattr(h.httpx,'AsyncClient',lambda *a,**kw:client(404))
    assert go(h._get(h._WAYBACK)) is None


def test_transform_hub_registration_and_review(monkeypatch):
    """Load the partial snapshot registry with inert stubs for absent legacy adapters."""
    import app
    needed = ('provider_usage','censys_platform','commercial_intelligence','infrastructure_expansion',
              'infrastructure_intel','intelligence_sources','osint_transforms','shodan_intelligence',
              'social_intel','spiderfoot_intelligence','securitytrails_history',
              'threat_intelligence','corporate_compliance')
    for name in needed:
        if not hasattr(app,name):
            fake = types.ModuleType('app.'+name)
            monkeypatch.setattr(app,name,fake,raising=False)
            monkeypatch.setitem(sys.modules,'app.'+name,fake)
    pu = app.provider_usage
    monkeypatch.setattr(pu,'reserve',lambda p: None,raising=False)
    monkeypatch.setattr(pu,'summary',lambda **k: {},raising=False)
    spec=importlib.util.spec_from_file_location('app._v0350_test_hub',ROOT/'app/transform_hub.py')
    module=importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules,spec.name,module)
    spec.loader.exec_module(module)
    assert {'wayback_capture_history','commoncrawl_capture_index','ripestat',
            'spiderfoot_completed','shodan_internetdb','censys_host','opencorporates_company_search'}<=set(module.ADAPTERS)
    for key in ('wayback_capture_history','commoncrawl_capture_index'):
        manifest=module.ADAPTERS[key].manifest
        assert manifest.cost=='public'
        assert manifest.secrets==()
        assert manifest.input_types==('Domain','Website')
        assert module.availability(module.ADAPTERS[key])[:2]==(True,True)
    monkeypatch.setattr(h,'wayback',lambda *args: _fake_async())
    response=go(module.execute('wayback_capture_history','Domain','example.org',
                               project_id='case',node_id='n'))
    assert response['graphModified'] is False and response['reviewRequired'] is True
    assert response['findings'][0]['confidence']=='Unverified'
    assert response['transformId']=='wayback_capture_history'


async def _fake_async():
    return {'provider':'Internet Archive Wayback Machine','findings':[
        {'type':'Website','label':'2024 capture','relation':'has archived capture',
         'sourceUrl':'https://web.archive.org/web/20240102030405/https://example.org/',
         'confidence':'Unverified'}]}


def test_version_and_no_migration():
    from app.version import VERSION
    assert tuple(map(int, VERSION.split('.'))) >= (0,35,0)
    assert not (ROOT/'alembic/versions/0028_historical_web.py').exists()
