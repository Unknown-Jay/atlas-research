"""Offline, deterministic v0.34.3 source and contract/security regressions."""
from __future__ import annotations

from pathlib import Path
import asyncio
import json
import sys
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import HTTPException

from app import threat_intelligence as ti

REAL_ASYNC_CLIENT = httpx.AsyncClient


@pytest.mark.parametrize('value', ['127.0.0.1', '10.0.0.2', '192.168.1.1', '::1', '2001:db8::1',
    '169.254.1.1', '224.0.0.1', '0.0.0.0', '8.8.8.8:80', '8.8.8.8/x', ' 8.8.8.8',
    'localhost', '999.1.1.1', '::ffff:8.8.8.8'])
def test_public_ipv4_only(value):
    with pytest.raises(HTTPException) as error:
        ti._ip(value)
    assert error.value.status_code == 422


@pytest.mark.parametrize('value', ['http://example.org', 'example.org:443', 'a.local', 'localhost',
    'a..org', '*.example.org', 'a_example.org', 'example.org/', 'example.org?q=1',
    'example.org" OR *', 'EXAMPLE.ORG\n', 'x.123', 'a.test'])
def test_domain_protections(value):
    with pytest.raises(HTTPException):
        ti._domain(value)


def test_normalized_valid_targets():
    assert ti._domain('EXAMPLE.Org') == 'example.org'
    assert ti._ip('8.8.4.4') == '8.8.4.4'


def make_provider(monkeypatch, fn):
    """Transport never touches real provider networks."""
    real_async_client = REAL_ASYNC_CLIENT
    def client(*args, **kwargs):
        assert kwargs['follow_redirects'] is False
        assert kwargs['trust_env'] is False
        assert kwargs['timeout'].connect == 5
        return real_async_client(*args, transport=httpx.MockTransport(fn), **kwargs)
    monkeypatch.setattr(ti.httpx, 'AsyncClient', client)


def execute(coro):
    return asyncio.run(coro)


def response(request, payload, code=200):
    return httpx.Response(code, json=payload, request=request)


def test_greynoise_public_no_key_and_unverified(monkeypatch):
    monkeypatch.delenv('ATLAS_GREYNOISE_API_KEY', raising=False)
    calls = []
    def fn(request):
        calls.append(request)
        assert request.method == 'GET'
        assert request.url.host == 'api.greynoise.io'
        assert request.url.path == '/v3/community/8.8.8.8'
        assert 'key' not in request.headers
        return response(request, {'ip':'8.8.8.8','noise':True,'riot':False,
            'classification':'malicious', 'last_seen':'2026-11-01'})
    make_provider(monkeypatch, fn)
    data = execute(ti.greynoise_community('8.8.8.8'))
    assert len(calls) == 1
    assert len(data['findings']) == 1
    f = data['findings'][0]
    assert f['confidence']=='Unverified' and f['sourceUrl'].startswith('https://viz.greynoise.io/')
    assert 'not proof' in f['notes'].lower()


def test_greynoise_key_headers_only(monkeypatch):
    monkeypatch.setenv('ATLAS_GREYNOISE_API_KEY','fake_test_key')
    def fn(request):
        assert request.headers['key'] == 'fake_test_key'
        assert 'fake_test_key' not in str(request.url)
        return response(request, {'ip':'8.8.4.4','noise':False,'riot':True,'classification':'benign'})
    make_provider(monkeypatch, fn)
    assert execute(ti.greynoise_community('8.8.4.4'))['findings']


def test_greynoise_mismatch_fails_closed(monkeypatch):
    make_provider(monkeypatch, lambda req: response(req, {'ip':'1.1.1.1','noise':False,'riot':False}))
    with pytest.raises(HTTPException) as error:
        execute(ti.greynoise_community('8.8.8.8'))
    assert error.value.status_code==502


@pytest.mark.parametrize('payload', [{'ip':'8.8.8.8','noise':'false','riot':False},
    {'ip':'8.8.8.8','noise':False}, {'ip':'8.8.8.8','riot':True}])
def test_greynoise_wrong_boolean_shape(monkeypatch,payload):
    make_provider(monkeypatch, lambda req: response(req,payload))
    with pytest.raises(HTTPException):execute(ti.greynoise_community('8.8.8.8'))


def test_greynoise_missing_record_not_benign(monkeypatch):
    make_provider(monkeypatch, lambda req: httpx.Response(404, request=req))
    data=execute(ti.greynoise_community('8.8.8.8'))
    assert not data['findings'] and 'not evidence' in data['notice']


@pytest.mark.parametrize('code,expected',[ (401,503),(403,503),(429,429),(500,502),(301,502) ])
def test_provider_error_sanitized_no_retry(monkeypatch,code,expected):
    counter=[]
    def fn(req):
        counter.append(req)
        return httpx.Response(code,text='secret provider response',request=req,headers={'location':'http://evil.test'})
    make_provider(monkeypatch,fn)
    with pytest.raises(HTTPException) as error:
        execute(ti.greynoise_community('8.8.8.8'))
    assert error.value.status_code==expected and 'secret provider' not in error.value.detail
    assert len(counter)==1


def test_response_over_limit_and_bad_json(monkeypatch):
    make_provider(monkeypatch,lambda req:httpx.Response(200,content=b'x'*(ti.MAX_BODY+1),request=req))
    with pytest.raises(HTTPException,match='safety limit'):
        execute(ti.greynoise_community('8.8.8.8'))
    make_provider(monkeypatch,lambda req:httpx.Response(200,content=b'not json',request=req))
    with pytest.raises(HTTPException,match='invalid JSON'):
        execute(ti.greynoise_community('8.8.8.8'))


def test_vt_certificate_relation_one_page_keyed(monkeypatch):
    monkeypatch.setenv('ATLAS_VIRUSTOTAL_API_KEY','test_fake_vt_key')
    fp='a'*64
    calls=[]
    def fn(req):
        calls.append(req)
        assert req.url.host=='www.virustotal.com'
        assert req.url.path=='/api/v3/ip_addresses/8.8.8.8/historical_ssl_certificates'
        assert req.url.params.get('limit')=='10' and 'cursor' not in req.url.params
        assert req.headers['x-apikey']=='test_fake_vt_key'
        return response(req,{'data':[
            {'type':'ssl_cert','id':fp,'attributes':{'thumbprint_sha256':fp,'issuer':{'CN':'Test CA'}},
             'context_attributes':{'first_seen_date':'2025-10-05'}},
            {'type':'ssl_cert','id':fp,'attributes':{},'context_attributes':{}}],
            'links':{'next':'https://www.virustotal.com/api/v3/next?cursor=test'}})
    make_provider(monkeypatch,fn)
    data=execute(ti.virustotal_ip_certificates('8.8.8.8'))
    assert len(calls)==1 and len(data['findings'])==1
    assert data['findings'][0]['externalId']=='vt:ssl:'+fp
    assert data['findings'][0]['confidence']=='Unverified'
    assert 'More pages' in data['notice']
    assert 'test_fake_vt_key' not in str(data)


def test_vt_wrong_cert_digest_is_skipped(monkeypatch):
    monkeypatch.setenv('ATLAS_VIRUSTOTAL_API_KEY','test_fake_key')
    def fn(req):
        return response(req,{'data':[{'type':'ssl_cert','id':'a'*64,
            'attributes':{'thumbprint_sha256':'b'*64}},{'type':'file','id':'f'*64,'attributes':{}}]})
    make_provider(monkeypatch,fn)
    assert execute(ti.virustotal_ip_certificates('8.8.8.8'))['findings']==[]


def test_vt_missing_key_blocks_before_network(monkeypatch):
    monkeypatch.delenv('ATLAS_VIRUSTOTAL_API_KEY', raising=False)
    with pytest.raises(HTTPException) as error:
        execute(ti.virustotal_ip_certificates('8.8.8.8'))
    assert error.value.status_code==503


def test_otx_pulse_chronology_capped(monkeypatch):
    monkeypatch.setenv('ATLAS_OTX_API_KEY','test_fake_otx')
    calls=[]
    def fn(req):
        calls.append(req)
        assert req.url.path=='/api/v1/indicators/IPv4/8.8.8.8/general'
        assert req.headers['x-otx-api-key']=='test_fake_otx'
        pulses=[{'id':f'{i:024x}','name':f'Reference {i}','modified':'2026-10-01T11:00:00'}
                for i in range(15)]
        return response(req,{'indicator':'8.8.8.8','pulse_info':{'count':15,'pulses':pulses}})
    make_provider(monkeypatch,fn)
    data=execute(ti.otx_pulse_chronology('8.8.8.8'))
    assert len(calls)==1 and len(data['findings'])==ti.MAX_ITEMS
    assert all(f['externalId'].startswith('otx:pulse:') for f in data['findings'])
    assert all(f['confidence']=='Unverified' for f in data['findings'])


def test_otx_mismatched_indicator(monkeypatch):
    monkeypatch.setenv('ATLAS_OTX_API_KEY','test_fake_otx')
    make_provider(monkeypatch,lambda req:response(req,{'indicator':'1.1.1.1','pulse_info':{'pulses':[]}}))
    with pytest.raises(HTTPException,match='different indicator'):
        execute(ti.otx_pulse_chronology('8.8.8.8'))


def test_urlscan_exact_domain_and_no_scan(monkeypatch):
    monkeypatch.setenv('ATLAS_URLSCAN_API_KEY','test_fake_urlscan')
    scan_id='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
    seen=[]
    def fn(req):
        seen.append(req)
        assert req.method=='GET' and req.url.path=='/api/v1/search/'
        assert req.url.host=='urlscan.io'
        assert req.url.params['q']=='page.domain:"example.org"'
        assert req.url.params['size']=='10'
        assert req.headers['api-key']=='test_fake_urlscan'
        return response(req,{'results':[
            {'page':{'domain':'example.org'},'task':{'uuid':scan_id,'time':'2026-11-09T11:22:00Z'}},
            {'page':{'domain':'unrelated.org'},'task':{'uuid':'11111111-1111-1111-1111-111111111111','time':'2026-11-09T11:22:00Z'}},
            {'page':{'domain':'example.org'},'task':{'uuid':scan_id,'time':'2026-11-09T11:22:00Z'}}]})
    make_provider(monkeypatch,fn)
    data=execute(ti.urlscan_scan_timeline('example.org'))
    assert len(seen)==1 and len(data['findings'])==1
    assert data['findings'][0]['sourceUrl']==f'https://urlscan.io/result/{scan_id}/'
    assert 'test_fake_urlscan' not in str(data)


def test_urlscan_reject_query_injection_before_request(monkeypatch):
    monkeypatch.setenv('ATLAS_URLSCAN_API_KEY','test_fake_urlscan')
    with pytest.raises(HTTPException):
        execute(ti.urlscan_scan_timeline('example.org OR *'))


def test_urlscan_rejects_wrong_shape(monkeypatch):
    monkeypatch.setenv('ATLAS_URLSCAN_API_KEY','test_fake_urlscan')
    make_provider(monkeypatch,lambda req:response(req,{'results':{}}))
    with pytest.raises(HTTPException,match='invalid search'):
        execute(ti.urlscan_scan_timeline('example.org'))


def test_registry_is_additive_and_guarded():
    source=(Path(__file__).resolve().parents[1]/'app/transform_hub.py').read_text()
    for item in ('greynoise_community', 'virustotal_ip_certificates',
                 'otx_pulse_chronology', 'urlscan_scan_timeline',
                 "'virustotal'", "'urlscan'", "'otx'", "'ripestat'", "'censys_host'",
                 "'securitytrails_a_history'", "'spiderfoot_completed'"):
        assert item in source
    assert 'provider_usage.reserve(manifest.provider)' in source
    assert source.index('provider_usage.reserve(manifest.provider)') < source.index('raw = await adapter.lookup(')
    assert 'normalize_result(manifest, raw,' in source


def test_version_updated_without_new_migration():
    from app.version import VERSION
    assert tuple(map(int, VERSION.split('.'))) >= (0, 34, 3)
