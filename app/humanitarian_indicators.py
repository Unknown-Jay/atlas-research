"""Atlas v0.35.4: human-initiated humanitarian and structural indicator discovery.

Fixed public/provider endpoints only, first-page read-only results, no automated
monitoring, no arithmetic aggregation, and no graph writes. Every observation
requires analyst review and retains provider reporting period and provenance.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import math
import os
import re

from fastapi import HTTPException
import httpx

_WB = 'https://api.worldbank.org/v2/country'
_HDX = 'https://hapi.humdata.org/api/v1/affected-people/humanitarian-needs'
_UNHCR = 'https://api-data.unhcr.org/api/v0/data/PopStatsOfficial'
_WB_SOURCE = 'https://data.worldbank.org/indicator/'
_HDX_SOURCE = 'https://data.humdata.org/'
_UNHCR_SOURCE = 'https://refugeedata.unhcr.org/en/data-finder/detail/PopStatsOfficial/data/'
_MAX_BYTES = 450_000
_LIMIT = 12
_ISO3 = re.compile(r'(?:ISO3\s*[:#]?\s*)?([A-Za-z]{3})\Z', re.I)
_APP_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._~-]{4,160}\Z')
_KNOWN = {
    'ukraine': 'UKR', 'russia': 'RUS', 'russian federation': 'RUS',
    'sudan': 'SDN', 'south sudan': 'SSD', 'afghanistan': 'AFG',
    'ethiopia': 'ETH', 'somalia': 'SOM', 'yemen': 'YEM',
    'syria': 'SYR', 'syrian arab republic': 'SYR', 'mali': 'MLI',
    'nigeria': 'NGA', 'colombia': 'COL', 'uganda': 'UGA',
}
# These are explicit, fixed World Bank indicators; all in a single request.
_INDICATORS = {
    'SP.POP.TOTL': 'Population, total',
    'NY.GDP.PCAP.CD': 'GDP per capita (current US$)',
    'FP.CPI.TOTL.ZG': 'Inflation, consumer prices (annual %)',
}


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def country_code(value: str) -> str:
    if not isinstance(value, str) or not 3 <= len(value) <= 100 or value != value.strip():
        raise HTTPException(422, 'Select a country Place with an ISO3 code or supported country name')
    code = _KNOWN.get(value.casefold())
    match = _ISO3.fullmatch(value)
    if match:
        code = match.group(1).upper()
    if not code:
        raise HTTPException(422, 'Use a saved Place labelled ISO3 UKR, ISO3 SDN, or a recognized exact country name')
    return code


def _short(value: object, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ''
    return ' '.join(re.sub(r'<[^>]*>', ' ', value).split())[:limit]


def _number(value: object, *, allow_negative: bool = False) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or abs(value) > 1e17 or (value < 0 and not allow_negative):
        return None
    return value


def _fmt(value: int | float) -> str:
    return f'{value:,.2f}'.rstrip('0').rstrip('.') if isinstance(value, float) else f'{value:,}'


def _result(provider: str, subject: str, findings: list[dict], notice: str) -> dict:
    return {'provider': provider, 'subject': subject,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'checkedAt': _utc(), 'notice': notice}


def _finding(label: str, *, relation: str, external_id: str,
             source: str, citation: str, notes: str) -> dict:
    return {'type': 'Document', 'label': _short(label, 130), 'relation': relation,
            'externalId': _short(external_id, 140), 'sourceUrl': source,
            'citation': _short(citation, 300), 'notes': _short(notes, 950),
            'confidence': 'Unverified'}


async def _json(url: str, params: dict, *, headers: dict | None = None):
    # Endpoints are hard-coded and never interpolated from untrusted URLs.
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            response = await client.get(url, params=params, headers=headers or {})
    except httpx.TimeoutException as exc:
        raise HTTPException(504, 'Indicator provider timed out') from exc
    except httpx.RequestError as exc:
        raise HTTPException(502, 'Indicator provider unavailable') from exc
    if response.status_code == 429:
        raise HTTPException(429, 'Indicator provider rate limit reached; try again later')
    if response.status_code in (401, 403):
        raise HTTPException(503, 'Indicator provider denied access or needs configuration')
    if response.status_code != 200:
        raise HTTPException(502, 'Indicator provider returned an unsuccessful response')
    if len(response.content) > _MAX_BYTES:
        raise HTTPException(502, 'Indicator provider response exceeded safety size limit')
    try:
        return response.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(502, 'Indicator provider returned malformed JSON') from exc


def parse_worldbank(body: object, country: str) -> list[dict]:
    if not isinstance(body, list) or len(body) != 2 or not isinstance(body[1], list):
        raise HTTPException(502, 'Unexpected World Bank API format')
    results: list[dict] = []
    seen = set()
    for record in body[1][:160]:
        if not isinstance(record, dict):
            continue
        indicator = record.get('indicator')
        ic = indicator.get('id') if isinstance(indicator, dict) else None
        record_country = record.get('countryiso3code')
        year = str(record.get('date') or '')
        val = _number(record.get('value'), allow_negative=(ic == 'FP.CPI.TOTL.ZG'))
        if (ic not in _INDICATORS or record_country != country or
                not re.fullmatch(r'\d{4}', year) or val is None or (ic, year) in seen):
            continue
        seen.add((ic, year))
        results.append(_finding(f'{_INDICATORS[ic]} — {country} ({year})',
            relation='has World Bank reported indicator',
            external_id=f'WB:{country}:{ic}:{year}', source=_WB_SOURCE + ic,
            citation=f'World Bank Indicators API; {ic}; country {country}; year {year}',
            notes=f'Value {_fmt(val)}; indicator {_INDICATORS[ic]}; reference year {year}. '
                  'Annual published statistic; not a real-time conflict measurement.'))
        if len(results) >= _LIMIT:
            break
    return results


async def worldbank_structural(value: str) -> dict:
    country = country_code(value)
    indicators = ';'.join(_INDICATORS)
    body = await _json(f'{_WB}/{country}/indicator/{indicators}',
                       {'format': 'json', 'source': '2', 'mrnev': '4', 'per_page': '80'})
    return _result('World Bank', value, parse_worldbank(body, country),
                   'One World Bank WDI query, up to 12 non-null country/year observations. '
                   'Indicator time periods and reporting definitions differ; no causality is inferred.')


def parse_hdx(body: object, country: str) -> list[dict]:
    rows = body.get('data') if isinstance(body, dict) else body
    if not isinstance(rows, list):
        raise HTTPException(502, 'Unexpected HDX HAPI response format')
    findings = []
    seen = set()
    for row in rows[:100]:
        if not isinstance(row, dict) or str(row.get('location_code', '')).upper() != country:
            continue
        # Never sum overlapping statuses, sectors, administrative levels or groups.
        value = _number(row.get('population'))
        period = _short(row.get('reference_period_end'), 32)
        if value is None or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', period):
            continue
        sector = _short(row.get('sector_name'), 75) or 'Unspecified sector'
        status = _short(row.get('population_status'), 40) or 'Unspecified population status'
        admin1 = _short(row.get('admin1_name'), 70)
        category = _short(row.get('category'), 70)
        resource_id = _short(row.get('resource_hdx_id'), 50)
        # A safe, generic source page: never expose the HAPI application identifier.
        reference = (country, period, sector, status, admin1, category, resource_id)
        if reference in seen:
            continue
        seen.add(reference)
        findings.append(_finding(f'Humanitarian needs: {sector} ({country}, {period[:7]})',
            relation='has HDX HAPI humanitarian needs observation',
            external_id=f"HDX-HAPI:{country}:{sha256(repr(reference).encode()).hexdigest()[:22]}", source=_HDX_SOURCE,
            citation=f'HDX HAPI / OCHA HPC; {country}; {period}; sector {sector}',
            notes=f'Reported population {_fmt(value)}; status {status}; sector {sector}; '
                  f'area {admin1 or "national/unspecified"}; category {category or "not supplied"}; '
                  f'period ending {period}; resource {resource_id or "not supplied"}. '
                  'Do not sum across sectors, statuses, age groups or administrative levels.'))
        if len(findings) >= _LIMIT:
            break
    return findings


async def hdx_humanitarian_needs(value: str) -> dict:
    country = country_code(value)
    identifier = os.getenv('ATLAS_HDX_APP_IDENTIFIER', '').strip()
    if not _APP_ID.fullmatch(identifier) or identifier.lower().startswith(('your_', 'example_', 'replace_')):
        raise HTTPException(503, 'Configure ATLAS_HDX_APP_IDENTIFIER for HDX HAPI')
    body = await _json(_HDX, {'location_code': country, 'output_format': 'json',
                               'offset': 0, 'limit': 40, 'app_identifier': identifier})
    return _result('HDX HAPI', value, parse_hdx(body, country),
                   'One bounded HDX HAPI sample. Sector/needs groups overlap; do not sum values or assume '
                   'complete country coverage. No monitoring or automatic pagination.')


def parse_unhcr(body: object, country: str) -> list[dict]:
    rows = body.get('data') if isinstance(body, dict) else None
    if not isinstance(rows, list):
        raise HTTPException(502, 'Unexpected UNHCR data response')
    findings = []
    seen = set()
    for row in rows[:75]:
        if not isinstance(row, dict):
            continue
        if (row.get('ref_area_adm0') != country or row.get('pop_type') != 'REF_UNHCR'):
            continue
        count = _number(row.get('obs_value'))
        period = str(row.get('time_period') or '')
        if count is None or not re.fullmatch(r'\d{4}(?:-\d{2})?', period) or period in seen:
            continue
        seen.add(period)
        place_name = _short(row.get('ref_area_adm0_label'), 65) or country
        findings.append(_finding(f'UNHCR refugees in {place_name} ({period})',
            relation='has UNHCR published refugee population observation',
            external_id=f'UNHCR:PopStatsOfficial:REF_UNHCR:{country}:{period}',
            source=_UNHCR_SOURCE,
            citation=f'UNHCR Refugee Data Portal; PopStatsOfficial; country of asylum {country}; {period}',
            notes=f'Reported refugees under UNHCR mandate: {_fmt(count)}; reference period {period}; '
                  f'country of asylum {country}. This is NOT a count of all displaced people, '
                  'IDPs or total conflict impact; verify methodology and completeness.'))
        if len(findings) >= _LIMIT:
            break
    return findings


async def unhcr_refugee_population(value: str) -> dict:
    country = country_code(value)
    body = await _json(_UNHCR, {
        'c[pop_type]': 'REF_UNHCR', 'c[ref_area_adm0]': country,
        'dimensions': 'default', 'page': 1, 'page_size': _LIMIT,
        'sort': 'time_period:desc',
    })
    return _result('UNHCR Refugee Data Portal', value, parse_unhcr(body, country),
                   'One optional analyst-triggered first-page UNHCR query, not a complete time series. '
                   'No scheduled polling; API is not intended as a general production data backend.')
