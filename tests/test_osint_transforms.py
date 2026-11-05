"""Atlas v0.28.1: public-only, review-only username transform tests."""
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import osint_transforms as transforms
from app.main import app
from make_frontend import render


def test_transform_catalog_and_disabled_provider(monkeypatch):
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS', 'gitlab,bluesky,telegram_public_web')
    entry = transforms.catalog()['transforms'][0]
    assert entry['id'] == 'username_discovery'
    assert entry['providersEnabled'] == ['github']
    assert entry['needs_secret'] is False
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS', 'username_discovery')
    assert transforms.catalog()['transforms'][0]['enabled'] is False


@pytest.mark.parametrize('raw', ['', '@', 'https://x.com/example', 'user@example.org',
                                 '../admin', 'hello world', 'foo/bar', 'foo..bar',
                                 'üser', 'x', 'a'*33])
def test_reject_unbounded_or_unsafe_handles(raw):
    with pytest.raises(HTTPException) as exc:
        transforms.normalize_handle(raw)
    assert exc.value.status_code == 422


def test_no_network_urls_in_unverified_candidate_links():
    urls = transforms.profile_link_candidates('ExampleUser')
    assert {x['platform'] for x in urls} == {'Instagram', 'Facebook', 'X', 'Telegram'}
    assert all(x['status'] == 'not_checked' and x['importable'] is False for x in urls)
    assert all(x['url'].startswith('https://') for x in urls)
    assert transforms.profile_link_candidates('a-b') == []


@pytest.mark.usefixtures('telegram_stub')
@pytest.mark.asyncio
async def test_discovery_exact_api_observations_with_caveats(monkeypatch):
    calls=[]
    async def social(username,provider):
        calls.append(provider)
        assert username == 'ExampleUser'
        return {'status': 'found' if provider=='github' else 'not_found',
                'findings': [{'type':'Website','label':'https://github.com/ExampleUser',
                              'relation':'public GitHub profile','externalId':'github:333',
                              'sourceUrl':'https://github.com/ExampleUser',
                              'citation':'GitHub public user API','notes':'Public profile'}] if provider=='github' else []}
    async def intel(provider,value):
        calls.append(provider)
        assert value=='exampleuser.bsky.social'
        return {'status':'found','findings':[{'type':'Website','label':'https://bsky.app/profile/did:plc:'+'a'*24,
                                             'relation':'public Bluesky profile','citation':'Bluesky AppView',
                                             'externalId':'bluesky:did:plc:'+'a'*24,'sourceUrl':'https://bsky.app/',
                                             'notes':'Public handle'}]}
    monkeypatch.setattr(transforms.social_intel,'inspect_username',social)
    monkeypatch.setattr(transforms.intelligence_sources,'inspect',intel)
    result=await transforms.username_discovery('@ExampleUser')
    assert calls==['github','gitlab','bluesky']
    assert result['status']=='found' and len(result['findings'])==2
    assert {x['confidence'] for x in result['findings']}=={'Unverified'}
    assert all('candidate public' in x['relation'] for x in result['findings'])
    assert result['metadata']['identityVerified'] is False
    assert result['metadata']['otherPlatformsMatched'] is False
    assert not any(x['sourceUrl'].startswith('https://t.me') for x in result['findings'])
    assert len(result['metadata']['unverifiedLinks'])==4


@pytest.mark.usefixtures('telegram_stub')
@pytest.mark.asyncio
async def test_provider_errors_are_unknown_not_absent(monkeypatch):
    async def social(username,provider):
        if provider=='github': raise HTTPException(429,'Rate limited')
        return {'findings': []}
    async def intel(provider,value):return {'findings': []}
    monkeypatch.setattr(transforms.social_intel,'inspect_username',social)
    monkeypatch.setattr(transforms.intelligence_sources,'inspect',intel)
    result=await transforms.username_discovery('example')
    assert result['status']=='partial' and result['findings']==[]
    assert result['metadata']['providerChecks'][0]=={'provider':'github','status':'unavailable'}


@pytest.mark.usefixtures('telegram_stub')
@pytest.mark.asyncio
async def test_administrator_can_disable_individual_and_parent_connectors(monkeypatch):
    calls=[]
    async def social(*args):calls.append(args);return {'findings':[]}
    async def intel(*args):calls.append(args);return {'findings':[]}
    monkeypatch.setattr(transforms.social_intel,'inspect_username',social)
    monkeypatch.setattr(transforms.intelligence_sources,'inspect',intel)
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','github,gitlab,bluesky,telegram_public_web')
    result=await transforms.username_discovery('example')
    assert calls==[]
    assert all(x['status']=='disabled' for x in result['metadata']['providerChecks'])
    assert result['status']=='unavailable'  # No provider checked: not a negative finding
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','username_discovery')
    with pytest.raises(HTTPException) as error:
        await transforms.username_discovery('example')
    assert error.value.status_code == 403 and calls==[]


@pytest.mark.asyncio
async def test_invalid_input_never_sends_provider_requests(monkeypatch):
    async def forbid(*args,**kwargs):raise AssertionError('Invalid input triggered external call')
    monkeypatch.setattr(transforms.social_intel,'inspect_username',forbid)
    monkeypatch.setattr(transforms.intelligence_sources,'inspect',forbid)
    with pytest.raises(HTTPException):await transforms.username_discovery('not/a/handle')


def test_api_authenticated_and_read_only(monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN','1')
    monkeypatch.setenv('ATLAS_API_TOKEN','atlas-username-discovery-test-token-123456')
    async def fake(raw):
        return {'provider':'Atlas Public Username Discovery','subject':raw,'findings':[],
                'status':'not_found','metadata':{'unverifiedLinks':[], 'providerChecks': []},'notice':'Candidate links not verified'}
    monkeypatch.setattr(transforms,'username_discovery',fake)
    with TestClient(app) as client:
        assert client.get('/api/transforms/catalog').status_code==401
        assert client.post('/api/transforms/username-discovery',json={'username':'example'}).status_code==401
        headers={'Authorization':'Bearer atlas-username-discovery-test-token-123456'}
        resp=client.post('/api/transforms/username-discovery',json={'username':'example'},headers=headers)
        assert resp.status_code==200 and resp.json()['findings']==[]
        assert client.get('/api/transforms/catalog',headers=headers).status_code==200
    monkeypatch.delenv('ATLAS_API_TOKEN')
    monkeypatch.delenv('ATLAS_REQUIRE_TOKEN')


def test_frontend_integration_and_reproducible_build():
    path=Path(__file__).resolve().parents[1]
    built=render()
    assert built == (path/'app/static/index.html').read_text()
    for text in ('atlasDiscoveryForm','Public Username Discovery',
                 '/api/transforms/username-discovery','discover username',
                 'Other profile links / channel preview status', 'v0.28.1.1'):
        assert text in built


@pytest.fixture
def telegram_stub(monkeypatch):
    # The unit suite must never issue real social-platform requests.
    async def fake(handle):
        return {'provider':'telegram_public_web','platform':'Telegram',
                'url':'https://t.me/'+handle,'status':'inconclusive',
                'checkedAt':'2026-11-05T12:00:00+00:00'}
    monkeypatch.setattr(transforms, 'telegram_public_channel_preview', fake)


def test_telegram_html_must_have_exact_channel_header():
    positive = ('<div class="tgme_channel_info_header_title">Atlas Channel</div>'
                '<div class="tgme_channel_info_header_username">@ExampleUser</div>')
    assert transforms._telegram_page_matches(positive,'exampleuser')
    assert not transforms._telegram_page_matches(positive,'anotheruser')
    assert not transforms._telegram_page_matches('<html>Welcome back, @ExampleUser</html>', 'ExampleUser')
    assert not transforms._telegram_page_matches('<div class="tgme_channel_info_header_username">@ExampleUser</div>', 'ExampleUser')


@pytest.mark.asyncio
async def test_telegram_public_channel_preview_bounded_http(monkeypatch):
    import httpx
    original_client = httpx.AsyncClient
    hits=[]
    html = ('<div class="tgme_channel_info_header_title">Test Channel</div>'
            '<div class="tgme_channel_info_header_username">@ExampleUser</div>')
    def fake_client(*args, **kwargs):
        assert kwargs['follow_redirects'] is False
        assert kwargs['trust_env'] is False
        def respond(req):
            hits.append(str(req.url))
            if req.url.path.endswith('/ExampleUser'):
                return httpx.Response(200, headers={'content-type':'text/html'},text=html)
            if req.url.path.endswith('/NotExisting'):
                return httpx.Response(404, headers={'content-type':'text/html'},text='Not Found')
            if req.url.path.endswith('/LoginWall'):
                return httpx.Response(200, headers={'content-type':'text/html'},text='<h1>Log in</h1>')
            if req.url.path.endswith('/Blocked'):
                return httpx.Response(429, headers={'content-type':'text/html'},text='Slow down')
            if req.url.path.endswith('/Redirected'):
                return httpx.Response(302, headers={'location':'https://example.com'},text='Redirect')
            if req.url.path.endswith('/HugeBody'):
                return httpx.Response(200, headers={'content-type':'text/html'},text='x'*170_000)
            return httpx.Response(200, headers={'content-type':'application/json'},json={'status': 'ok'})
        return original_client(*args,transport=httpx.MockTransport(respond),**kwargs)
    monkeypatch.setattr(transforms.httpx,'AsyncClient',fake_client)
    expected = {'ExampleUser':'found', 'NotExisting':'no_public_channel_preview',
                'LoginWall':'inconclusive','Blocked':'unavailable',
                'Redirected':'inconclusive','HugeBody':'unavailable',
                'WrongType':'inconclusive'}
    for handle, status in expected.items():
        result = await transforms.telegram_public_channel_preview(handle)
        assert result['status']==status,(handle,result)
        assert result['url']=='https://t.me/'+handle
        assert result.get('evidenceUrl')==('https://t.me/s/ExampleUser' if status=='found' else None)
    assert hits==['https://t.me/s/'+x for x in expected]


@pytest.mark.asyncio
async def test_telegram_reviewable_only_if_positive(monkeypatch):
    async def social(*args): return {'findings':[]}
    async def intel(*args):return {'findings':[]}
    async def checked(handle):
        return {'provider':'telegram_public_web','platform':'Telegram',
                'url':'https://t.me/'+handle,'evidenceUrl':'https://t.me/s/'+handle,
                'status':'found','checkedAt':'2026-11-05T12:00:00+00:00'}
    monkeypatch.setattr(transforms.social_intel,'inspect_username',social)
    monkeypatch.setattr(transforms.intelligence_sources,'inspect',intel)
    monkeypatch.setattr(transforms,'telegram_public_channel_preview',checked)
    result=await transforms.username_discovery('ExampleUser')
    assert result['status']=='found'
    assert len(result['findings'])==1
    finding=result['findings'][0]
    assert finding['confidence']=='Unverified'
    assert finding['sourceUrl']=='https://t.me/s/ExampleUser'
    assert finding['relation']=='candidate public telegram channel'
    assert result['metadata']['identityVerified'] is False
    links = {l['platform']:l for l in result['metadata']['unverifiedLinks']}
    assert links['Telegram']['status']=='found' and links['Telegram']['importable'] is False
    assert all(links[x]['status']=='not_checked' for x in ('Instagram','Facebook','X'))
