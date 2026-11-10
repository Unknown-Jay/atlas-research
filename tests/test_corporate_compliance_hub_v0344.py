"""Transform Hub permission, consent and normalization contracts for v0.34.4."""
import asyncio

import pytest
from fastapi import HTTPException

from app import corporate_compliance, transform_hub as hub


def go(awaitable):
    return asyncio.run(awaitable)


def fake_registry_result(name):
    return {
        'provider': 'OpenCorporates', 'subject': name, 'status': 'found',
        'findings': [{
            'type': 'Organization', 'label': name, 'relation': 'possible registry match',
            'sourceUrl': 'https://opencorporates.com/companies/gb/00000001',
            'citation': 'Provider observation', 'confidence': 'Unverified',
        }], 'notice': 'Not proven'}


def configure(monkeypatch):
    monkeypatch.setenv('ATLAS_OPENCORPORATES_API_TOKEN', 'offline-test-only')
    monkeypatch.setenv('ATLAS_OPENSANCTIONS_API_KEY', 'offline-test-only')
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '1')
    monkeypatch.delenv('ATLAS_DISABLED_CONNECTORS', raising=False)
    provider_calls = []
    monkeypatch.setattr(hub.provider_usage, 'reserve', lambda p: provider_calls.append(p))
    async def registry(name):
        return fake_registry_result(name)
    async def screening(name):
        return {'provider': 'OpenSanctions', 'subject': name, 'findings': [{
            'type': 'Dataset', 'label': 'OpenSanctions candidate NK-123456',
            'relation': 'possible sanctions screening match',
            'sourceUrl': 'https://www.opensanctions.org/entities/NK-123456/',
            'citation': 'Name-screening reference', 'confidence': 'Unverified'}]}
    monkeypatch.setattr(corporate_compliance, 'opencorporates_company_search', registry)
    monkeypatch.setattr(corporate_compliance, 'opensanctions_company_screen', screening)
    return provider_calls


def test_registered_alongside_existing_gleif_and_providers():
    assert {'gleif', 'rdap', 'ripestat', 'censys_host', 'shodan_internetdb',
            'spiderfoot_completed', 'securitytrails_a_history',
            'opencorporates_company_search', 'opensanctions_company_screen'} <= set(hub.ADAPTERS)
    for name in ('opencorporates_company_search', 'opensanctions_company_screen'):
        m = hub.ADAPTERS[name].manifest
        assert m.input_types == ('Organization',)
        assert m.cost == 'billable'
        assert m.secrets


def test_both_hub_lookups_require_paid_confirmation(monkeypatch):
    calls = configure(monkeypatch)
    for name in ('opencorporates_company_search', 'opensanctions_company_screen'):
        with pytest.raises(HTTPException) as e:
            go(hub.execute(name, 'Organization', 'Example PLC',
                           project_id='p', node_id='n', allow_paid=False))
        assert e.value.status_code == 422
    assert not calls


def test_global_paid_switch_disallows_operations(monkeypatch):
    calls = configure(monkeypatch)
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '0')
    for name in ('opencorporates_company_search', 'opensanctions_company_screen'):
        with pytest.raises(HTTPException) as e:
            go(hub.execute(name, 'Organization', 'Example PLC',
                           project_id='p', node_id='n', allow_paid=True))
        assert e.value.status_code == 403
    assert not calls


def test_provider_usage_and_review_normalization(monkeypatch):
    calls = configure(monkeypatch)
    for name, provider in [('opencorporates_company_search', 'opencorporates'),
                           ('opensanctions_company_screen', 'opensanctions')]:
        result = go(hub.execute(name, 'Organization', 'Example PLC',
                                project_id='p', node_id='n', allow_paid=True))
        assert result['reviewRequired'] is True
        assert result['graphModified'] is False
        assert len(result['findings']) == 1
        assert result['findings'][0]['confidence'] == 'Unverified'
        assert result['transformId'] == name
    assert calls == ['opencorporates', 'opensanctions']


def test_usage_limit_rejected_before_network(monkeypatch):
    configure(monkeypatch)
    def block(provider):
        raise HTTPException(429, 'Configured provider daily limit reached')
    monkeypatch.setattr(hub.provider_usage, 'reserve', block)
    with pytest.raises(HTTPException) as e:
        go(hub.execute('opensanctions_company_screen', 'Organization', 'Example PLC',
                       project_id='p', node_id='n', allow_paid=True))
    assert e.value.status_code == 429


def test_rejects_person_entity_type(monkeypatch):
    calls = configure(monkeypatch)
    with pytest.raises(HTTPException) as e:
        go(hub.execute('opensanctions_company_screen', 'Person', 'Example Person',
                       project_id='p', node_id='n', allow_paid=True))
    assert e.value.status_code == 422
    assert not calls


def test_designation_history_checks_input_and_consent_before_reserving_usage(monkeypatch):
    calls = configure(monkeypatch)
    transform = corporate_compliance.SANCTIONS_HISTORY_ID
    label = 'OpenSanctions candidate NK-test000001'

    async def lookup(value):
        assert value == label
        return {'findings': []}

    monkeypatch.setattr(corporate_compliance, 'opensanctions_designation_history', lookup)
    for entity_type, value, paid in [('Dataset', 'OpenSanctions candidate ../bad', True),
                                     ('Dataset', label, False), ('Organization', label, True)]:
        with pytest.raises(HTTPException) as exc:
            go(hub.execute(transform, entity_type, value, project_id='p', node_id='n', allow_paid=paid))
        assert exc.value.status_code == 422
    assert calls == []
    result = go(hub.execute(transform, 'Dataset', label, project_id='p', node_id='n', allow_paid=True))
    assert calls == ['opensanctions']
    assert result['graphModified'] is False
    assert result['reviewRequired'] is True
