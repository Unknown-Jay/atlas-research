"""Offline, no-auth credential testing for bounded social intelligence lookups."""
from pathlib import Path
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app import social_intel
from app.database import Base, get_db
from app.main import app


@pytest.mark.asyncio
async def test_github_exact_public_profile(monkeypatch):
    async def fake(url, params=None):
        assert url == social_intel.GITHUB+'ExampleUser'
        assert params is None
        return {'id':15235,'login':'ExampleUser','name':'Example Researcher',
                'email':'private@example.org','bio':'Public repo maintainer',
                'followers':200,'created_at':'2020-04-01T12:00:00Z'}
    monkeypatch.setattr(social_intel,'provider_json',fake)
    result=await social_intel.inspect_username('ExampleUser','github')
    assert result['status']=='found'
    assert result['metadata']['identityVerified'] is False
    assert 'email' not in str(result)
    assert result['findings']==[{
        'type':'Website','label':'https://github.com/ExampleUser','relation':'public GitHub profile',
        'sourceUrl':'https://github.com/ExampleUser',
        'citation':'GitHub public user API · exact username ExampleUser',
        'notes':result['findings'][0]['notes'], 'externalId':'github:15235'}]
    assert 'NOT' in result['notice'] or 'not' in result['notice']


@pytest.mark.asyncio
async def test_gitlab_exact_profile_and_casefold(monkeypatch):
    async def fake(url, params=None):
        assert url==social_intel.GITLAB
        assert params=={'username':'example.user','per_page':1}
        return [{'username':'Example.User','id':842,'name':'Research Lab','web_url':'https://bad.example/redirect'},
                {'username':'another','id':3}]
    monkeypatch.setattr(social_intel,'provider_json',fake)
    data=await social_intel.inspect_username('example.user','gitlab')
    assert data['findings'][0]['externalId']=='gitlab:842'
    assert data['findings'][0]['sourceUrl']=='https://gitlab.com/Example.User'


@pytest.mark.asyncio
async def test_no_result_is_not_account_claim(monkeypatch):
    async def not_found(*args, **kwargs):return None
    monkeypatch.setattr(social_intel,'provider_json',not_found)
    data=await social_intel.inspect_username('unknownperson','github')
    assert data['status']=='not_found' and data['findings']==[]
    assert data['metadata']['identityVerified'] is False


@pytest.mark.asyncio
@pytest.mark.parametrize('name', ['https://github.com/a','@','hello world','john@example.com',
                                        'x/y','-bad','bad-','a'*100])
async def test_reject_username_injection(name):
    with pytest.raises(HTTPException) as err:
        await social_intel.inspect_username(name,'github')
    assert err.value.status_code==422


@pytest.mark.asyncio
async def test_provider_http_errors_not_false_absence(monkeypatch):
    class Response:
        status_code=429
        headers={'content-type':'application/json'}
        is_redirect=False
    class Client:
        def __init__(self,**kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        def stream(self,*args,**kwargs):
            class Ctx:
                async def __aenter__(self):return Response()
                async def __aexit__(self,*args):pass
            return Ctx()
    monkeypatch.setattr(social_intel.httpx,'AsyncClient',Client)
    with pytest.raises(HTTPException) as exc:
        await social_intel.provider_json(social_intel.GITHUB+'foobar')
    assert exc.value.status_code==503


def test_api_requires_auth_and_saves_platform_website(tmp_path,monkeypatch):
    token='social-intelligence-private-test-token-12345'
    monkeypatch.setenv('ATLAS_API_TOKEN',token)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN','1')
    engine=create_engine(f"sqlite:///{tmp_path/'social.db'}",connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory=sessionmaker(bind=engine,expire_on_commit=False)
    def db_override():
        with factory() as db:yield db
    app.dependency_overrides[get_db]=db_override
    async def fake(username,platform):
        return {'provider':'GitHub Social Intelligence','subject':username,'findings':[social_intel.social_finding('GitHub',username,'125','https://github.com/'+username)]}
    monkeypatch.setattr('app.main.inspect_username',fake)
    with TestClient(app) as cli:
        body={'username':'SomeName','platform':'github'}
        assert cli.post('/api/transforms/social/username',json=body).status_code==401
        headers={'Authorization':'Bearer '+token}
        response=cli.post('/api/transforms/social/username',json=body,headers=headers)
        assert response.status_code==200
        row=response.json()['findings'][0]
        pid=cli.post('/api/projects',json={'title':'Social Test'},headers=headers).json()['id']
        graph={'version':1,'title':'Social Test','isDemo':False,
          'nodes':[{'id':'n1','label':'SomeName','type':'Username'},
                   {'id':'n2','label':row['label'],'type':row['type'], 'citation':row['citation'],
                   'url':row['sourceUrl'],'externalId':row['externalId']}],
          'edges':[{'id':'e1','source':'n1','target':'n2','label':row['relation'],
             'confidence':'Documented','url':row['sourceUrl'],'citation':row['citation'],
             'notes':row['notes'],'provider':'GitHub Social Intelligence'}], 'history':[]}
        assert cli.put('/api/projects/'+pid,json=graph,headers=headers).status_code==200
        loaded=cli.get('/api/projects/'+pid,headers=headers).json()
        assert loaded['nodes'][1]['externalId']=='github:125'
        assert loaded['nodes'][1]['url']=='https://github.com/SomeName'
        assert loaded['edges'][0]['confidence']=='Documented'
    app.dependency_overrides.clear();engine.dispose()


def test_frontend_social_build_layer():
    root=Path(__file__).resolve().parents[1]
    build=(root/'make_frontend.py').read_text()
    assert build.index('frontend_phase11_contact_patch.py')<build.index('frontend_phase12_social_patch.py')
    html=(root/'app/static/index.html').read_text()
    for text in ('Social Intelligence','social github','social gitlab','atlasSocialForm','/api/transforms/social/username','v0.14'):
        assert text in html
