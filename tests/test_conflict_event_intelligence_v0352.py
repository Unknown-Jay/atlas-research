"""Atlas v0.35.2: offline contract tests for three distinct evidence classes."""
from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import types
from datetime import date

import httpx
import pytest
from fastapi import HTTPException
from app import conflict_event_intelligence as c

ROOT = Path(__file__).resolve().parents[1]


def go(coroutine):
    return asyncio.run(coroutine)


UCDP = {'TotalCount': 3, 'Result': [
    {'id': 4, 'country_id': 369, 'country': 'Ukraine', 'date_start': '2025-01-13',
     'date_end': '2025-01-13', 'type_of_violence': 1, 'dyad_name': 'Actor A - Actor B',
     'best': 3, 'date_prec': 1},
    {'id': 5, 'country_id': 369, 'country': 'Ukraine', 'date_start': '2025-06-11',
     'date_end': '2025-06-12', 'type_of_violence': 2, 'conflict_name': 'Non-state conflict',
     'best': 0, 'date_prec': 2},
]}
ACLED = {'status': 200, 'data': [
    {'event_id_cnty': 'UKR123', 'event_date': '2026-11-01', 'country': 'Ukraine',
     'event_type': 'Battles', 'sub_event_type': 'Armed clash', 'location': 'Example City',
     'actor1': 'Actor One', 'actor2': 'Actor Two', 'fatalities': 3, 'source': 'Local News'},
]}
GDELT = {'articles': [
    {'url': 'https://news.example.com/story', 'title': 'Example published news report',
     'seendate': '20261101T120000Z', 'domain': 'news.example.com', 'language': 'English'},
]}


def fake_result(data, calls):
    async def run(endpoint, *, params, headers=None):
        calls.append((endpoint, params, headers))
        return data
    return run


@pytest.mark.parametrize('value', ['Ukraine', 'RUSSIA', 'Russian Federation', 'UCDP Country 369',
                                   'Country:369', 'Country 365'])
def test_ucdp_country_resolution(value):
    assert c._country_code(value) in (365, 369)


@pytest.mark.parametrize('value', ['Finland', 'Germany', 'Country 0', 'Country 9999', 'Country -1',
                                   'https://internal.local', 'UCDP 365', 'Ukraine\nX', '<script>'])
def test_ucdp_requires_verified_code_not_guessed(value):
    with pytest.raises(HTTPException) as e:
        c._country_code(value)
    assert e.value.status_code == 422


def test_ucdp_request_pins_version_header_and_time_window(monkeypatch):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN', 'valid-token-1234567890')
    calls=[]
    monkeypatch.setattr(c, '_request', fake_result(UCDP, calls))
    result=go(c.ucdp_ged('Ukraine'))
    assert len(calls)==1
    endpoint, params, headers=calls[0]
    assert endpoint==c._UCDP and endpoint.endswith('/26.1')
    assert params=={'Country':369,'StartDate':'2025-01-01','EndDate':'2025-12-31','pagesize':15,'page':1}
    assert headers == {'x-ucdp-access-token': 'valid-token-1234567890'}
    assert len(result['findings'])==2
    item=result['findings'][0]
    assert item['externalId']=='UCDP-GED:26.1:4' and item['confidence']=='Unverified'
    assert item['type']=='Event' and item['sourceUrl']==c._UCDP_SOURCE
    assert 'estimate 3' in item['notes']
    assert 'not an exhaustive' in result['notice'].lower()


@pytest.mark.parametrize('name', ['ATLAS_UCDP_API_TOKEN','ATLAS_ACLED_ACCESS_TOKEN'])
def test_requires_key_before_network(monkeypatch,name):
    monkeypatch.delenv(name,raising=False)
    fn = c.ucdp_ged('Ukraine') if name.startswith('ATLAS_UCDP') else c.acled_country('Ukraine')
    with pytest.raises(HTTPException) as e:
        go(fn)
    assert e.value.status_code==503


@pytest.mark.parametrize('bad', ['short','your_api_key','replace_here','token with space','with\nnewline'])
def test_reject_token_placeholders(monkeypatch,bad):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN',bad)
    with pytest.raises(HTTPException) as e:
        go(c.ucdp_ged('Ukraine'))
    assert e.value.status_code==503


def test_ucdp_date_bounds_and_duplicate_rejection(monkeypatch):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN','valid-token-1234567890')
    monkeypatch.setenv('ATLAS_UCDP_START_DATE','2025-06-01')
    monkeypatch.setenv('ATLAS_UCDP_END_DATE','2025-12-31')
    d={'Result':[UCDP['Result'][0], UCDP['Result'][1], UCDP['Result'][1],
                 {**UCDP['Result'][1],'country_id': 365},
                 {**UCDP['Result'][1],'id': 6,'date_end': 'bad'},
                 {**UCDP['Result'][1],'id': 7,'date_end': '2026-02-03'}]}
    monkeypatch.setattr(c,'_request',fake_result(d,[]))
    result=go(c.ucdp_ged('Ukraine'))
    assert [f['externalId'] for f in result['findings']]==['UCDP-GED:26.1:5']


@pytest.mark.parametrize('start,end', [('2025-12-31','2025-01-01'),('2025-13-10','2025-12-31'),
                                     ('2025-01-01','bad')])
def test_ucdp_date_configuration_rejected(monkeypatch,start,end):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN','valid-token-1234567890')
    monkeypatch.setenv('ATLAS_UCDP_START_DATE',start)
    monkeypatch.setenv('ATLAS_UCDP_END_DATE',end)
    with pytest.raises(HTTPException) as e:
        go(c.ucdp_ged('Ukraine'))
    assert e.value.status_code==503


def test_ucdp_invalid_provider_schema(monkeypatch):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN','valid-token-1234567890')
    monkeypatch.setattr(c,'_request',fake_result({'Result':{}},[]))
    with pytest.raises(HTTPException) as e:
        go(c.ucdp_ged('Ukraine'))
    assert e.value.status_code==502


def test_ucdp_limited_to_15_and_filters_wrong_country():
    rows = [{**UCDP['Result'][0],'id':i} for i in range(1,31)]
    rows[0]['country_id']=365
    result=c._ucdp_events({'Result':rows},369,'2025-01-01','2025-12-31')
    assert len(result)==15 and all('GED' in f['citation'] for f in result)


def test_acled_uses_oauth_exact_country_and_90_days(monkeypatch):
    monkeypatch.setenv('ATLAS_ACLED_ACCESS_TOKEN','valid-bearer-123456789')
    monkeypatch.setattr(c,'_today',lambda: date(2026,11,9))
    calls=[]
    monkeypatch.setattr(c,'_request',fake_result(ACLED,calls))
    result=go(c.acled_country('Ukraine'))
    endpoint,params,headers=calls[0]
    assert endpoint==c._ACLED
    assert params=={'_format':'json','country':'Ukraine','event_date':'2026-08-12|2026-11-09',
                    'event_date_where':'BETWEEN','limit':15,'page':1}
    assert headers=={'Authorization':'Bearer valid-bearer-123456789'}
    assert result['findings'][0]['externalId']=='ACLED:UKR123'
    assert result['findings'][0]['sourceUrl']==c._ACLED_SOURCE
    assert result['findings'][0]['confidence']=='Unverified'


@pytest.mark.parametrize('country', ['UCDP Country 369', 'bad|sort', 'Country?filter=1',
                                    'http://localhost', 'a', '<iframe>'])
def test_acled_reject_noncountry_labels(monkeypatch,country):
    monkeypatch.setenv('ATLAS_ACLED_ACCESS_TOKEN','valid-bearer-123456789')
    with pytest.raises(HTTPException) as e:
        go(c.acled_country(country))
    assert e.value.status_code==422


def test_acled_wrong_country_bad_date_and_duplicate():
    rows=[ACLED['data'][0], ACLED['data'][0],
          {**ACLED['data'][0], 'event_id_cnty':'UKR124','country':'Russia'},
          {**ACLED['data'][0], 'event_id_cnty':'UKR125','event_date':'2024-01-01'},
          {**ACLED['data'][0], 'event_id_cnty':'../../bad'},
          {**ACLED['data'][0], 'event_id_cnty':'UKR126','event_date':'not date'}]
    result=c._acled_events({'status':200,'data':rows},'Ukraine','2026-08-12','2026-11-09')
    assert [f['externalId'] for f in result]==['ACLED:UKR123']


@pytest.mark.parametrize('bad', ['{}','[]','invalid','{"status":403,"data":[]}'])
def test_acled_schema_refusal(bad):
    obj=json.loads(bad) if bad!='invalid' else {}
    with pytest.raises(HTTPException) as e:
        c._acled_events(obj,'Ukraine','2026-08-12','2026-11-09')
    assert e.value.status_code==502


def test_gdelt_is_news_not_coded_conflict_event(monkeypatch):
    calls=[]
    monkeypatch.setattr(c,'_request',fake_result(GDELT,calls))
    r=go(c.gdelt_coverage('Ukraine'))
    assert calls[0][0]==c._GDELT
    assert calls[0][1]=={'query':'"Ukraine"','mode':'artlist','format':'json','maxrecords':15,'timespan':'14d'}
    assert r['findings'][0]['type']=='Document'
    assert r['findings'][0]['sourceUrl']=='https://news.example.com/story'
    assert r['findings'][0]['externalId'].startswith('GDELT-DOC:')
    assert 'not' in r['notice'].lower() and 'events' in r['notice']
    assert r['findings'][0]['confidence']=='Unverified'


@pytest.mark.parametrize('url', ['http://example.com/a','https://127.0.0.1/a','https://localhost/x',
                                 'https://intranet.internal/a','https://user:password@example.com/a',
                                 'https://example.com:8443/a','https://example.com\\evil/a',
                                 'javascript:alert(1)','https://10.0.0.1/b'])
def test_gdelt_blocks_unsafe_article_links(url):
    assert c._public_article_url(url)==''


def test_gdelt_deduplicates_and_rejects_untrusted_links():
    rows=[GDELT['articles'][0],GDELT['articles'][0],
          {'url':'https://127.0.0.1/private','title':'Sensitive'},
          {'url':'https://news.example.com/story2','title':'<img src=x>Valid news'}]
    items=c._gdelt_articles({'articles':rows})
    assert len(items)==2
    assert 'img' not in items[1]['label']
    assert items[0]['externalId'] != items[1]['externalId']


@pytest.mark.parametrize('endpoint', ['http://ucdpapi.pcr.uu.se/api/gedevents/26.1',
                                      'https://acleddata.com/oauth/token',
                                      'https://attacker.invalid/api',
                                      'https://ucdpapi.pcr.uu.se/api/gedevents/25.1'])
def test_fixed_destination_allowlist(endpoint):
    with pytest.raises(ValueError):
        go(c._request(endpoint,params={}))


def test_http_error_redirection_and_limit(monkeypatch):
    real=httpx.AsyncClient
    for code, expected in [(301,502),(401,503),(403,503),(429,429),(503,502)]:
        monkeypatch.setattr(c.httpx,'AsyncClient',lambda *a, status=code,**kw:
            real(*a,**kw,transport=httpx.MockTransport(lambda req:httpx.Response(status))))
        with pytest.raises(HTTPException) as e:
            go(c._request(c._GDELT,params={}))
        assert e.value.status_code==expected


def test_http_no_redirect_proxy_or_secret_in_url(monkeypatch):
    real=httpx.AsyncClient
    captured=[]
    def factory(*args,**kwargs):
        captured.append(kwargs)
        def reply(req):
            assert req.url.host == 'ucdpapi.pcr.uu.se'
            assert req.headers.get('x-ucdp-access-token')=='secret-should-not-log'
            assert 'secret-should-not-log' not in str(req.url)
            return httpx.Response(200, json={'Result':[]})
        return real(*args,**kwargs,transport=httpx.MockTransport(reply))
    monkeypatch.setattr(c.httpx,'AsyncClient',factory)
    assert go(c._request(c._UCDP,params={'Country':369},headers={'x-ucdp-access-token':'secret-should-not-log'}))=={'Result':[]}
    assert captured[0]['trust_env'] is False and captured[0]['follow_redirects'] is False


def test_http_rejects_oversize_malformed_json(monkeypatch):
    real=httpx.AsyncClient
    for content in [b'x'*(c._MAX_BODY+1),b'not json',b'[]']:
        monkeypatch.setattr(c.httpx,'AsyncClient',lambda *a, raw=content,**kw:
            real(*a,**kw,transport=httpx.MockTransport(lambda req:httpx.Response(200,content=raw))))
        with pytest.raises(HTTPException) as e:
            go(c._request(c._GDELT,params={}))
        assert e.value.status_code==502


def test_hub_manifest_availability_review_and_provider_accounting(monkeypatch):
    import app
    needed=('provider_usage','censys_platform','commercial_intelligence','infrastructure_expansion',
            'infrastructure_intel','intelligence_sources','osint_transforms','shodan_intelligence',
            'social_intel','spiderfoot_intelligence','securitytrails_history','threat_intelligence',
            'corporate_compliance')
    for name in needed:
        if not hasattr(app,name):
            fake=types.ModuleType('app.'+name)
            monkeypatch.setattr(app,name,fake,raising=False)
            monkeypatch.setitem(sys.modules,'app.'+name,fake)
    pu=app.provider_usage
    reservations=[]
    monkeypatch.setattr(pu,'reserve',lambda p:reservations.append(p),raising=False)
    monkeypatch.setattr(pu,'summary',lambda **kw:{},raising=False)
    spec=importlib.util.spec_from_file_location('app._v0352_test_hub',ROOT/'app/transform_hub.py')
    hub=importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules,spec.name,hub)
    spec.loader.exec_module(hub)
    ids={'ucdp_ged_country_events','acled_country_events','gdelt_news_coverage'}
    assert ids<=set(hub.ADAPTERS)
    assert hub.ADAPTERS['ucdp_ged_country_events'].manifest.secrets==('ATLAS_UCDP_API_TOKEN',)
    assert hub.ADAPTERS['acled_country_events'].manifest.secrets==('ATLAS_ACLED_ACCESS_TOKEN',)
    assert hub.ADAPTERS['gdelt_news_coverage'].manifest.cost=='public'
    assert {'un_digital_library_documents','reliefweb_humanitarian_reports','wayback_capture_history',
            'spiderfoot_completed','shodan_host','censys_host','opencorporates_company_search'}<=set(hub.ADAPTERS)
    monkeypatch.delenv('ATLAS_UCDP_API_TOKEN',raising=False)
    with pytest.raises(HTTPException) as e:
        go(hub.execute('ucdp_ged_country_events','Place','Ukraine',project_id='p1',node_id='n1'))
    assert e.value.status_code==503 and not reservations
    monkeypatch.setattr(c,'gdelt_coverage',lambda value: fake_async({'provider':'GDELT DOC','findings':[
        {'type':'Document','label':'Publisher report','sourceUrl':'https://news.example.com/story',
         'relation':'mentioned in coverage','confidence':'Unverified'}]}))
    r=go(hub.execute('gdelt_news_coverage','Place','Ukraine',project_id='p1',node_id='n1'))
    assert r['reviewRequired'] is True and r['graphModified'] is False and r['findingCount']==1
    assert reservations==['gdelt']
    with pytest.raises(HTTPException) as e:
        go(hub.execute('gdelt_news_coverage','IP Address','1.1.1.1',project_id='p1',node_id='n1'))
    assert e.value.status_code==422


def fake_async(value):
    async def run(): return value
    return run()


def test_release_version_is_forward_compatible():
    from app.version import VERSION
    assert tuple(map(int, VERSION.split('.'))) >= (0,35,2)
