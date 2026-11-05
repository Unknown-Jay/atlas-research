"""v0.25 opt-in optional provider tests; all provider HTTP responses are simulated."""
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import commercial_intelligence as ci
from app.integration_registry import catalog
from app.main import app
from app.version import VERSION
from make_frontend import render

@pytest.fixture(autouse=True)
def fresh_budget(monkeypatch):
    ci._usage.clear()
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS', '')
    monkeypatch.delenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', raising=False)
    monkeypatch.delenv('ATLAS_TWILIO_LINE_TYPE_ENABLED', raising=False)
    monkeypatch.setenv('ATLAS_HUNTER_API_KEY', 'test-hunter-key')
    monkeypatch.setenv('ATLAS_TWILIO_API_KEY', 'SK12345')
    monkeypatch.setenv('ATLAS_TWILIO_API_SECRET', 'not-real-secret')
    monkeypatch.setenv('ATLAS_VIRUSTOTAL_API_KEY', 'not-real-vt-key')
    monkeypatch.setenv('ATLAS_URLSCAN_API_KEY', 'not-real-urlscan-key')

@pytest.mark.parametrize('provider,value', [
    ('hunter','https://example.org'), ('hunter','localhost'), ('twilio','0401234567'),
    ('twilio','+012345678'), ('twilio','+358 40 1234567'),
    ('virustotal','http://example.org'), ('virustotal','127.0.0.1'),
    ('urlscan','example.org/path'), ('urlscan','thing@server.com'),
    ('urlscan','internal'), ('hunter','test.com\nheader')])
@pytest.mark.asyncio
async def test_reject_unsafe_inputs(provider, value):
    with pytest.raises(HTTPException) as err:
        await ci.inspect(provider, value, allow_paid=True)
    assert err.value.status_code == 422

@pytest.mark.asyncio
async def test_hunter_requires_explicit_server_and_user_authorization(monkeypatch):
    calls=[]
    async def fake(*a, **kw): calls.append(a)
    monkeypatch.setattr(ci,'provider_json',fake)
    with pytest.raises(HTTPException) as err:
        await ci.inspect('hunter','example.org')
    assert err.value.status_code == 403
    with pytest.raises(HTTPException) as err:
        await ci.inspect('hunter','example.org',allow_paid=True)
    assert err.value.status_code == 403
    assert calls == []

@pytest.mark.asyncio
async def test_hunter_public_citations_and_no_identity_claim(monkeypatch):
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    async def fake(provider, url, *, params=None, key='', secret=''):
        assert url == ci.HUNTER and provider == 'hunter'
        assert params == {'domain':'example.org','limit':'10'}
        assert key == 'test-hunter-key'
        return {'data':{'emails':[
            {'value':'press@example.org','provenance':'found',
             'sources':[{'uri':'https://example.org/contact'}]},
            {'value':'a@example.com'}, {'value':'broken-address'},
        ]}}
    monkeypatch.setattr(ci,'provider_json',fake)
    out=await ci.inspect('hunter','example.org',allow_paid=True)
    assert out['provider']=='Hunter' and len(out['findings'])==1
    assert out['findings'][0]['type']=='Email'
    assert out['findings'][0]['sourceUrl']=='https://example.org/contact'
    assert out['findings'][0]['confidence']=='Unverified'
    assert 'test-hunter-key' not in str(out)
    assert 'ownership' in out['notice'] or 'identit' in out['notice']

@pytest.mark.asyncio
async def test_twilio_basic_is_free_and_optional_paid_is_guarded(monkeypatch):
    calls=[]
    async def fake(provider, url, *, params=None, key='', secret=''):
        calls.append(params)
        assert url == ci.TWILIO+'%2B358401234567'
        return {'valid':True,'country_code':'FI','line_type_intelligence':
                {'type':'mobile','carrier_name':'Mock Carrier'}}
    monkeypatch.setattr(ci,'provider_json',fake)
    out=await ci.inspect('twilio','+358401234567')
    assert calls == [None]
    assert len(out['findings'])==1
    assert out['metadata']['paidLookup'] is False
    with pytest.raises(HTTPException) as err:
        await ci.inspect('twilio','+358401234567',allow_paid=True)
    assert err.value.status_code == 403
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    monkeypatch.setenv('ATLAS_TWILIO_LINE_TYPE_ENABLED','1')
    out=await ci.inspect('twilio','+358401234567',allow_paid=True)
    assert calls[-1]=={'Fields':'line_type_intelligence'}
    assert any(f['type']=='Organization' for f in out['findings'])
    assert 'not subscriber' in out['findings'][0]['notes']

@pytest.mark.asyncio
async def test_vt_reputation_not_attribution(monkeypatch):
    async def fake(provider, url, *, params=None, key='', secret=''):
        assert provider=='virustotal' and url==ci.VIRUSTOTAL+'example.org'
        return {'data':{'attributes':{'last_dns_records_date':1710000000,
                'last_analysis_stats':{'malicious':4}, 'last_dns_records':[
                    {'type':'A','value':'8.8.8.8'}, {'type':'A','value':'10.0.0.1'},
                    {'type':'NS','value':'ns1.example.org'}]}}}
    monkeypatch.setattr(ci,'provider_json',fake)
    out=await ci.inspect('virustotal','example.org')
    assert len(out['findings'])==2
    assert out['metadata']['maliciousEngines']==4
    assert 'not proof' in out['notice']
    assert all(x['confidence']=='Unverified' for x in out['findings'])

@pytest.mark.asyncio
async def test_urlscan_search_only_archived_records(monkeypatch):
    async def fake(provider, url, *, params=None, key='', secret=''):
        assert provider=='urlscan' and url==ci.URLSCAN
        assert params['q']=='page.domain:example.org'
        return {'results':[
            {'page':{'domain':'example.org','url':'https://example.org/', 'ip':'8.8.8.8'},
             'result':'https://urlscan.io/result/archived-uuid/',
             'task':{'time':'2026-01-01T00:00:00Z'}},
            {'page':{'domain':'other.org','url':'https://other.org/'},
             'result':'https://urlscan.io/result/other/','task':{}}]}
    monkeypatch.setattr(ci,'provider_json',fake)
    out=await ci.inspect('urlscan','example.org')
    assert [r['type'] for r in out['findings']]==['Website','IP Address']
    assert 'did not submit' in out['notice']

@pytest.mark.asyncio
async def test_disabled_and_missing_secret_blocks_before_request(monkeypatch):
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','virustotal')
    with pytest.raises(HTTPException) as err:
        await ci.inspect('virustotal','example.org')
    assert err.value.status_code==403
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','')
    monkeypatch.delenv('ATLAS_VIRUSTOTAL_API_KEY')
    with pytest.raises(HTTPException) as err:
        await ci.inspect('virustotal','example.org')
    assert err.value.status_code==503

@pytest.mark.asyncio
async def test_budget_enforced(monkeypatch):
    async def fake(*args,**kwargs):return {'data':{'attributes':{}}}
    monkeypatch.setattr(ci,'provider_json',fake)
    monkeypatch.setitem(ci.BUDGETS,'virustotal',(1, 60))
    assert (await ci.inspect('virustotal','example.org'))['status']=='not_found'
    with pytest.raises(HTTPException) as err:
        await ci.inspect('virustotal','example.org')
    assert err.value.status_code==429

@pytest.mark.asyncio
async def test_endpoint_whitelist():
    with pytest.raises(HTTPException) as err:
        await ci.provider_json('urlscan','https://127.0.0.1/api/v1/search')
    assert err.value.status_code==422
    with pytest.raises(HTTPException):
        await ci.provider_json('twilio','http://lookups.twilio.com/v2/PhoneNumbers/%2B1234567890')


def test_api_and_registry_and_frontend(monkeypatch):
    async def fake(*args, **kw):
        return {'provider':'Test optional', 'subject':'example.org','status':'found','findings':[]}
    monkeypatch.setattr(ci,'inspect',fake)
    with TestClient(app) as client:
        resp=client.post('/api/transforms/optional-intelligence',
                         json={'provider':'urlscan','value':'example.org'})
        assert resp.status_code==200
        connectors=client.get('/api/connectors').json()['connectors']
        names={r['id'] for r in connectors}
        assert {'hunter','twilio','virustotal','urlscan'} <= names
        for item in connectors:
            if item['id'] in ('hunter','twilio','virustotal','urlscan'):
                assert 'needs_secret' in item and 'configured' in item
                assert 'not-real' not in str(item)
    html=render()
    assert 'atlasSourcePaid' in html
    assert 'enrich virustotal' in html
    assert 'v'+VERSION in html
    assert html == (Path(__file__).parents[1]/'app/static/index.html').read_text()
