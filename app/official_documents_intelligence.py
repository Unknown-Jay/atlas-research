"""Atlas v0.35.1: public UN records and opt-in ReliefWeb report discovery.

Fixed provider endpoints only; bounded metadata requests; no document downloads,
provider-target URL fetching, bulk export, graph writes, or content trust promotion.
ReliefWeb requires a pre-approved application name for every request.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

import httpx
from fastapi import HTTPException

_UN_SEARCH = 'https://digitallibrary.un.org/search'
_RELIEFWEB = 'https://api.reliefweb.int/v2/reports'
_UN_RECORD = 'https://digitallibrary.un.org/record/'
_RW_RECORD = 'https://reliefweb.int/node/'
_MAX_BODY = 350_000
_MAX_RESULTS = 12
_MAX_QUERY = 110
_TEXT_LIMIT = 260
_RECORD_ID = re.compile(r'[1-9][0-9]{0,11}\Z')
_APPNAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{3,100}\Z')
_BAD_QUERY = re.compile(r'[\x00-\x1f\x7f<>\\]')


def _text(value: object, limit: int = _TEXT_LIMIT) -> str:
    if not isinstance(value, str):
        return ''
    return ' '.join(value.split())[:limit]


def _topic(value: str) -> str:
    # Search by an already saved Atlas entity label. Not a user-supplied URL.
    if (not isinstance(value, str) or value != value.strip()
            or not 3 <= len(value) <= _MAX_QUERY or _BAD_QUERY.search(value)
            or not re.search(r'[^\W_]', value, re.UNICODE)):
        raise HTTPException(422, 'Select an existing entity with a readable search label')
    return value


def _appname() -> str:
    value = os.getenv('ATLAS_RELIEFWEB_APPNAME', '').strip()
    if not _APPNAME.fullmatch(value) or value.lower().startswith(('your_', 'replace_', 'example_')):
        raise HTTPException(503, 'A pre-approved ATLAS_RELIEFWEB_APPNAME is required')
    return value


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


async def _request(url: str, *, params: dict | None = None, payload: dict | None = None) -> str:
    """One fixed-origin request, byte-limited, no redirects, proxy or arbitrary targets."""
    if url not in (_UN_SEARCH, _RELIEFWEB):
        raise ValueError('Unexpected provider endpoint')
    method = 'POST' if url == _RELIEFWEB else 'GET'
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(18.0, connect=5.0),
                                     trust_env=False, follow_redirects=False) as client:
            async with client.stream(method, url, params=params, json=payload,
                                     headers={'User-Agent': 'AtlasResearch/0.35.1 (metadata-only)',
                                              'Accept': 'application/json' if url == _RELIEFWEB else 'application/xml'}) as res:
                if res.status_code == 429:
                    raise HTTPException(429, 'Provider rate limit reached; retry later')
                if res.status_code in (401, 403):
                    raise HTTPException(503, 'Provider denied access; check credentials or permissions')
                if res.status_code >= 400 or res.status_code != 200:
                    raise HTTPException(502, 'Document provider unavailable')
                blocks, size = [], 0
                async for part in res.aiter_bytes():
                    size += len(part)
                    if size > _MAX_BODY:
                        raise HTTPException(502, 'Provider metadata response exceeds the size limit')
                    blocks.append(part)
        return b''.join(blocks).decode('utf-8', errors='strict')
    except HTTPException:
        raise
    except (httpx.HTTPError, UnicodeError) as exc:
        raise HTTPException(502, 'Document provider request failed') from exc


def _marc_fields(record: ET.Element, tag: str, code: str = 'a') -> list[str]:
    values = []
    for field in record.iter():
        if field.tag.rsplit('}', 1)[-1] != 'datafield' or field.get('tag') != tag:
            continue
        for sub in field:
            if sub.tag.rsplit('}', 1)[-1] == 'subfield' and sub.get('code') == code:
                text = _text(sub.text)
                if text:
                    values.append(text)
    return values


def _un_records(raw: str) -> list[dict]:
    """Parse namespace-aware MARCXML record metadata; reject DTD/entities."""
    if '<!DOCTYPE' in raw.upper() or '<!ENTITY' in raw.upper():
        raise HTTPException(502, 'Unsupported UN Library XML declaration')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise HTTPException(502, 'UN Library metadata was not valid XML') from exc
    if root.tag.rsplit('}', 1)[-1] != 'collection':
        raise HTTPException(502, 'Unexpected UN Library response format')
    out, seen = [], set()
    for record in root:
        if record.tag.rsplit('}', 1)[-1] != 'record':
            continue
        ids = [_text(c.text, 30) for c in record
               if c.tag.rsplit('}', 1)[-1] == 'controlfield' and c.get('tag') == '001']
        recid = ids[0] if ids else ''
        if not _RECORD_ID.fullmatch(recid) or recid in seen:
            continue
        titles = _marc_fields(record, '245')
        if not titles:
            continue
        title = _text(' '.join(titles), 130)
        if not title:
            continue
        symbols = _marc_fields(record, '191') + _marc_fields(record, '791')
        authors = _marc_fields(record, '110') + _marc_fields(record, '710')
        dates = _marc_fields(record, '269') + _marc_fields(record, '260', 'c')
        out.append({'id': recid, 'title': title, 'symbol': _text(symbols[0], 90) if symbols else '',
                    'author': _text(authors[0], 100) if authors else '',
                    'date': _text(dates[0], 50) if dates else ''})
        seen.add(recid)
        if len(out) >= _MAX_RESULTS:
            break
    return out


async def un_digital_library(value: str) -> dict:
    """Discover up to 12 UN bibliographic records for a saved entity label."""
    topic = _topic(value)
    raw = await _request(_UN_SEARCH, params={'p': topic, 'of': 'xm', 'rg': str(_MAX_RESULTS),
                                             'jrec': '1', 'ln': 'en', 'ap': '0'})
    records = _un_records(raw)
    findings = []
    for r in records:
        detail = '; '.join(part for part in (f"Symbol: {r['symbol']}" if r['symbol'] else '',
                          f"Date: {r['date']}" if r['date'] else '',
                          f"Creator: {r['author']}" if r['author'] else '') if part)
        findings.append({'type': 'Document', 'label': r['title'],
                         'relation': 'appears in UN document search',
                         'sourceUrl': _UN_RECORD + r['id'],
                         'externalId': 'UN-DL:' + r['id'],
                         'citation': f"United Nations Digital Library, record {r['id']}" +
                                     (f", {r['symbol']}" if r['symbol'] else ''),
                         'notes': (detail + '. ' if detail else '') +
                                  'Bibliographic search result; relevance and primary document require analyst verification.',
                         'confidence': 'Unverified'})
    return {'provider': 'UN Digital Library', 'subject': topic,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'checkedAt': _utc(),
            'notice': 'One public MARCXML metadata search. Records may be citation-only; no PDF downloaded. '
                      'Search matches do not establish relevance, completeness or factual accuracy.'}


def _rw_date(data: object) -> str:
    if not isinstance(data, dict):
        return ''
    return _text(data.get('original') or data.get('created'), 48)


def _rw_sources(data: object) -> str:
    if not isinstance(data, list):
        return ''
    return ', '.join(_text(s.get('name'), 90) for s in data[:3]
                     if isinstance(s, dict) and _text(s.get('name'), 90))[:220]


def _reliefweb_records(raw: str) -> list[dict]:
    try:
        data = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(502, 'ReliefWeb returned invalid JSON') from exc
    if not isinstance(data, dict) or not isinstance(data.get('data'), list):
        raise HTTPException(502, 'Unexpected ReliefWeb response format')
    results, seen = [], set()
    for item in data['data'][:_MAX_RESULTS * 2]:
        if not isinstance(item, dict):
            continue
        rid = str(item.get('id') or '')
        fields = item.get('fields')
        if not _RECORD_ID.fullmatch(rid) or rid in seen or not isinstance(fields, dict):
            continue
        title = _text(fields.get('title'), 130)
        if not title:
            continue
        date = _rw_date(fields.get('date'))
        sources = _rw_sources(fields.get('source'))
        primary = fields.get('primary_country')
        country = _text(primary.get('name'), 80) if isinstance(primary, dict) else ''
        results.append({'id': rid, 'title': title, 'date': date,
                        'sources': sources, 'country': country})
        seen.add(rid)
        if len(results) >= _MAX_RESULTS:
            break
    return results


async def reliefweb_reports(value: str) -> dict:
    """One approved-appname ReliefWeb query for published humanitarian reports."""
    topic = _topic(value)
    appname = _appname()
    # Fixed JSON payload: no custom filters, arbitrary fields or pagination.
    payload = {'query': {'value': topic, 'operator': 'AND'},
               'profile': 'list', 'limit': _MAX_RESULTS, 'offset': 0,
               'sort': ['date:desc']}
    raw = await _request(_RELIEFWEB, params={'appname': appname}, payload=payload)
    findings = []
    for r in _reliefweb_records(raw):
        detail = '; '.join(part for part in (f"Published: {r['date']}" if r['date'] else '',
                          f"Source: {r['sources']}" if r['sources'] else '',
                          f"Primary country: {r['country']}" if r['country'] else '') if part)
        findings.append({'type': 'Document', 'label': r['title'],
                         'relation': 'appears in humanitarian report search',
                         'sourceUrl': _RW_RECORD + r['id'],
                         'externalId': 'ReliefWeb:' + r['id'],
                         'citation': f"ReliefWeb report {r['id']}" +
                                     (f" — {r['sources']}" if r['sources'] else ''),
                         'notes': (detail + '. ' if detail else '') +
                                  'ReliefWeb aggregates reports by named sources; publication date and claims require verification.',
                         'confidence': 'Unverified'})
    return {'provider': 'ReliefWeb', 'subject': topic,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'checkedAt': _utc(),
            'notice': 'One bounded published-report metadata query using an approved application name. '
                      'No report contents or attachments downloaded. Reports reflect the original publishers, not ReliefWeb verification.'}
