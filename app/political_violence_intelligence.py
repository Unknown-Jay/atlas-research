"""Atlas v0.35.3: bounded, review-only political violence / historical GTD research.

Source-coded violence is not interchangeable with a legal terrorism designation.
No public GTD data are bundled, fetched, or redistributed by this module.
"""
from __future__ import annotations

import asyncio
import csv
from datetime import date, timedelta
import os
from pathlib import Path
import re

from fastapi import HTTPException
from . import conflict_event_intelligence as conflict

_GTD_ROOT = Path('/app/private_gtd')
_GTD_SOURCE = 'https://www.start.umd.edu/download-global-terrorism-database'
_GTD_FILE_LIMIT = 650_000_000
_GTD_ROW_LIMIT = 400_000
_GTD_COLUMNS = frozenset({'eventid', 'iyear', 'imonth', 'iday', 'country_txt',
                          'city', 'attacktype1_txt', 'targtype1_txt', 'gname',
                          'nkill', 'doubtterr'})
_LIMIT = 15


def _gtd_country(value: str) -> str:
    country = conflict._topic(value)
    if (conflict._CODE.fullmatch(country) or not re.fullmatch(r"[\w\s().,'’&-]{3,95}", country, re.UNICODE)):
        raise HTTPException(422, 'GTD requires a saved Place with an exact country name in the dataset')
    return country


def _gtd_date(row: dict) -> tuple[str, str]:
    year = conflict._integer(row.get('iyear'), 1970, 2021)
    if year is None:
        return '', ''
    month = conflict._integer(row.get('imonth'), 0, 12)
    day = conflict._integer(row.get('iday'), 0, 31)
    if month and day:
        try:
            precise = date(year, month, day).isoformat()
            return precise, 'day'
        except ValueError:
            pass
    if month:
        return f'{year:04d}-{month:02d}', 'month (day unavailable)'
    return str(year), 'year (month/day unavailable)'


def _gtd_csv_candidates(path: Path, country: str) -> list[dict]:
    """Stream an *authorized, locally supplied* GTD CSV; keep most recent 15.

    No uploads, raw dataset responses or network requests. The caller fixes the
    path to a private read-only mount. Exposed findings are bounded summaries.
    """
    if not path.is_file() or path.is_symlink() or path.stat().st_size > _GTD_FILE_LIMIT:
        raise HTTPException(503, 'Approved GTD CSV is missing, a symlink, or exceeds the file size limit')
    matches: list[tuple[str, str, dict]] = []
    seen = set()
    try:
        with path.open('r', encoding='utf-8-sig', newline='') as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or not _GTD_COLUMNS.issubset(set(reader.fieldnames)):
                raise HTTPException(422, 'GTD CSV schema is incompatible; export the official GTD workbook with original column names')
            for count, row in enumerate(reader, 1):
                if count > _GTD_ROW_LIMIT:
                    raise HTTPException(422, 'GTD CSV exceeds the configured record limit')
                if not isinstance(row, dict) or str(row.get('country_txt', '')).strip().casefold() != country.casefold():
                    continue
                eventid = str(row.get('eventid', '')).strip()
                if not re.fullmatch(r'\d{9,18}', eventid) or eventid in seen:
                    continue
                when, precision = _gtd_date(row)
                if not when:
                    continue
                seen.add(eventid)
                location = conflict._text(row.get('city'), 80)
                attack_type = conflict._text(row.get('attacktype1_txt'), 85)
                target_type = conflict._text(row.get('targtype1_txt'), 85)
                coded_group = conflict._text(row.get('gname'), 95)
                fatalities = conflict._integer(row.get('nkill'), 0, 10**8)
                doubt_code = str(row.get('doubtterr', '')).strip()
                if doubt_code not in ('0', '1', '-9', ''):
                    doubt_code = 'not supplied'
                notes = (f'Historical GTD coded incident; date {when}; precision {precision}; '
                         f'country {country}; location {location or "not supplied"}; '
                         f'coded attack category {attack_type or "not supplied"}; '
                         f'coded target category {target_type or "not supplied"}; '
                         f'reported perpetrator label {coded_group or "not attributed"}; '
                         f'coded fatality estimate {fatalities if fatalities is not None else "not supplied"}; '
                         f'doubtterr field {doubt_code or "not supplied"}. '
                         'GTD classification is a historical research coding, not a legal terrorism '
                         'designation, independent attribution, or verified casualty finding.')
                label = f'{when}: {attack_type or "GTD incident"} — {location or country}'
                finding = conflict._event(label, when, _GTD_SOURCE, f'GTD:{eventid}',
                                          'coded in a licensed historical GTD record',
                                          notes=notes,
                                          citation=f'START GTD historical archive, incident {eventid}; licensed local copy')
                matches.append((when, eventid, finding))
                # Keep only the newest bounded candidates, avoiding unbounded memory.
                if len(matches) > _LIMIT * 2:
                    matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
                    del matches[_LIMIT:]
    except (csv.Error, UnicodeError, OSError, ValueError) as exc:
        raise HTTPException(422, 'GTD CSV could not be safely parsed') from exc
    matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in matches[:_LIMIT]]


async def gtd_historical(value: str) -> dict:
    country = _gtd_country(value)
    configured = os.getenv('ATLAS_GTD_CSV_PATH', '').strip()
    approved = _GTD_ROOT / 'gtd.csv'
    if configured != str(approved) or not approved.is_file() or approved.is_symlink():
        raise HTTPException(503, 'Provide a licensed, read-only GTD CSV at /app/private_gtd/gtd.csv; no dataset is bundled')
    findings = await asyncio.to_thread(_gtd_csv_candidates, approved, country)
    return conflict._result('START GTD (local licensed archive)', country, findings,
                            'Historical GTD archive only (1970–2020 and partial 2021 where licensed). '
                            'A bounded list of up to 15 locally filtered incident summaries, NOT a live feed. '
                            'Provider incident and perpetrator classifications require independent review. '
                            'Original licensed dataset must not be redistributed.')


async def ucdp_one_sided(value: str) -> dict:
    code = conflict._country_code(value)
    token = conflict._credential('ATLAS_UCDP_API_TOKEN')
    start = conflict._range('ATLAS_UCDP_START_DATE', '2025-01-01')
    end = conflict._range('ATLAS_UCDP_END_DATE', '2025-12-31')
    if start > end:
        raise HTTPException(503, 'UCDP date range is invalid')
    params = {'Country': code, 'TypeOfViolence': 3, 'StartDate': start,
              'EndDate': end, 'pagesize': _LIMIT, 'page': 1}
    data = await conflict._request(conflict._UCDP, params=params,
                                   headers={'x-ucdp-access-token': token})
    if not isinstance(data.get('Result'), list):
        raise HTTPException(502, 'UCDP GED response has no Result array')
    verified_rows = [row for row in data['Result'] if isinstance(row, dict)
                     and conflict._integer(row.get('type_of_violence'), 1, 3) == 3]
    findings = conflict._ucdp_events({'Result': verified_rows}, code, start, end)
    for finding in findings:
        finding['relation'] = 'coded as UCDP GED one-sided violence'
        finding['notes'] += ' One-sided violence coding does not by itself constitute a terrorism designation.'
    return conflict._result('UCDP GED one-sided violence', value, findings,
                            'One version-pinned UCDP GED page filtered to type_of_violence=3; '
                            'events involving intentional violence against civilians, as coded by UCDP. '
                            'Not necessarily terrorism; estimates and actor labels are unverified research claims. '
                            'First page only, not a complete historical chronology.')


async def acled_civilian(value: str) -> dict:
    country = _gtd_country(value)
    token = conflict._credential('ATLAS_ACLED_ACCESS_TOKEN')
    end = conflict._today()
    start = end - timedelta(days=89)
    params = {'_format': 'json', 'country': country,
              'event_type': 'Violence against civilians',
              'event_date': f'{start}|{end}', 'event_date_where': 'BETWEEN',
              'limit': _LIMIT, 'page': 1}
    data = await conflict._request(conflict._ACLED, params=params,
                                   headers={'Authorization': f'Bearer {token}'})
    if (data.get('status') not in (None, 200, '200') or not isinstance(data.get('data'), list)):
        raise HTTPException(502, 'ACLED response has an unexpected schema or status')
    matching = [row for row in data['data'] if isinstance(row, dict)
                and str(row.get('event_type', '')).strip().casefold() == 'violence against civilians']
    findings = conflict._acled_events({'status': 200, 'data': matching}, country,
                                      start.isoformat(), end.isoformat())
    for finding in findings:
        finding['relation'] = 'coded as ACLED violence against civilians'
        finding['notes'] += ' ACLED actor fields do not independently establish perpetrator or legal responsibility.'
    return conflict._result('ACLED violence against civilians', value, findings,
                            'One 90-day, exact-country ACLED page with event_type=Violence against civilians. '
                            'This ACLED event category is not a terrorism classification or legal attribution. '
                            'First page only; source licensing and coverage limits apply.')
