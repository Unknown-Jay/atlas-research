"""v0.34.2.3 provider-usage ledger; no live network or provider credentials."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import provider_usage as pu, transform_hub as hub


UTC_NOW = datetime(2026, 11, 9, 12, 30, tzinfo=timezone.utc)


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'ledger.sqlite3'}", connect_args={'timeout': 15})
    pu.ProviderUsageDay.__table__.create(engine)
    monkeypatch.setattr(pu, 'SessionLocal', sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.delenv('ATLAS_PROVIDER_DAILY_LIMITS', raising=False)
    monkeypatch.setenv('ATLAS_PROVIDER_USAGE_ENABLED', '1')
    yield engine
    engine.dispose()


@pytest.mark.parametrize('bad', [
    'censys=abc', 'Censys=-1', 'censys=100001', 'censys=2,censys=3',
    'censys=1;securitytrails=2', 'secret!key=10', 'censys=1=2',
    'censys=1,SHODAN HOST=2', '=4', 'censys=2.5',
])
def test_invalid_config_fails_closed(bad, monkeypatch):
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', bad)
    with pytest.raises(HTTPException) as error:
        pu.configured_limits()
    assert error.value.status_code == 503


def test_limits_parser_accepts_zero_and_provider_scoped_caps():
    assert pu.parse_limits('censys=3, securitytrails=0, crtsh=10') == {
        'censys': 3, 'securitytrails': 0, 'crtsh': 10}


def test_accounting_exact_cap_does_not_refund_failures(ledger, monkeypatch):
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'censys=2,securitytrails=0')
    first = pu.reserve('censys', moment=UTC_NOW)
    second = pu.reserve('censys', moment=UTC_NOW)
    assert first['attempts'] == 1 and first['remaining'] == 1
    assert second['attempts'] == 2 and second['remaining'] == 0
    with pytest.raises(HTTPException) as error:
        pu.reserve('censys', moment=UTC_NOW)
    assert error.value.status_code == 429
    with pytest.raises(HTTPException) as error:
        pu.reserve('securitytrails', moment=UTC_NOW)
    assert error.value.status_code == 429
    result = pu.summary(providers={'censys', 'securitytrails'}, moment=UTC_NOW)
    assert result['providers'][0] == {'provider': 'censys', 'attempts': 2, 'limit': 2, 'remaining': 0, 'blocked': True}
    assert result['providers'][1]['attempts'] == 0 and result['providers'][1]['blocked']
    assert 'not credits or money' in result['unit']


def test_unlimited_provider_is_accounted_and_midnight_rolls_over(ledger, monkeypatch):
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'censys=1')
    assert pu.reserve('crtsh', moment=UTC_NOW)['limit'] is None
    assert pu.reserve('censys', moment=UTC_NOW)['attempts'] == 1
    assert pu.reserve('censys', moment=UTC_NOW + timedelta(days=1))['attempts'] == 1
    result = pu.summary(providers={'crtsh', 'censys'}, moment=UTC_NOW)
    assert {x['provider']: x['attempts'] for x in result['providers']} == {'crtsh': 1, 'censys': 1}
    assert result['scope'] == 'global deployment-wide'


def test_local_offset_is_converted_to_utc_day(ledger, monkeypatch):
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'censys=1')
    helsinki = datetime(2026, 11, 10, 1, 0, tzinfo=timezone(timedelta(hours=2)))
    assert pu.reserve('censys', moment=helsinki)['dayUtc'] == '2026-11-09'
    with pytest.raises(HTTPException):
        pu.reserve('censys', moment=datetime(2026, 11, 9, 23, 30, tzinfo=timezone.utc))


def test_concurrent_consumers_cannot_exceed_cap(ledger, monkeypatch):
    monkeypatch.setenv('ATLAS_PROVIDER_DAILY_LIMITS', 'censys=5')
    def request(_):
        try:
            return pu.reserve('censys', moment=UTC_NOW)['attempts']
        except HTTPException as exc:
            return exc.status_code
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(request, range(12)))
    assert sorted(r for r in results if r != 429) == [1, 2, 3, 4, 5]
    assert results.count(429) == 7
    assert pu.summary(providers={'censys'}, moment=UTC_NOW)['providers'][0]['attempts'] == 5


def test_invalid_provider_name_and_db_failure_fail_closed(monkeypatch):
    with pytest.raises(HTTPException) as exc:
        pu.reserve('https://attacker.invalid')
    assert exc.value.status_code == 422
    monkeypatch.setenv('ATLAS_PROVIDER_USAGE_ENABLED', '1')
    monkeypatch.setattr(pu, 'SessionLocal', lambda: (_ for _ in ()).throw(RuntimeError('test')))
    # Fail closed without allowing a provider lookup; unexpected exceptions are not suppressed.
    with pytest.raises(RuntimeError):
        pu.reserve('censys')


@pytest.mark.asyncio
async def test_hub_reserves_once_before_remote_lookup(monkeypatch):
    from app.transform_hub import InstalledAdapter, TransformManifest
    calls = []
    async def fake_lookup(value, context):
        calls.append(('lookup', value))
        return {'provider': 'Fake', 'findings': []}
    adapter = InstalledAdapter(TransformManifest('test_budget', 'Budget', 'censys', 'test',
                              ('Domain',), ('Dataset',), cost='billable'), fake_lookup)
    monkeypatch.setitem(hub.ADAPTERS, 'test_budget', adapter)
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '1')
    monkeypatch.setattr(hub.provider_usage, 'reserve', lambda provider: calls.append(('reserve', provider)))
    result = await hub.execute('test_budget', 'Domain', 'example.org',
                               project_id='p1', node_id='n1', allow_paid=True)
    assert result['graphModified'] is False
    assert calls == [('reserve', 'censys'), ('lookup', 'example.org')]


@pytest.mark.asyncio
async def test_billable_gate_precedes_reservation(monkeypatch):
    from app.transform_hub import InstalledAdapter, TransformManifest
    async def fake_lookup(value, context):
        pytest.fail('No network requests expected')
    monkeypatch.setitem(hub.ADAPTERS, 'test_no_consent',
        InstalledAdapter(TransformManifest('test_no_consent','No consent','censys','test',
                         ('Domain',), ('Dataset',),cost='billable'), fake_lookup))
    monkeypatch.setenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '1')
    monkeypatch.setattr(hub.provider_usage, 'reserve', lambda provider: pytest.fail('No reservation expected'))
    with pytest.raises(HTTPException) as exc:
        await hub.execute('test_no_consent','Domain','example.org',project_id='p',node_id='n',allow_paid=False)
    assert exc.value.status_code == 422
