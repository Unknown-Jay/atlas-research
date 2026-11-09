"""Atlas v0.35.3: no assumptions of guilt, authorship, or legal terrorism status."""
from __future__ import annotations

import asyncio
import csv
import importlib.util
from pathlib import Path
import sys
import types

import pytest
from fastapi import HTTPException
from app import political_violence_intelligence as pv

ROOT = Path(__file__).resolve().parents[1]


def go(coro):
    return asyncio.run(coro)


UCDP = {'Result': [
    {'id': 100, 'country_id': 369, 'country': 'Ukraine', 'date_start': '2025-01-11',
     'date_end': '2025-01-11', 'type_of_violence': 3,
     'dyad_name': 'Source-coded armed group', 'best': 2},
    {'id': 101, 'country_id': 369, 'country': 'Ukraine', 'date_start': '2025-02-12',
     'date_end': '2025-02-12', 'type_of_violence': 1, 'best': 5},
    {'id': 102, 'country_id': 365, 'country': 'Russia', 'date_start': '2025-03-09',
     'date_end': '2025-03-09', 'type_of_violence': 3},
]}
ACLED = {'status': 200, 'data': [
    {'event_id_cnty': 'UKR800', 'country': 'Ukraine', 'event_date': '2026-11-01',
     'event_type': 'Violence against civilians', 'actor1': 'Unknown', 'actor2': 'Civilians',
     'sub_event_type': 'Attack', 'source': 'Media', 'location': 'Test City', 'fatalities': 2},
    {'event_id_cnty': 'UKR801', 'country': 'Ukraine', 'event_date': '2026-11-02',
     'event_type': 'Battles'},
    {'event_id_cnty': 'RUS802', 'country': 'Russia', 'event_date': '2026-11-01',
     'event_type': 'Violence against civilians'},
]}
GTD_FIELDS = ['eventid', 'iyear', 'imonth', 'iday', 'country_txt', 'city',
              'attacktype1_txt', 'targtype1_txt', 'gname', 'nkill', 'doubtterr']


def make_gtd(path: Path, records: list[dict]):
    with path.open('w', encoding='utf-8', newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=GTD_FIELDS)
        w.writeheader()
        for row in records:
            w.writerow(row)


def gtd_row(id: str, year=2020, country='Ukraine', month=2, day=14, **extra):
    return dict(eventid=id, iyear=str(year), imonth=str(month), iday=str(day),
                country_txt=country, city='Sample City', attacktype1_txt='Armed Assault',
                targtype1_txt='Private Citizens & Property', gname='Unknown',
                nkill='1', doubtterr='1', **extra)


@pytest.mark.parametrize('label', ['https://example.com', 'Ukraine\nRussia', 'Country 369',
                                   'A', '<b>Country</b>', 'Country;USA'])
def test_country_rejects_invalid_input(label):
    with pytest.raises(HTTPException) as exc:
        pv._gtd_country(label)
    assert exc.value.status_code == 422


def test_ucdp_filters_to_one_sided_and_keeps_provenance(monkeypatch):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN', 'valid-token-1234567890')
    calls = []
    async def request(endpoint, *, params, headers=None):
        calls.append((endpoint, params, headers))
        return UCDP
    monkeypatch.setattr(pv.conflict, '_request', request)
    result = go(pv.ucdp_one_sided('Ukraine'))
    assert len(calls) == 1
    ep, params, headers = calls[0]
    assert ep.endswith('/gedevents/26.1')
    assert params['TypeOfViolence'] == 3 and params['Country'] == 369
    assert params['page'] == 1 and params['pagesize'] == 15
    assert headers == {'x-ucdp-access-token': 'valid-token-1234567890'}
    assert [r['externalId'] for r in result['findings']] == ['UCDP-GED:26.1:100']
    assert 'not' in result['notice'].lower() and 'terrorism' in result['notice']
    assert 'UCDP' in result['findings'][0]['citation']
    assert result['findings'][0]['confidence'] == 'Unverified'
    assert 'terrorism designation' in result['findings'][0]['notes']


def test_ucdp_no_credentials_fails_before_network(monkeypatch):
    monkeypatch.delenv('ATLAS_UCDP_API_TOKEN', raising=False)
    with pytest.raises(HTTPException) as exc:
        go(pv.ucdp_one_sided('Ukraine'))
    assert exc.value.status_code == 503


@pytest.mark.parametrize('data', [{}, {'Result': 'wrong'}])
def test_ucdp_bad_schema_rejected(monkeypatch, data):
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN', 'valid-token-1234567890')
    async def fake(*args, **kwargs): return data
    monkeypatch.setattr(pv.conflict, '_request', fake)
    with pytest.raises(HTTPException) as exc:
        go(pv.ucdp_one_sided('Ukraine'))
    assert exc.value.status_code == 502


def test_acled_specific_civilian_category_and_no_perpetrator_inference(monkeypatch):
    monkeypatch.setenv('ATLAS_ACLED_ACCESS_TOKEN', 'valid-acled-token-123456789')
    monkeypatch.setattr(pv.conflict, '_today', lambda: __import__('datetime').date(2026, 11, 9))
    calls = []
    async def fake(endpoint, *, params, headers=None):
        calls.append((endpoint, params, headers))
        return ACLED
    monkeypatch.setattr(pv.conflict, '_request', fake)
    result = go(pv.acled_civilian('Ukraine'))
    assert len(calls) == 1 and calls[0][0] == pv.conflict._ACLED
    assert calls[0][1]['event_type'] == 'Violence against civilians'
    assert calls[0][1]['limit'] == 15 and calls[0][1]['page'] == 1
    assert calls[0][2]['Authorization'].startswith('Bearer valid-')
    assert [r['externalId'] for r in result['findings']] == ['ACLED:UKR800']
    assert result['findings'][0]['confidence'] == 'Unverified'
    assert 'do not independently establish' in result['findings'][0]['notes']
    assert 'not a terrorism classification' in result['notice']


def test_acled_missing_token(monkeypatch):
    monkeypatch.delenv('ATLAS_ACLED_ACCESS_TOKEN', raising=False)
    with pytest.raises(HTTPException) as exc:
        go(pv.acled_civilian('Ukraine'))
    assert exc.value.status_code == 503


def test_acled_malformed_schema_and_bad_provider_status(monkeypatch):
    monkeypatch.setenv('ATLAS_ACLED_ACCESS_TOKEN', 'valid-acled-token-123456789')
    for response in ({'data': {}}, {'status': 500, 'data': []}):
        async def fake(*args, payload=response, **kwargs): return payload
        monkeypatch.setattr(pv.conflict, '_request', fake)
        with pytest.raises(HTTPException) as exc:
            go(pv.acled_civilian('Ukraine'))
        assert exc.value.status_code == 502


def test_gtd_csv_recent_sorted_and_de_dup(tmp_path):
    p = tmp_path / 'gtd.csv'
    make_gtd(p, [gtd_row('202001010000', year=2020),
                 gtd_row('201901010000', year=2019),
                 gtd_row('202001010000', year=2020),
                 gtd_row('202101010000', year=2021),
                 gtd_row('202101020000', year=2021, country='Russia')])
    items = pv._gtd_csv_candidates(p, 'Ukraine')
    assert [x['externalId'] for x in items] == [
        'GTD:202101010000', 'GTD:202001010000', 'GTD:201901010000']
    assert all(x['sourceUrl'].startswith('https://www.start.umd.edu/') for x in items)
    assert all(x['confidence'] == 'Unverified' for x in items)
    assert 'not a legal terrorism' in items[0]['notes']
    assert 'licensed local copy' in items[0]['citation']


def test_gtd_unknown_dates_and_coded_doubt_not_attribution(tmp_path):
    p = tmp_path / 'gtd.csv'
    make_gtd(p, [gtd_row('202001010001', month=0, day=0),
                 gtd_row('202001010002', month=5, day=0),
                 gtd_row('202001010003', month=2, day=30)])
    result = pv._gtd_csv_candidates(p, 'Ukraine')
    assert len(result) == 3
    notes = ' '.join(x['notes'] for x in result)
    assert 'month/day unavailable' in notes and 'day unavailable' in notes
    assert 'doubtterr field 1' in notes
    assert 'reported perpetrator label Unknown' in notes


def test_gtd_large_results_bounded_and_deterministic(tmp_path):
    p = tmp_path / 'gtd.csv'
    make_gtd(p, [gtd_row(f'{200000000000+i:012d}', year=2020,
                         month=1+(i%12), day=1+(i%20)) for i in range(45)])
    first = pv._gtd_csv_candidates(p, 'Ukraine')
    second = pv._gtd_csv_candidates(p, 'Ukraine')
    assert first == second and len(first) == 15
    assert len({x['externalId'] for x in first}) == 15


def test_gtd_missing_and_symlink_rejected(tmp_path):
    with pytest.raises(HTTPException) as exc:
        pv._gtd_csv_candidates(tmp_path/'missing.csv', 'Ukraine')
    assert exc.value.status_code == 503
    good = tmp_path/'good.csv'
    make_gtd(good, [gtd_row('202001010003')])
    link = tmp_path/'link.csv'
    link.symlink_to(good)
    with pytest.raises(HTTPException) as exc:
        pv._gtd_csv_candidates(link, 'Ukraine')
    assert exc.value.status_code == 503


def test_gtd_wrong_schema_and_malformed_encoding(tmp_path):
    p = tmp_path/'gtd.csv'
    p.write_text('a,b\n1,2\n')
    with pytest.raises(HTTPException) as exc:
        pv._gtd_csv_candidates(p, 'Ukraine')
    assert exc.value.status_code == 422
    p.write_bytes(b'\xff\xfe\x00\x00')
    with pytest.raises(HTTPException) as exc:
        pv._gtd_csv_candidates(p, 'Ukraine')
    assert exc.value.status_code == 422


def test_gtd_file_size_and_row_caps(tmp_path, monkeypatch):
    p = tmp_path/'gtd.csv'
    make_gtd(p, [gtd_row('202001010003'), gtd_row('202001010004')])
    monkeypatch.setattr(pv, '_GTD_FILE_LIMIT', 1)
    with pytest.raises(HTTPException) as exc:
        pv._gtd_csv_candidates(p, 'Ukraine')
    assert exc.value.status_code == 503
    monkeypatch.setattr(pv, '_GTD_FILE_LIMIT', 1000000)
    monkeypatch.setattr(pv, '_GTD_ROW_LIMIT', 1)
    with pytest.raises(HTTPException) as exc:
        pv._gtd_csv_candidates(p, 'Ukraine')
    assert exc.value.status_code == 422


def test_gtd_strict_private_mount_and_no_outbound_network(tmp_path, monkeypatch):
    root = tmp_path/'private_gtd'
    root.mkdir()
    make_gtd(root/'gtd.csv', [gtd_row('202001010001')])
    monkeypatch.setattr(pv, '_GTD_ROOT', root)
    monkeypatch.setenv('ATLAS_GTD_CSV_PATH', str(root/'gtd.csv'))
    result = go(pv.gtd_historical('Ukraine'))
    assert result['findings'][0]['externalId'] == 'GTD:202001010001'
    assert 'not a live feed' in result['notice'].lower()
    monkeypatch.setenv('ATLAS_GTD_CSV_PATH', str(tmp_path/'other.csv'))
    with pytest.raises(HTTPException) as exc:
        go(pv.gtd_historical('Ukraine'))
    assert exc.value.status_code == 503


def test_gtd_not_available_without_private_mount(monkeypatch):
    monkeypatch.delenv('ATLAS_GTD_CSV_PATH', raising=False)
    with pytest.raises(HTTPException) as exc:
        go(pv.gtd_historical('Ukraine'))
    assert exc.value.status_code == 503


def test_hub_registration_unchanged_sources_usage_and_review(monkeypatch):
    import app
    needed=('provider_usage', 'censys_platform', 'commercial_intelligence',
            'infrastructure_expansion', 'infrastructure_intel', 'intelligence_sources',
            'osint_transforms', 'shodan_intelligence', 'social_intel',
            'spiderfoot_intelligence', 'securitytrails_history', 'threat_intelligence',
            'corporate_compliance')
    for name in needed:
        if not hasattr(app, name):
            fake = types.ModuleType('app.' + name)
            monkeypatch.setattr(app, name, fake, raising=False)
            monkeypatch.setitem(sys.modules, 'app.' + name, fake)
    usages = []
    monkeypatch.setattr(app.provider_usage, 'reserve', lambda p: usages.append(p), raising=False)
    monkeypatch.setattr(app.provider_usage, 'summary', lambda **kw: {}, raising=False)
    spec = importlib.util.spec_from_file_location('app._v0353_test_hub', ROOT/'app/transform_hub.py')
    hub = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, hub)
    spec.loader.exec_module(hub)
    ids = {'ucdp_one_sided_violence', 'acled_violence_against_civilians',
           'gtd_licensed_historical_archive'}
    assert ids <= hub.ADAPTERS.keys()
    assert {'ucdp_ged_country_events', 'acled_country_events', 'gdelt_news_coverage',
            'un_digital_library_documents', 'reliefweb_humanitarian_reports',
            'spiderfoot_completed', 'censys_host', 'shodan_host'} <= hub.ADAPTERS.keys()
    for key in ids:
        assert hub.ADAPTERS[key].manifest.output_types == ('Event',)
        assert hub.ADAPTERS[key].manifest.input_types == ('Place',)
        assert hub.ADAPTERS[key].manifest.cost == 'keyed'
    monkeypatch.delenv('ATLAS_UCDP_API_TOKEN', raising=False)
    with pytest.raises(HTTPException) as exc:
        go(hub.execute('ucdp_one_sided_violence', 'Place', 'Ukraine', project_id='p', node_id='n'))
    assert exc.value.status_code == 503 and usages == []
    monkeypatch.setenv('ATLAS_UCDP_API_TOKEN', 'valid-token-1234567890')
    async def fake(value):
        return {'provider': 'UCDP', 'findings': [
            {'type': 'Event', 'label': '2025 event', 'relation': 'coded by UCDP',
             'sourceUrl': pv.conflict._UCDP_SOURCE, 'confidence': 'Unverified'}]}
    monkeypatch.setattr(pv, 'ucdp_one_sided', fake)
    result = go(hub.execute('ucdp_one_sided_violence', 'Place', 'Ukraine', project_id='p', node_id='n'))
    assert result['reviewRequired'] is True and result['graphModified'] is False
    assert result['findingCount'] == 1 and result['findings'][0]['confidence'] == 'Unverified'
    assert usages == ['ucdp']
    with pytest.raises(HTTPException) as exc:
        go(hub.execute('ucdp_one_sided_violence', 'Organization', 'Example Corp', project_id='p', node_id='n'))
    assert exc.value.status_code == 422


def test_release_no_migration_and_future_safe_version():
    from app.version import VERSION
    assert tuple(map(int, VERSION.split('.'))) >= (0, 35, 3)
    assert not (ROOT/'alembic'/'versions'/'0028_political_violence.py').exists()
