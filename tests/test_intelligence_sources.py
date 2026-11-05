"""v0.24 regression checks; all provider responses are simulated, never live queries."""
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pathlib import Path

from app import intelligence_sources as sources
from app.integration_registry import catalog
from app.main import app
from app.version import VERSION
from make_frontend import render


@pytest.mark.parametrize('provider,raw,expected', [
    ('ripestat','AS003333','AS3333'), ('ripestat','8.8.8.8','8.8.8.8'),
    ('gleif',' Example Corporation ','Example Corporation'),
    ('bluesky','@Example.Bsky.Social','example.bsky.social'),
    ('mastodon','@Test_User@mastodon.social','test_user@mastodon.social'),
])
def test_valid_input(provider, raw, expected):
    assert sources.checked_input(provider, raw) == expected


@pytest.mark.parametrize('provider,raw', [
    ('ripestat','127.0.0.1'),('ripestat','10.0.0.10'),('ripestat','https://host.example'),
    ('ripestat','AS0'),('ripestat','AS4294967296'),('gleif','x'),('gleif','http://example.com'),
    ('bluesky','http://bsky.app/profile/name'),('bluesky','a..bsky.social'),
    ('mastodon','test@127.0.0.1'),('mastodon','user@internal'),
    ('mastodon','user@unknown.example'),('mastodon','u@mastodon.social@other.site'),
])
def test_invalid_public_targets(provider,raw):
    with pytest.raises(HTTPException) as err:
        sources.checked_input(provider,raw)
    assert err.value.status_code == 422


@pytest.mark.asyncio
async def test_ripestat_ip_routing_and_disclaimer(monkeypatch):
    async def fake(url, params=None):
        assert url == sources.RIPE+'network-info/data.json'
        assert params['resource']=='8.8.8.8'
        return {'data': {'prefix':'8.8.8.0/24','asns':['AS15169']}}
    monkeypatch.setattr(sources,'provider_json',fake)
    out=await sources.inspect('ripestat','8.8.8.8')
    assert [r['label'] for r in out['findings']]==['8.8.8.0/24','AS15169']
    assert all(r['type']=='Dataset' for r in out['findings'])
    assert all(r['confidence']=='Documented' for r in out['findings'])
    assert 'ownership' in out['notice']


@pytest.mark.asyncio
async def test_ripestat_asn_prefix_limit(monkeypatch):
    async def fake(url, params=None):
        if 'as-overview' in url:
            return {'data':{'holder':'RIPE NCC'}}
        assert 'announced-prefixes' in url
        return {'data':{'prefixes':[{'prefix':f'8.8.{i}.0/24'} for i in range(40)]}}
    monkeypatch.setattr(sources,'provider_json',fake)
    out=await sources.inspect('ripestat','AS3333')
    assert out['findings'][0]['type']=='Organization'
    assert len(out['findings'])==19


@pytest.mark.asyncio
async def test_gleif_candidates_not_merged_or_verified(monkeypatch):
    async def fake(url,params=None):
        assert url == sources.GLEIF
        assert params['filter[entity.legalName]']=='Sample Ltd'
        return {'data':[{'id':'529900T8BM49AURSDO55','attributes':{'entity':{'legalName':{'name':'Sample Limited'},'jurisdiction':'FI'}}},
                        {'id':'invalid','attributes':{'entity':{'legalName':{'name':'Other'}}}}]}
    monkeypatch.setattr(sources,'provider_json',fake)
    out=await sources.inspect('gleif','Sample Ltd')
    assert len(out['findings'])==1
    assert out['findings'][0]['externalId']=='lei:529900T8BM49AURSDO55'
    assert out['findings'][0]['confidence']=='Unverified'
    assert 'candidate' in out['findings'][0]['relation']


@pytest.mark.asyncio
async def test_bluesky_stable_did(monkeypatch):
    did='did:plc:'+'a'*24
    async def fake(url, params=None):
        assert url==sources.BLUESKY
        return {'handle':'example.bsky.social','did':did,'displayName':'Public Researcher','email':'private@example.org'}
    monkeypatch.setattr(sources,'provider_json',fake)
    out=await sources.inspect('bluesky','example.bsky.social')
    assert out['metadata']['did']==did
    assert out['metadata']['identityVerified'] is False
    assert out['findings'][0]['externalId']=='bluesky:'+did
    assert 'private@example.org' not in str(out)


@pytest.mark.asyncio
async def test_bluesky_handle_mismatch_is_error(monkeypatch):
    async def fake(url,params=None):return {'handle':'other.bsky.social','did':'did:plc:'+'a'*24}
    monkeypatch.setattr(sources,'provider_json',fake)
    with pytest.raises(HTTPException) as err:
        await sources.inspect('bluesky','example.bsky.social')
    assert err.value.status_code==502


@pytest.mark.asyncio
async def test_mastodon_only_exact_local_profile(monkeypatch):
    async def fake(url,params=None):
        assert url=='https://mastodon.social/api/v2/search'
        return {'accounts':[
            {'username':'research','acct':'research@remote.social','url':'https://remote.social/@research','id':'777'},
            {'username':'research','acct':'research','url':'https://mastodon.social/@research','id':'88'}]}
    monkeypatch.setattr(sources,'provider_json',fake)
    out=await sources.inspect('mastodon','research@mastodon.social')
    assert len(out['findings'])==1
    assert out['findings'][0]['externalId']=='mastodon:mastodon.social:88'
    assert out['metadata']['identityVerified'] is False


@pytest.mark.asyncio
async def test_empty_public_result_is_not_a_identity_claim(monkeypatch):
    async def fake(url,params=None):return {'accounts':[]}
    monkeypatch.setattr(sources,'provider_json',fake)
    out=await sources.inspect('mastodon','unknown@mastodon.social')
    assert out['status']=='not_found' and not out['findings']
    assert 'no exact local profile' in out['notice'].lower()


def test_disabling_provider_blocks_requests(monkeypatch):
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','gleif')
    with pytest.raises(HTTPException) as err:
        sources.checked_input('gleif','Company Limited')
    assert err.value.status_code==403
    entry=next(e for e in catalog()['connectors'] if e['id']=='gleif')
    assert entry['enabled'] is False


@pytest.mark.asyncio
async def test_provider_url_allowlist_and_redirect_protection():
    with pytest.raises(HTTPException) as err:
        await sources.provider_json('https://127.0.0.1/api/v1/accounts',{})
    assert err.value.status_code==422
    with pytest.raises(HTTPException):
        await sources.provider_json('http://stat.ripe.net/data/network-info/data.json',{})


def test_route_and_frontend_review_integration(monkeypatch):
    async def fake(provider,value):return {'provider':'Test Source','subject':value,'status':'found','findings':[]}
    monkeypatch.setattr(sources,'inspect',fake)
    with TestClient(app) as client:
        r=client.post('/api/transforms/intelligence',json={'provider':'bluesky','value':'example.bsky.social'})
        assert r.status_code==200
        names={x['id'] for x in client.get('/api/connectors').json()['connectors']}
        assert set(sources.SUPPORTED).issubset(names)
    html=render()
    assert 'atlasSourceForm' in html
    assert 'enrich mastodon' in html
    assert 'showTransformRows(response.findings' in html
    assert 'v'+VERSION in html
    assert html == (Path(__file__).parents[1]/'app/static/index.html').read_text()
