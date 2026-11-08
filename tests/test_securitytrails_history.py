"""v0.34.2.2 offline SecurityTrails DNS history tests (no external calls)."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi import HTTPException

from app import securitytrails_history as st, transform_hub as hub


A_DATA = {
    'hostname': 'example.org', 'type': 'a/ipv4', 'pages': 3,
    'records': [
        {'first_seen':'2019-03-01', 'last_seen':'2020-04-30',
         'values':[{'ip':'8.8.8.8','ip_count':4}, {'ip':'10.0.0.1'},
                   {'ip':'2001:4860:4860::8888'}, {'ip':'8.8.8.8'}]},
        {'first_seen':'2020-05-01','last_seen':'2020-06-01', 'values':[{'ip':'1.1.1.1'}]},
        {'first_seen':'2020-06-01','last_seen':'2020-01-01', 'values':[{'ip':'9.9.9.9'}]},
    ],
}


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setenv('ATLAS_SECURITYTRAILS_API_KEY', 'test_securitytrails_key')
    monkeypatch.delenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', raising=False)
    monkeypatch.delenv('ATLAS_DISABLED_CONNECTORS', raising=False)


def mock_api(monkeypatch, *, rr='a', domain='example.org', data=None, status=200,
             content=None, error=None):
    original = httpx.AsyncClient
    requested = []
    def handler(request):
        requested.append(request)
        assert request.method == 'GET'
        assert request.url.scheme == 'https'
        assert request.url.host == 'api.securitytrails.com'
        assert request.url.path == f'/v1/history/{domain}/dns/{rr}'
        assert str(request.url.params) == 'page=1'
        assert request.headers.get('APIKEY') == 'test_securitytrails_key'
        if error:
            raise error
        if content is not None:
            return httpx.Response(status, content=content)
        return httpx.Response(status, json=data if data is not None else A_DATA)
    monkeypatch.setattr(st.httpx, 'AsyncClient', lambda **kw:
                        original(transport=httpx.MockTransport(handler), **kw))
    return requested


@pytest.mark.parametrize('value', [
    '', 'localhost', 'localhost.local', 'example.internal', 'http://example.org',
    'https://example.org', 'example.org/path', 'example.org:443', 'example.org ',
    ' example.org', '*.example.org', 'a..example.org', 'a_example.org',
    'example.org.', '-name.example.org', 'x'*64+'.org', 'foo.123',
    'example.org\n', 'example.org?apikey=secret', 'münchen.de', '127.0.0.1',
])
def test_reject_invalid_domain(value):
    with pytest.raises(HTTPException) as error:
        st._domain(value)
    assert error.value.status_code == 422


@pytest.mark.parametrize('value, normalized', [
    ('example.org', 'example.org'), ('WWW.Example.ORG', 'www.example.org'),
    ('xn--mnchen-3ya.de', 'xn--mnchen-3ya.de'),
])
def test_accept_domain(value, normalized):
    assert st._domain(value) == normalized


@pytest.mark.parametrize('rr', ['a', 'aaaa', 'mx', 'ns'])
@pytest.mark.asyncio
async def test_one_request_exact_fixed_host_per_record_type(monkeypatch, rr):
    values = {'a':[{'ip':'8.8.8.8'}], 'aaaa':[{'ip':'2001:4860:4860::8888'}],
              'mx':[{'exchange':'mx.example.net', 'priority':10}],
              'ns':[{'nameserver':'ns1.example.net.'}]}
    data = {'type':rr,'hostname':'example.org','pages':1,'records':[
        {'first_seen':'2020-01-01','last_seen':'2021-01-01','values':values[rr]}]}
    calls = mock_api(monkeypatch, rr=rr, data=data)
    result = await st.history('example.org', rr)
    assert len(calls) == 1
    assert len(result['findings']) == 1
    finding = result['findings'][0]
    assert finding['confidence'] == 'Unverified'
    assert finding['citation'] and '2020-01-01' in finding['citation']
    assert '2021-01-01' in finding['citation']
    assert finding['sourceUrl'] == f'https://api.securitytrails.com/v1/history/example.org/dns/{rr}?page=1'
    assert 'test_securitytrails_key' not in json.dumps(result)
    assert 'one read-only' in result['notice'].lower()
    assert 'first page only' in result['notice']
    assert 'no active dns scan' in result['notice'].lower()
    assert finding['type'] == ('IP Address' if rr in {'a','aaaa'} else 'Domain')


@pytest.mark.asyncio
async def test_a_history_observations_dedup_invalid_dates_and_partial_pages(monkeypatch):
    calls = mock_api(monkeypatch)
    result = await st.history('example.org', 'a')
    assert len(calls) == 1
    assert {f['label'] for f in result['findings']} == {'8.8.8.8', '1.1.1.1'}
    assert len(result['findings']) == 2
    assert '3 page(s)' in result['notice']
    assert 'other pages are not fetched' in result['notice'].lower()
    assert all(f['externalId'].startswith('st:a:') for f in result['findings'])
    assert all('ownership' in f['notes'] for f in result['findings'])


def test_duplicate_observations_with_different_intervals_preserved():
    data = {'records':[
        {'first_seen':'2020-01-01','last_seen':'2021-01-01','values':[{'ip':'8.8.8.8'}]},
        {'first_seen':'2022-01-01','last_seen':'2023-01-01','values':[{'ip':'8.8.8.8'}]},
    ]}
    found,_ = st._parse('example.org','a',data)
    assert len(found) == 2
    assert len({f['externalId'] for f in found}) == 2


@pytest.mark.parametrize('rr,raw', [
    ('a', {'ip':'2001:4860:4860::8888'}),
    ('aaaa', {'ip':'8.8.8.8'}),
    ('a', {'ip':'10.0.0.1'}),
    ('aaaa', {'ip':'fc00::1'}),
    ('mx', {'exchange':'http://bad.example.org'}),
    ('ns', {'nameserver':'*.example.org'}),
    ('mx', {'hostname':'x.com/path'}),
    ('ns', {'value':'bad@domain.org'}),
    ('ns', {'value':42}),
])
def test_invalid_rr_values_are_not_candidates(rr, raw):
    assert st._rr_value(raw, rr) is None


def test_capped_candidates_and_total_pages_visible():
    data = {'pages':10,'records':[{
        'first_seen':'2020-01-01','last_seen':'2021-01-01',
        'values':[{'ip':f'8.8.{i//254}.{1+i%254}'} for i in range(100)]}]}
    findings, notice = st._parse('example.org','a',data)
    assert len(findings) == st.MAX_FINDINGS
    assert 'capped' in notice.lower() and '10 page(s)' in notice


@pytest.mark.parametrize('data', [
    [], {}, {'records':None}, {'records':{}}, {'records':[],'pages':-1},
    {'records':[],'pages':True}, {'records':[],'type':'aaaa'},
    {'records':[],'hostname':'other.org'}, {'records':[],'domain':'other.org'},
])
def test_malformed_or_mismatching_payload_rejected(data):
    with pytest.raises(HTTPException) as error:
        st._parse('example.org','a',data)
    assert error.value.status_code == 502


@pytest.mark.asyncio
@pytest.mark.parametrize('status, expected', [
    (401,503), (402,503), (403,403), (409,503), (429,429),
    (500,502), (503,503), (302,502), (400,502),
])
async def test_http_error_mapping_no_secret(monkeypatch,status,expected):
    calls = mock_api(monkeypatch, status=status)
    with pytest.raises(HTTPException) as error:
        await st.history('example.org', 'a')
    assert error.value.status_code == expected
    assert len(calls)==1
    assert 'test_securitytrails_key' not in str(error.value.detail)


@pytest.mark.asyncio
async def test_404_ambiguous_and_no_auto_import(monkeypatch):
    mock_api(monkeypatch,status=404)
    result = await st.history('example.org','a')
    assert result['findings'] == []
    assert 'entitlement' in result['notice'].lower()


@pytest.mark.asyncio
@pytest.mark.parametrize('content', [b'{broken', b'[]', b'null', b'{}'])
async def test_response_shape_handled(monkeypatch,content):
    mock_api(monkeypatch,content=content)
    with pytest.raises(HTTPException) as error:
        await st.history('example.org','a')
    assert error.value.status_code == 502


@pytest.mark.asyncio
async def test_response_size_limit(monkeypatch):
    mock_api(monkeypatch,content=b' '*(st.MAX_RESPONSE_BYTES+1))
    with pytest.raises(HTTPException) as error:
        await st.history('example.org','a')
    assert error.value.status_code == 502


@pytest.mark.asyncio
async def test_transport_error_redacted(monkeypatch):
    mock_api(monkeypatch,error=httpx.ConnectError('test_securitytrails_key leaked'))
    with pytest.raises(HTTPException) as error:
        await st.history('example.org','a')
    assert error.value.status_code==502
    assert 'test_securitytrails_key' not in str(error.value.detail)


@pytest.mark.parametrize('key', ['', 'your_api_key', 'replace_me', 'example_key', 'secret\nkey', 'foo bar'])
def test_bad_credentials_refused(key,monkeypatch):
    monkeypatch.setenv('ATLAS_SECURITYTRAILS_API_KEY',key)
    with pytest.raises(HTTPException) as error:
        st._key()
    assert error.value.status_code==503


@pytest.mark.asyncio
async def test_unsupported_record_type_rejected_before_network(monkeypatch):
    with pytest.raises(HTTPException) as error:
        await st.history('example.org','txt')
    assert error.value.status_code==422


def test_registry_keeps_existing_providers_and_types():
    assert {'ripestat','rdap','ct_issuance_context','rpki_origin_validation','censys_host',
            'censys_certificate','shodan_internetdb','shodan_host', 'spiderfoot_completed',
            'virustotal','urlscan','otx'} <= set(hub.ADAPTERS)
    expected = {'a':('IP Address',), 'aaaa':('IP Address',),
                'mx':('Domain',), 'ns':('Domain',)}
    for rr, outputs in expected.items():
        item = hub.ADAPTERS[f'securitytrails_{rr}_history'].manifest
        assert item.secrets == ('ATLAS_SECURITYTRAILS_API_KEY',)
        assert item.cost == 'billable' and item.input_types == ('Domain',)
        assert item.output_types == outputs
    assert hub.catalog()['execution'] == 'server-installed-only'


@pytest.mark.asyncio
async def test_hub_global_gate_and_explicit_consent(monkeypatch):
    with pytest.raises(HTTPException) as error:
        await hub.execute('securitytrails_a_history','Domain','example.org',
            project_id='p',node_id='n',allow_paid=True)
    assert error.value.status_code == 403
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    with pytest.raises(HTTPException) as error:
        await hub.execute('securitytrails_a_history','Domain','example.org',
            project_id='p',node_id='n')
    assert error.value.status_code == 422
    async def fake(value,record_type):
        assert value=='example.org' and record_type=='a'
        return {'provider':'SecurityTrails', 'findings':[{
            'type':'IP Address','label':'8.8.8.8','relation':'historical A observation',
            'confidence':'Unverified','sourceUrl':st._source('example.org','a'),
            'citation':'first seen 2019-01-01; last seen 2020-01-01',
            'externalId':'st:a:unit','notes':'not evidence of current hosting'}]}
    monkeypatch.setattr(st,'history',fake)
    result = await hub.execute('securitytrails_a_history','Domain','example.org',
        project_id='p',node_id='n',allow_paid=True)
    assert result['reviewRequired'] and not result['graphModified']
    assert result['findingCount']==1 and result['status']=='found'
    assert result['findings'][0]['confidence']=='Unverified'


@pytest.mark.asyncio
async def test_hub_wrong_node_type_disabled_secret_and_allow_paid_misuse(monkeypatch):
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS','1')
    with pytest.raises(HTTPException) as error:
        await hub.execute('securitytrails_a_history','IP Address','8.8.8.8',
                          project_id='p',node_id='n',allow_paid=True)
    assert error.value.status_code == 422
    monkeypatch.setenv('ATLAS_DISABLED_CONNECTORS','securitytrails')
    with pytest.raises(HTTPException) as error:
        await hub.execute('securitytrails_a_history','Domain','example.org',
                          project_id='p',node_id='n',allow_paid=True)
    assert error.value.status_code == 403
    monkeypatch.delenv('ATLAS_DISABLED_CONNECTORS')
    monkeypatch.delenv('ATLAS_SECURITYTRAILS_API_KEY')
    with pytest.raises(HTTPException) as error:
        await hub.execute('securitytrails_a_history','Domain','example.org',
                          project_id='p',node_id='n',allow_paid=True)
    assert error.value.status_code == 503


def test_availability_does_not_reveal_key(monkeypatch):
    item = hub.ADAPTERS['securitytrails_ns_history']
    monkeypatch.setenv('ATLAS_SECURITYTRAILS_API_KEY','test_securitytrails_key')
    _,configured,reason=hub.availability(item)
    assert configured and 'disabled' in reason.lower()
    assert 'test_securitytrails_key' not in str(hub.catalog())
