"""Passive infrastructure snapshot/identity regression tests; offline only."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from app import infrastructure_monitoring as im


@pytest.mark.parametrize('kind,label', [
    ('ct-issuance','http://example.org'), ('ct-issuance','example.org/path'),
    ('ct-issuance','example.org?x=1'), ('rpki-origin','10.0.0.1'),
    ('rpki-origin','127.0.0.1'), ('rpki-origin','https://8.8.8.8'),
])
def test_only_saved_valid_public_targets(kind, label):
    with pytest.raises(HTTPException) as exc:
        im.valid_target(kind, label)
    assert exc.value.status_code == 422


def test_ct_ids_are_stable_unrelated_names_ignored():
    result = im.extract_ct({'findings':[
        {'type':'Dataset','externalId':'crtsh:123', 'citation':'checked 2026-11-09'},
        {'type':'Domain','externalId':'crtsh:123'},
        {'type':'Dataset','externalId':'crtsh:2'},
        {'type':'Dataset','externalId':'crtsh:https://untrusted'},
        {'type':'Dataset','externalId':'other:23'},
        {'type':'Dataset','externalId':'crtsh:123'},
    ]})
    assert result == {'records':['2','123']}


def test_ct_merges_only_additions_no_false_revocation():
    before = {'records':['1','2']}
    next_page = {'records':['2','3']}
    assert im.merge_ct(before, next_page) == {'records':['1','2','3']}
    assert im.merge_ct({'records':['1']}, {'records':[]}) == {'records':['1']}


def test_ct_history_cap_fails_closed():
    with pytest.raises(ValueError, match='bounded history'):
        im.merge_ct({'records':[str(i) for i in range(1,252)]}, {'records':['252']})


def test_rpki_state_can_change_without_inference():
    def finding(state):
        return {'type':'Dataset','externalId':'rpki:8.8.8.0/24:AS15169',
                'label':f'8.8.8.0/24 · AS15169 · RPKI {state}'}
    assert im.extract_rpki({'findings':[finding('valid')]},'8.8.8.8') == {
        'routeOrigins': {'8.8.8.0/24 AS15169':'valid'}}
    assert im.extract_rpki({'findings':[finding('unknown')]},'8.8.8.8') == {
        'routeOrigins': {'8.8.8.0/24 AS15169':'unknown'}}




def test_ipv6_rpki_prefix_and_origin_are_retained():
    row = {'type':'Dataset','externalId':'rpki:2001:4860::/32:AS15169',
           'label':'2001:4860::/32 · AS15169 · RPKI unknown'}
    assert im.extract_rpki({'findings':[row]}, '2001:4860:4860::8888') == {
        'routeOrigins':{'2001:4860::/32 AS15169':'unknown'}}

def test_rpki_rejects_mismatched_and_unusable_observations():
    with pytest.raises(ValueError):
        im.extract_rpki({'findings':[{'type':'Dataset','externalId':'rpki:1.1.1.0/24:AS13335',
                     'label':'1.1.1.0/24 · AS13335 · RPKI valid'}]}, '8.8.8.8')
    with pytest.raises(ValueError):
        im.extract_rpki({'findings':[]},'8.8.8.8')


@pytest.mark.asyncio
async def test_ct_lookup_exact_provider_and_no_timestamps_in_snapshot(monkeypatch):
    calls = []
    async def fake(domain):
        calls.append(domain)
        return {'findings':[{'type':'Dataset','externalId':'crtsh:123',
                             'citation':'retrieved at different times'}]}
    monkeypatch.setattr(im.infrastructure_expansion,'certificate_issuance',fake)
    result, source = await im.lookup('ct-issuance','example.org')
    assert calls == ['example.org']
    assert result == {'records':['123']}
    assert source == 'https://crt.sh/?q=%25.example.org'


@pytest.mark.asyncio
async def test_rpki_lookup_reports_state_not_confidence(monkeypatch):
    async def fake(ip):
        return {'findings':[{'type':'Dataset','externalId':'rpki:8.8.8.0/24:AS15169',
                             'label':'8.8.8.0/24 · AS15169 · RPKI invalid_asn'}]}
    monkeypatch.setattr(im.infrastructure_expansion,'rpki_origin',fake)
    result, source = await im.lookup('rpki-origin','8.8.8.8')
    assert result['routeOrigins'] == {'8.8.8.0/24 AS15169':'invalid_asn'}
    assert '8.8.8.8' in source


def test_catalog_does_not_duplicate_existing_sources():
    from app import transform_hub as hub
    for provider in ('ripestat','censys','securitytrails','shodan_host','spiderfoot','crtsh'):
        assert any(x.manifest.provider == provider for x in hub.ADAPTERS.values())
    assert {'ct_issuance_context','rpki_origin_validation','shodan_host',
            'securitytrails_a_history','censys_host'} <= set(hub.ADAPTERS)
