"""Atlas v0.35.2 — bounded, review-only conflict event and media discovery.

UCDP GED 26.1: version-pinned, authenticated, country-filtered event records.
ACLED: one country-filtered, date-bounded OAuth Bearer event-record request.
GDELT DOC: public published-article references, NOT verified incident events.

This adapter never writes graph data, calls a supplied endpoint, performs active
reconnaissance, follows redirects, or downloads article or incident source text.
Provider records are leads; classification, locations and fatality counts remain
source-coded claims requiring independent analyst review.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import ipaddress
from hashlib import sha256
import json
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

_UCDP = 'https://ucdpapi.pcr.uu.se/api/gedevents/26.1'
_ACLED = 'https://acleddata.com/api/acled/read'
_GDELT = 'https://api.gdeltproject.org/api/v2/doc/doc'
_UCDP_SOURCE = 'https://ucdp.uu.se/downloads/'
_ACLED_SOURCE = 'https://acleddata.com/data-export-tool/'
_UCDP_VERSION = '26.1'
_MAX_BODY = 550_000
_LIMIT = 15
_CODE = re.compile(r'(?:UCDP\s+)?Country\s*[:#]?\s*(\d{1,4})\Z', re.I)
_SAFE_TOKEN = re.compile(r'[A-Za-z0-9._~-]{16,2048}\Z')
_SAFE_ID = re.compile(r'[A-Za-z0-9_.:-]{1,75}\Z')
_DATE = re.compile(r'\d{4}-\d{2}-\d{2}\Z')
_UNSAFE_QUERY = re.compile(r'[<>\[\]{}"\x00-\x1f\x7f\\]')
_UCDP_KNOWN = {'ukraine': 369, 'russia': 365, 'russian federation': 365}
_VIOLENCE = {1: 'state-based', 2: 'non-state', 3: 'one-sided'}


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _text(value: object, size: int = 145) -> str:
    if not isinstance(value, str):
        return ''
    # Provider text must never inject markup into notes displayed by older UIs.
    cleaned = re.sub(r'<[^>]*>', ' ', value)
    cleaned = ''.join(c for c in cleaned if c >= ' ' and c != '\x7f')
    return ' '.join(cleaned.split())[:size]


def _integer(value: object, minimum: int = 0, maximum: int = 10**9) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        if isinstance(value, str) and not re.fullmatch(r'-?\d{1,10}', value):
            return None
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if minimum <= result <= maximum else None


def _topic(value: str) -> str:
    if (not isinstance(value, str) or not 3 <= len(value) <= 110
            or value != value.strip() or _UNSAFE_QUERY.search(value)
            or not re.search(r'[^\W_]', value, re.UNICODE)):
        raise HTTPException(422, 'Select a saved place, organization or event with a valid label')
    return value


def _country_code(value: str) -> int:
    label = _topic(value)
    match = _CODE.fullmatch(label)
    code = int(match.group(1)) if match else _UCDP_KNOWN.get(label.casefold())
    if code is None or not 1 <= code <= 999:
        raise HTTPException(422, 'UCDP GED requires a Gleditsch–Ward country code: save a Place named "UCDP Country 369" (example: Ukraine), or use Ukraine/Russia')
    return code


def _credential(name: str) -> str:
    token = os.getenv(name, '').strip()
    if not _SAFE_TOKEN.fullmatch(token) or token.lower().startswith(('your_', 'replace_', 'example_')):
        raise HTTPException(503, f'Configure a valid {name} in the Atlas web container')
    return token


def _range(name: str, default: str) -> str:
    value = os.getenv(name, default).strip()
    if not _DATE.fullmatch(value):
        raise HTTPException(503, f'{name} must be an ISO YYYY-MM-DD date')
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(503, f'{name} must be a valid date') from exc
    return value


async def _request(endpoint: str, *, params: dict, headers: dict | None = None) -> dict:
    if endpoint not in {_UCDP, _ACLED, _GDELT}:
        raise ValueError('Unapproved conflict intelligence destination')
    base_headers = {'Accept': 'application/json', 'User-Agent': 'AtlasResearch/0.35.2 (read-only)'}
    base_headers.update(headers or {})
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5),
                                     trust_env=False, follow_redirects=False) as client:
            async with client.stream('GET', endpoint, params=params, headers=base_headers) as response:
                if response.status_code == 429:
                    raise HTTPException(429, 'Conflict data provider rate limit reached')
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'Conflict data provider denied access or the token expired')
                if response.status_code != 200:
                    raise HTTPException(502, 'Conflict data provider request failed')
                pieces, size = [], 0
                async for part in response.aiter_bytes():
                    size += len(part)
                    if size > _MAX_BODY:
                        raise HTTPException(502, 'Conflict data provider response exceeds size limit')
                    pieces.append(part)
        data = json.loads(b''.join(pieces).decode('utf-8', errors='strict'))
        if not isinstance(data, dict):
            raise ValueError('Expected a JSON object')
        return data
    except HTTPException:
        raise
    except (httpx.HTTPError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(502, 'Conflict data provider returned an invalid response') from exc


def _date(value: object) -> str:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return ''
    try:
        date.fromisoformat(value)
    except ValueError:
        return ''
    return value


def _event(value: str, start: str, source: str, record_id: str, relation: str,
           *, notes: str, citation: str) -> dict:
    return {'type': 'Event', 'label': _text(value, 130), 'relation': relation,
            'sourceUrl': source, 'externalId': record_id,
            'citation': _text(citation, 350), 'notes': _text(notes, 950),
            'confidence': 'Unverified'}


def _result(provider: str, subject: str, findings: list[dict], notice: str) -> dict:
    return {'provider': provider, 'subject': subject,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'checkedAt': _utc(), 'notice': notice}


def _ucdp_events(data: dict, code: int, start: str, end: str) -> list[dict]:
    rows = data.get('Result')
    if not isinstance(rows, list):
        raise HTTPException(502, 'UCDP GED response has no Result array')
    findings, seen = [], set()
    for row in rows[:_LIMIT * 3]:
        if not isinstance(row, dict) or _integer(row.get('country_id'), 1, 999) != code:
            continue
        eid = _integer(row.get('id'), 1)
        when = _date(row.get('date_start'))
        end_when = _date(row.get('date_end')) if row.get('date_end') is not None else when
        if eid is None or not when or not end_when or end_when < start or end_when > end or eid in seen:
            continue
        seen.add(eid)
        actor = _text(row.get('dyad_name') or row.get('conflict_name') or row.get('country'), 125)
        country = _text(row.get('country'), 70)
        class_code = _integer(row.get('type_of_violence'), 1, 3)
        classification = _VIOLENCE.get(class_code, 'uncategorized')
        best = _integer(row.get('best'), 0)
        prec = _integer(row.get('date_prec'), 1, 9)
        label = f'{when}: {actor or country or "UCDP event"}'
        notes = (f'UCDP GED {_UCDP_VERSION}; event date range {when} to {end_when}; '
                 f'country {country or code} (GW code {code}); category {classification}; '
                 f'coded best fatality estimate {best if best is not None else "not supplied"}; '
                 f'date precision code {prec if prec is not None else "not supplied"}. '
                 'Coded source estimate, not independently established fact; dataset order is not chronological.')
        findings.append(_event(label, when, _UCDP_SOURCE, f'UCDP-GED:{_UCDP_VERSION}:{eid}',
                               'coded as a UCDP GED event', notes=notes,
                               citation=f'UCDP GED {_UCDP_VERSION}, event ID {eid}'))
        if len(findings) >= _LIMIT:
            break
    return findings


async def ucdp_ged(value: str) -> dict:
    code = _country_code(value)
    token = _credential('ATLAS_UCDP_API_TOKEN')
    start = _range('ATLAS_UCDP_START_DATE', '2025-01-01')
    end = _range('ATLAS_UCDP_END_DATE', '2025-12-31')
    if start > end:
        raise HTTPException(503, 'UCDP date range is invalid')
    params = {'Country': code, 'StartDate': start, 'EndDate': end,
              'pagesize': _LIMIT, 'page': 1}
    data = await _request(_UCDP, params=params, headers={'x-ucdp-access-token': token})
    findings = _ucdp_events(data, code, start, end)
    return _result('UCDP GED', value, findings,
                   f'One token-authenticated, country-filtered page of UCDP GED {_UCDP_VERSION} events '
                   f'({start}–{end}); at most {_LIMIT} findings. Not an exhaustive or chronologically sorted sample. '
                   'GED event classes and fatality estimates are coded research data, not confirmed incidents.')


def _acled_events(data: dict, country: str, start: str, end: str) -> list[dict]:
    if (not isinstance(data, dict) or data.get('status') not in (None, 200, '200')
            or not isinstance(data.get('data'), list)):
        raise HTTPException(502, 'ACLED response has an unexpected schema or status')
    seen, findings = set(), []
    for row in data['data'][:_LIMIT * 3]:
        if not isinstance(row, dict) or _text(row.get('country'), 110).casefold() != country.casefold():
            continue
        when = _date(row.get('event_date'))
        eid = row.get('event_id_cnty')
        if (not when or when < start or when > end or not isinstance(eid, str)
                or not _SAFE_ID.fullmatch(eid) or eid in seen):
            continue
        seen.add(eid)
        kind = _text(row.get('event_type'), 75)
        subtype = _text(row.get('sub_event_type'), 100)
        location = _text(row.get('location'), 85)
        actor1 = _text(row.get('actor1'), 85)
        actor2 = _text(row.get('actor2'), 85)
        fatalities = _integer(row.get('fatalities'), 0)
        source = _text(row.get('source'), 200)
        label = f'{when}: {kind or "ACLED event"} — {location or country}'
        notes = (f'Country {country}; event date {when}; subtype {subtype or "not stated"}; '
                 f'coded actors {actor1 or "not stated"} / {actor2 or "not stated"}; '
                 f'coded fatalities {fatalities if fatalities is not None else "not supplied"}; '
                 f'cited reporter {source or "not supplied"}. '
                 'Provider classifications, actor assignments and fatality estimates require verification.')
        findings.append(_event(label, when, _ACLED_SOURCE, f'ACLED:{eid}',
                               'coded as an ACLED political event', notes=notes,
                               citation=f'ACLED event {eid} (dataset; not a direct event permalink)'))
        if len(findings) >= _LIMIT:
            break
    return findings


async def acled_country(value: str) -> dict:
    country = _topic(value)
    if (_CODE.fullmatch(country) or not re.fullmatch(r"[\w\s().,'’&-]{3,95}", country, re.UNICODE)):
        raise HTTPException(422, 'ACLED requires a saved Place with a country name')
    token = _credential('ATLAS_ACLED_ACCESS_TOKEN')
    end = _today()
    start = end - timedelta(days=89)
    params = {'_format': 'json', 'country': country, 'event_date': f'{start}|{end}',
              'event_date_where': 'BETWEEN', 'limit': _LIMIT, 'page': 1}
    data = await _request(_ACLED, params=params,
                          headers={'Authorization': f'Bearer {token}'})
    findings = _acled_events(data, country, start.isoformat(), end.isoformat())
    return _result('ACLED', country, findings,
                   'One OAuth-authenticated, exact-country first page from the last 90 days. '
                   'ACLED access and redistribution depend on the account licence; '
                   'provider event classifications are not judicial or independent findings.')


def _public_article_url(url: object) -> str:
    if not isinstance(url, str) or len(url) > 1100:
        return ''
    try:
        parsed = urlsplit(url)
        if (parsed.scheme.lower() != 'https' or not parsed.hostname or parsed.username
                or parsed.password or parsed.port not in (None, 443)
                or any(ord(c) < 32 for c in url) or '\\' in url):
            return ''
        host = parsed.hostname.lower().rstrip('.')
        if ('.' not in host or host.endswith(('.local', '.internal', '.localhost', '.test', '.invalid'))
                or host.split('.')[-1].isdigit()):
            return ''
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            if not addr.is_global:
                return ''
        return url
    except ValueError:
        return ''


def _gdelt_articles(data: dict) -> list[dict]:
    rows = data.get('articles')
    if not isinstance(rows, list):
        raise HTTPException(502, 'GDELT DOC response has no articles array')
    seen, findings = set(), []
    for row in rows[:_LIMIT * 3]:
        if not isinstance(row, dict):
            continue
        url = _public_article_url(row.get('url'))
        title = _text(row.get('title'), 130)
        if not url or not title or url in seen:
            continue
        seen.add(url)
        seen_date = _text(row.get('seendate'), 30)
        source = _text(row.get('domain'), 90)
        language = _text(row.get('language'), 60)
        notes = (f'GDELT index publication/observation field {seen_date or "not supplied"}; '
                 f'publisher domain {source or "not supplied"}; language {language or "not supplied"}. '
                 'Article search hit, NOT a verified political or conflict event; verify publisher and claims.')
        findings.append({'type': 'Document', 'label': title,
                         'relation': 'mentioned in GDELT indexed news coverage',
                         'sourceUrl': url, 'externalId': 'GDELT-DOC:' + sha256(url.encode('utf-8')).hexdigest()[:24],
                         'citation': f'GDELT DOC 2.0 article reference — {source or "publisher unknown"}',
                         'notes': _text(notes, 950), 'confidence': 'Unverified'})
        if len(findings) >= _LIMIT:
            break
    return findings


async def gdelt_coverage(value: str) -> dict:
    topic = _topic(value)
    data = await _request(_GDELT, params={'query': f'"{topic}"',
                                           'mode': 'artlist', 'format': 'json',
                                           'maxrecords': _LIMIT, 'timespan': '14d'})
    findings = _gdelt_articles(data)
    return _result('GDELT DOC', topic, findings,
                   'One public GDELT DOC 2.0 news-index search (last 14 days, at most 15 articles). '
                   'This is media-coverage discovery, not GDELT coded-events data or independent incident verification.')
