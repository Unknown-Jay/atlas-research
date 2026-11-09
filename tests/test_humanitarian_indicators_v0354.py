"""Offline v0.35.4 contract, safety and provenance tests; no live API calls."""
import asyncio
import os

import httpx
import pytest
from fastapi import HTTPException
from app import humanitarian_indicators as h


def run(coro):
    return asyncio.run(coro)


@pytest.mark.parametrize('value,expected', [
    ('Ukraine','UKR'), ('ISO3 UKR','UKR'), ('SDN','SDN'),
    ('South Sudan','SSD'), ('Mali','MLI'), ('Afghanistan','AFG')])
def test_exact_country(value, expected):
    assert h.country_code(value) == expected


@pytest.mark.parametrize('value', ['Kiev', 'US', 'USSR', '<script>', 'ukraine ',
                                   'foo.com', 'SUDAN: xxx', 'A/B', '', ' ', 'Ukraine\n'])
def test_country_rejects_unverified_place(value):
    with pytest.raises(HTTPException) as err:
        h.country_code(value)
    assert err.value.status_code == 422


def test_worldbank_coded_country_and_reported_period():
    raw = [{'page': 1}, [
        {'countryiso3code':'UKR','date':'2024','indicator':{'id':'SP.POP.TOTL'}, 'value':38000000},
        {'countryiso3code':'RUS','date':'2024','indicator':{'id':'SP.POP.TOTL'}, 'value':123},
        {'countryiso3code':'UKR','date':'2024','indicator':{'id':'SP.POP.TOTL'}, 'value':38000000},
        {'countryiso3code':'UKR','date':'2024','indicator':{'id':'NY.GDP.PCAP.CD'},'value':3200.42},
        {'countryiso3code':'UKR','date':'2024','indicator':{'id':'FP.CPI.TOTL.ZG'},'value':-2.5},
        {'countryiso3code':'UKR','date':'2024','indicator':{'id':'unknown'},'value':10},
    ]]
    out = h.parse_worldbank(raw, 'UKR')
    assert len(out) == 3
    assert out[0]['externalId'] == 'WB:UKR:SP.POP.TOTL:2024'
    assert 'World Bank' in out[0]['citation']
    assert all(x['confidence']=='Unverified' for x in out)
    assert all(x['sourceUrl'].startswith('https://data.worldbank.org/indicator/') for x in out)
    assert all(x['type']=='Document' for x in out)
    assert any('Inflation' in x['label'] and '-2.5' in x['notes'] for x in out)


def test_worldbank_no_guess_or_negative():
    for raw in (None, {}, ['unexpected'], [None, {'x': 'y'}]):
        with pytest.raises(HTTPException):
            h.parse_worldbank(raw, 'UKR')
    assert not h.parse_worldbank([{}, [{'countryiso3code':'UKR','date':'2020',
        'indicator':{'id':'SP.POP.TOTL'},'value':-1}]], 'UKR')


def test_hdx_no_aggregation_and_sensitive_identifier_not_in_urls():
    rows = [
        {'location_code':'SDN','population':1000,'sector_name':'Health',
         'population_status':'INN','reference_period_end':'2025-12-31'},
        {'location_code':'SDN','population':2000,'sector_name':'Nutrition',
         'population_status':'INN','reference_period_end':'2025-12-31'},
        {'location_code':'SSD','population':9000,'sector_name':'Health',
         'population_status':'INN','reference_period_end':'2025-12-31'},
    ]
    results = h.parse_hdx(rows, 'SDN')
    assert len(results)==2
    assert all('Do not sum' in x['notes'] for x in results)
    assert all(x['sourceUrl']=='https://data.humdata.org/' for x in results)


def test_hdx_requires_identifier(monkeypatch):
    monkeypatch.delenv('ATLAS_HDX_APP_IDENTIFIER', raising=False)
    with pytest.raises(HTTPException) as err:
        run(h.hdx_humanitarian_needs('Sudan'))
    assert err.value.status_code == 503


def test_unhcr_country_population_definition_and_period():
    body={'data':[{'ref_area_adm0':'COL','ref_area_adm0_label':'Colombia',
            'pop_type':'REF_UNHCR','time_period':'2025-12','obs_value':1464},
            {'ref_area_adm0':'COL','pop_type':'ASY','time_period':'2025-12','obs_value':9},
            {'ref_area_adm0':'VEN','pop_type':'REF_UNHCR','time_period':'2025-12','obs_value':2}]}
    records=h.parse_unhcr(body,'COL')
    assert len(records)==1
    assert 'not a count of all displaced' in records[0]['notes'].lower() or 'NOT a count of all displaced' in records[0]['notes']
    assert records[0]['externalId']=='UNHCR:PopStatsOfficial:REF_UNHCR:COL:2025-12'


def test_unhcr_requires_expected_envelope():
    with pytest.raises(HTTPException) as err:
        h.parse_unhcr({'error': 'bad'}, 'COL')
    assert err.value.status_code == 502


@pytest.mark.parametrize('status,expected', [(302,502),(429,429),(403,503),(500,502)])
def test_provider_response_failure_no_redirect(monkeypatch,status,expected):
    requests=[]
    class FakeClient:
        def __init__(self,**kwargs):
            assert kwargs['follow_redirects'] is False
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def get(self,url,params,headers):
            requests.append((url,params))
            return httpx.Response(status,request=httpx.Request('GET',url),content=b'{}')
    monkeypatch.setattr(h.httpx,'AsyncClient',FakeClient)
    with pytest.raises(HTTPException) as err:
        run(h._json(h._UNHCR,{}))
    assert err.value.status_code == expected
    assert len(requests)==1


def test_oversized_provider_response_rejected(monkeypatch):
    class FakeClient:
        def __init__(self,**kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self,*args): pass
        async def get(self,url,params,headers):
            return httpx.Response(200,request=httpx.Request('GET',url),content=b' '*500001)
    monkeypatch.setattr(h.httpx,'AsyncClient',FakeClient)
    with pytest.raises(HTTPException) as err:
        run(h._json(h._UNHCR,{}))
    assert err.value.status_code == 502


def test_bounded_one_request_worldbank(monkeypatch):
    calls=[]
    async def fake(url,params,headers=None):
        calls.append((url,params))
        return [{},[{'countryiso3code':'UKR','date':'2023','indicator':{'id':'SP.POP.TOTL'},'value':123}]]
    monkeypatch.setattr(h,'_json',fake)
    result=run(h.worldbank_structural('Ukraine'))
    assert len(calls)==1 and calls[0][1]['source']=='2'
    assert result['status']=='found' and result['findings'][0]['confidence']=='Unverified'
    assert result['checkedAt'].endswith('Z')


def test_bounded_one_request_hdx_and_no_key_in_result(monkeypatch):
    calls=[]
    monkeypatch.setenv('ATLAS_HDX_APP_IDENTIFIER','private-app-identifier')
    async def fake(url,params,headers=None):
        calls.append((url,params))
        return {'data':[{'location_code':'SDN','population':12,'sector_name':'Health',
                          'population_status':'INN','reference_period_end':'2025-12-31'}]}
    monkeypatch.setattr(h,'_json',fake)
    response=run(h.hdx_humanitarian_needs('ISO3 SDN'))
    assert len(calls)==1
    assert calls[0][1]['app_identifier']=='private-app-identifier'
    assert 'private-app-identifier' not in str(response)


def test_bounded_one_request_unhcr(monkeypatch):
    calls=[]
    async def fake(url,params,headers=None):
        calls.append((url,params))
        return {'data':[{'ref_area_adm0':'UGA','pop_type':'REF_UNHCR',
                          'time_period':'2025-12','obs_value':100}]}
    monkeypatch.setattr(h,'_json',fake)
    result=run(h.unhcr_refugee_population('Uganda'))
    assert len(calls)==1 and calls[0][1]['c[pop_type]']=='REF_UNHCR'
    assert result['findings'][0]['confidence']=='Unverified'


def test_all_output_limits():
    wb=[{'countryiso3code':'UKR','date':str(2000+i),'indicator':{'id':'SP.POP.TOTL'},'value':i}
        for i in range(30)]
    assert len(h.parse_worldbank([{},wb], 'UKR'))==12
    u=[{'ref_area_adm0':'UGA','pop_type':'REF_UNHCR','time_period':str(2000+i),'obs_value':i}
       for i in range(30)]
    assert len(h.parse_unhcr({'data':u}, 'UGA'))==12


def test_module_never_triggers_graph_write_or_provider_url(monkeypatch):
    import inspect
    source=inspect.getsource(h)
    assert not any(x in source for x in ('session.add(', 'db.commit(', 'graph.promote(', 'POST https'))
    assert 'follow_redirects=False' in source
