"""Offline v0.35.1 UN Digital Library and ReliefWeb discovery contracts."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import types

import httpx
import pytest
from fastapi import HTTPException
from app import official_documents_intelligence as doc

ROOT = Path(__file__).resolve().parents[1]


def go(awaitable):
    return asyncio.run(awaitable)


UN_XML = '''<?xml version="1.0" encoding="utf-8"?>
<collection xmlns="http://www.loc.gov/MARC21/slim">
  <record><controlfield tag="001">4100001</controlfield>
    <datafield tag="245"><subfield code="a">Report on regional developments</subfield></datafield>
    <datafield tag="191"><subfield code="a">S/2026/123</subfield></datafield>
    <datafield tag="110"><subfield code="a">United Nations Secretary-General</subfield></datafield>
    <datafield tag="269"><subfield code="a">2026-10-01</subfield></datafield>
  </record>
  <record><controlfield tag="001">4100002</controlfield>
    <datafield tag="245"><subfield code="a">Situation report</subfield></datafield></record>
</collection>'''
RW_JSON = {'data': [
    {'id': 4033100, 'fields': {'title': 'Humanitarian situation update',
      'url': 'https://malicious.example/ignore',
      'date': {'created': '2026-09-02T12:00:00+00:00', 'original': '2026-09-01T12:00:00+00:00'},
      'source': [{'name': 'United Nations Office for the Coordination of Humanitarian Affairs'}],
      'primary_country': {'name': 'Example Country'}}},
    {'id': 4033101, 'fields': {'title': 'Needs assessment', 'source':[{'name':'NGO X'}]}},
]}


@pytest.mark.parametrize('value', ['Example Country', 'United Nations', 'S/RES/1325 (2000)',
                                  'Floods in coastal areas', 'Україна'])
def test_valid_saved_entity_labels(value):
    assert doc._topic(value) == value


@pytest.mark.parametrize('value', ['', ' a', 'abcd ', 'x', '<script>', 'abc\nother', 'abc\tother',
                                  'x'*111, 'document\\path', '   ', '___'])
def test_reject_invalid_labels(value):
    with pytest.raises(HTTPException) as e:
        doc._topic(value)
    assert e.value.status_code == 422


def test_un_marcxml_bibliography_and_provenance(monkeypatch):
    calls=[]
    async def fake(url, *, params=None, payload=None):
        calls.append((url,params,payload));return UN_XML
    monkeypatch.setattr(doc, '_request', fake)
    r=go(doc.un_digital_library('Example Country'))
    assert len(calls)==1 and calls[0][0]==doc._UN_SEARCH
    assert calls[0][1]['of']=='xm' and calls[0][1]['rg']=='12'
    assert 'ap' in calls[0][1] and calls[0][2] is None
    assert r['provider']=='UN Digital Library' and r['status']=='found'
    assert len(r['findings'])==2
    f=r['findings'][0]
    assert f['type']=='Document' and f['confidence']=='Unverified'
    assert f['sourceUrl']=='https://digitallibrary.un.org/record/4100001'
    assert f['externalId']=='UN-DL:4100001'
    assert 'S/2026/123' in f['citation']
    assert '2026-10-01' in f['notes']
    assert 'not' in r['notice'] and 'PDF' in r['notice']


def test_un_missing_title_duplicate_and_forged_id(monkeypatch):
    xml='''<collection><record><controlfield tag="001">1</controlfield><datafield tag="245"><subfield code="a">Valid</subfield></datafield></record>
      <record><controlfield tag="001">1</controlfield><datafield tag="245"><subfield code="a">Duplicate</subfield></datafield></record>
      <record><controlfield tag="001">2/../private</controlfield><datafield tag="245"><subfield code="a">Bad</subfield></datafield></record>
      <record><controlfield tag="001">3</controlfield></record></collection>'''
    monkeypatch.setattr(doc, '_request', lambda *a,**kw: _async(xml))
    r=go(doc.un_digital_library('Example Country'))
    assert len(r['findings'])==1
    assert r['findings'][0]['sourceUrl'].endswith('/1')


def test_un_bounded_records(monkeypatch):
    records=''.join(f'<record><controlfield tag="001">{100+i}</controlfield><datafield tag="245"><subfield code="a">Title {i}</subfield></datafield></record>' for i in range(20))
    monkeypatch.setattr(doc,'_request',lambda *a,**kw:_async('<collection>'+records+'</collection>'))
    r=go(doc.un_digital_library('Example Country'))
    assert len(r['findings'])==12


@pytest.mark.parametrize('xml', ['not xml', '{}', '<record/>', '<!DOCTYPE a [<!ENTITY x "bad">]><collection/>'])
def test_un_reject_malformed_or_dtd(monkeypatch,xml):
    monkeypatch.setattr(doc,'_request',lambda *a,**kw:_async(xml))
    with pytest.raises(HTTPException) as exc:
        go(doc.un_digital_library('Example Country'))
    assert exc.value.status_code==502


def test_un_no_results(monkeypatch):
    monkeypatch.setattr(doc,'_request',lambda *a,**kw:_async('<collection></collection>'))
    r=go(doc.un_digital_library('Example Country'))
    assert r['status']=='no_results' and not r['findings']


def _async(value):
    async def run(): return value
    return run()


def test_reliefweb_requires_approved_appname(monkeypatch):
    monkeypatch.delenv('ATLAS_RELIEFWEB_APPNAME', raising=False)
    with pytest.raises(HTTPException) as exc:
        go(doc.reliefweb_reports('Example Country'))
    assert exc.value.status_code==503
    for value in ['your_appname','bad space', 'a', 'a&bad=1', 'https://example.com']:
        monkeypatch.setenv('ATLAS_RELIEFWEB_APPNAME', value)
        with pytest.raises(HTTPException):
            go(doc.reliefweb_reports('Example Country'))


def test_reliefweb_metadata_date_and_no_untrusted_links(monkeypatch):
    monkeypatch.setenv('ATLAS_RELIEFWEB_APPNAME','AtlasResearch_approved_v1')
    calls=[]
    async def fake(url, *, params=None, payload=None):
        calls.append((url,params,payload));return json.dumps(RW_JSON)
    monkeypatch.setattr(doc,'_request',fake)
    r=go(doc.reliefweb_reports('Example Country'))
    assert calls==[(doc._RELIEFWEB,{'appname':'AtlasResearch_approved_v1'},
                    {'query':{'value':'Example Country','operator':'AND'},'profile':'list',
                     'limit':12,'offset':0,'sort':['date:desc']})]
    assert r['provider']=='ReliefWeb' and len(r['findings'])==2
    f=r['findings'][0]
    assert f['sourceUrl']=='https://reliefweb.int/node/4033100'
    assert f['externalId']=='ReliefWeb:4033100'
    assert f['type']=='Document' and f['confidence']=='Unverified'
    assert '2026-09-01' in f['notes']
    assert 'United Nations Office' in f['citation']
    assert 'malicious.example' not in str(r)


def test_reliefweb_reject_bad_shape_and_duplicate(monkeypatch):
    monkeypatch.setenv('ATLAS_RELIEFWEB_APPNAME','AtlasResearch_approved_v1')
    for raw in ['{bad', '[]', '{}', json.dumps({'data': {}})]:
        monkeypatch.setattr(doc,'_request',lambda *a,**kw:_async(raw))
        with pytest.raises(HTTPException) as exc:
            go(doc.reliefweb_reports('Example Country'))
        assert exc.value.status_code==502
    rows={'data':[RW_JSON['data'][0], RW_JSON['data'][0],
                  {'id':'../../secret','fields':{'title':'Bad'}},
                  {'id':99,'fields':{'title':'  '}}]}
    monkeypatch.setattr(doc,'_request',lambda *a,**kw:_async(json.dumps(rows)))
    r=go(doc.reliefweb_reports('Example Country'))
    assert len(r['findings'])==1


def test_reliefweb_empty_result(monkeypatch):
    monkeypatch.setenv('ATLAS_RELIEFWEB_APPNAME','AtlasResearch_approved_v1')
    monkeypatch.setattr(doc,'_request',lambda *a,**kw:_async('{"data":[]}'))
    r=go(doc.reliefweb_reports('Example Country'))
    assert r['status']=='no_results'


@pytest.mark.parametrize('endpoint', ['http://api.reliefweb.int/v2/reports',
                                      'https://api.reliefweb.int/v2/reports/1',
                                      'https://evil.example/path',
                                      'https://digitallibrary.un.org/record/4100001'])
def test_request_rejects_unknown_target(endpoint):
    with pytest.raises(ValueError):
        go(doc._request(endpoint))


def test_network_no_redirect_and_response_size_limit(monkeypatch):
    real=httpx.AsyncClient
    seen=[]
    def make_client(*args,**kw):
        seen.append(kw)
        def fake(req):
            if req.url.host=='digitallibrary.un.org':
                return httpx.Response(302,headers={'Location':'http://127.0.0.1/admin'})
            return httpx.Response(200, content=b'x'*(doc._MAX_BODY+1))
        return real(*args,**kw,transport=httpx.MockTransport(fake))
    monkeypatch.setattr(doc.httpx,'AsyncClient',make_client)
    with pytest.raises(HTTPException) as a:
        go(doc._request(doc._UN_SEARCH))
    with pytest.raises(HTTPException) as b:
        go(doc._request(doc._RELIEFWEB,params={'appname':'approved'},payload={}))
    assert a.value.status_code==b.value.status_code==502
    assert all(s['trust_env'] is False and s['follow_redirects'] is False for s in seen)


def test_network_rate_limit_and_auth_error(monkeypatch):
    real=httpx.AsyncClient
    for status, expected in ((429,429),(401,503),(403,503),(500,502)):
        monkeypatch.setattr(doc.httpx,'AsyncClient',
            lambda *a,st=status,**kw: real(*a,**kw,transport=httpx.MockTransport(lambda req:httpx.Response(st))))
        with pytest.raises(HTTPException) as exc:
            go(doc._request(doc._RELIEFWEB,params={'appname':'approved'},payload={}))
        assert exc.value.status_code==expected


def test_hub_registration_permission_and_normalization(monkeypatch):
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
    monkeypatch.setattr(pu,'reserve',lambda p: reservations.append(p),raising=False)
    monkeypatch.setattr(pu,'summary',lambda **kw:{},raising=False)
    spec=importlib.util.spec_from_file_location('app._v0351_test_hub',ROOT/'app/transform_hub.py')
    hub=importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules,spec.name,hub)
    spec.loader.exec_module(hub)
    assert {'un_digital_library_documents','reliefweb_humanitarian_reports',
            'wayback_capture_history','commoncrawl_capture_index','ripestat','shodan_internetdb',
            'spiderfoot_completed','censys_host','opencorporates_company_search'}<=set(hub.ADAPTERS)
    assert hub.ADAPTERS['un_digital_library_documents'].manifest.cost=='public'
    assert hub.ADAPTERS['reliefweb_humanitarian_reports'].manifest.secrets==('ATLAS_RELIEFWEB_APPNAME',)
    monkeypatch.delenv('ATLAS_RELIEFWEB_APPNAME',raising=False)
    assert hub.availability(hub.ADAPTERS['reliefweb_humanitarian_reports'])[1] is False
    with pytest.raises(HTTPException) as exc:
        go(hub.execute('reliefweb_humanitarian_reports','Place','Example Country',project_id='p',node_id='n'))
    assert exc.value.status_code==503 and not reservations
    async def fake(query):
        return {'provider':'UN Digital Library','findings':[
          {'type':'Document','label':'Example UN report','relation':'related document',
           'sourceUrl':'https://digitallibrary.un.org/record/4100001','confidence':'Unverified'}]}
    monkeypatch.setattr(doc,'un_digital_library',fake)
    r=go(hub.execute('un_digital_library_documents','Place','Example Country',project_id='p',node_id='n'))
    assert r['reviewRequired'] is True and r['graphModified'] is False
    assert r['transformId']=='un_digital_library_documents'
    assert r['findingCount']==1 and r['findings'][0]['confidence']=='Unverified'
    assert reservations==['un_digital_library']
    with pytest.raises(HTTPException) as exc:
        go(hub.execute('un_digital_library_documents','IP Address','1.1.1.1',project_id='p',node_id='n'))
    assert exc.value.status_code==422


def test_release_version_and_no_migration():
    from app.version import VERSION
    assert tuple(map(int,VERSION.split('.'))) >= (0,35,1)
    assert not (ROOT/'alembic/versions/0028_official_documents.py').exists()
