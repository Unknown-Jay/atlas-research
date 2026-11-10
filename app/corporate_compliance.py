"""v0.34.4 read-only company registry search and organization sanctions screening.

Results are *provider observations*, never identity, ownership, legal or sanctions
conclusions. The Transform Hub performs authenticated case/editor authorization,
explicit credit consent, daily provider-operation reservation and review/import.
This module makes one fixed-host HTTPS request per user-invoked transform.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re

import httpx
from fastapi import HTTPException

_MAX_BODY = 600_000
_MAX_RESULTS = 8
_OC = 'https://api.opencorporates.com/v0.4/companies/search'
_OS = 'https://api.opensanctions.org/match/default'
_OS_ENTITIES = 'https://api.opensanctions.org/entities/'
_OS_PUBLIC_ENTITIES = 'https://www.opensanctions.org/entities/'
SANCTIONS_HISTORY_ID = 'opensanctions_designation_history'
_OC_CODE = re.compile(r'[a-z]{2}(?:_[a-z0-9]{1,8})?\Z')
_OC_NUMBER = re.compile(r'[A-Za-z0-9][A-Za-z0-9.\-]{0,49}\Z')
_OS_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{5,100}\Z')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _name(value: object) -> str:
    """This transform accepts the label of an existing Organization, not a URL."""
    if (not isinstance(value, str) or value != value.strip()
            or not 2 <= len(value) <= 130
            or not any(c.isalpha() for c in value)
            or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or '://' in value or '<' in value or '>' in value):
        raise HTTPException(422, 'A saved organization name is required')
    return value


def _secret(key: str) -> str:
    value = os.getenv(key, '').strip()
    if not value or value.lower().startswith(('your_', 'replace_', 'example_')):
        raise HTTPException(503, 'Provider API credential not configured')
    return value


def _short(value: object, maximum: int = 150) -> str:
    if not isinstance(value, str):
        return ''
    return ' '.join(value.split())[:maximum]


async def _request_json(method: str, url: str, *, headers: dict[str, str],
                        params: dict | None = None, body: dict | None = None) -> dict:
    """Bounded JSON from an allowlisted static endpoint; no redirects or env proxy."""
    is_entity_lookup = (method == 'GET' and url.startswith(_OS_ENTITIES)
                        and _OS_ID.fullmatch(url.removeprefix(_OS_ENTITIES)))
    if (method, url) not in {('GET', _OC), ('POST', _OS)} and not is_entity_lookup:
        raise ValueError('Unexpected provider operation')
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=False,
                                     trust_env=False) as client:
            async with client.stream(method, url, headers=headers, params=params,
                                     json=body) as response:
                if response.status_code == 429:
                    raise HTTPException(429, 'Provider rate limit reached')
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'Provider API access or entitlement denied')
                if response.status_code != 200:
                    raise HTTPException(502, 'Provider lookup unavailable')
                pieces, size = [], 0
                async for piece in response.aiter_bytes():
                    size += len(piece)
                    if size > _MAX_BODY:
                        raise HTTPException(502, 'Provider response exceeded safety limit')
                    pieces.append(piece)
        result = json.loads(b''.join(pieces))
        if not isinstance(result, dict):
            raise ValueError('Unexpected provider document')
        return result
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, UnicodeError, TypeError) as exc:
        raise HTTPException(502, 'Provider response unavailable or invalid') from exc


async def opencorporates_company_search(value: str) -> dict:
    """One candidate-oriented name search, not confirmed company identification."""
    name = _name(value)
    key = _secret('ATLAS_OPENCORPORATES_API_TOKEN')
    data = await _request_json('GET', _OC,
        headers={'X-API-TOKEN': key, 'Accept': 'application/json'},
        params={'q': name, 'per_page': _MAX_RESULTS, 'order': 'score'})
    results = data.get('results')
    if not isinstance(results, dict):
        raise HTTPException(502, 'Provider response schema changed')
    wrapper = results.get('companies')
    if not isinstance(wrapper, list):
        raise HTTPException(502, 'Provider response schema changed')
    findings, seen = [], set()
    checked = _now()
    for row in wrapper[:_MAX_RESULTS]:
        if not isinstance(row, dict):
            continue
        item = row.get('company')
        if not isinstance(item, dict):
            continue
        candidate = _short(item.get('name'), 130)
        jurisdiction = _short(item.get('jurisdiction_code'), 24).lower()
        number = _short(item.get('company_number'), 50)
        if (not candidate or not _OC_CODE.fullmatch(jurisdiction)
                or not _OC_NUMBER.fullmatch(number)):
            continue
        uid = (jurisdiction, number)
        if uid in seen:
            continue
        seen.add(uid)
        source = f'https://opencorporates.com/companies/{jurisdiction}/{number}'
        status = _short(item.get('current_status'), 60) or 'not reported'
        incorporation = _short(item.get('incorporation_date'), 24) or 'not reported'
        findings.append({
            'type': 'Organization', 'label': candidate,
            'relation': 'possible registry match; requires jurisdiction and identifier verification',
            'externalId': f'oc:{jurisdiction}:{number}'[:80],
            'sourceUrl': source,
            'citation': f'OpenCorporates company name search; retrieved {checked}; {jurisdiction}/{number}',
            'notes': (f'Provider-reported jurisdiction {jurisdiction}, company number {number}; '
                      f'current status: {status}; incorporation: {incorporation}. '
                      'Name-search candidate only; verify registry identifiers and primary filings.'),
            'confidence': 'Unverified',
        })
    return {'provider': 'OpenCorporates', 'subject': name,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'notice': ('Company-name search is not definitive identification, beneficial ownership, '
                       'or evidence of control. Validate company number, jurisdiction and filings. '
                       'Only the first result page is shown; absence is not proof of non-registration.')}


def _values(properties: dict, key: str, *, limit: int = 3, width: int = 50) -> str:
    values = properties.get(key)
    if not isinstance(values, list):
        return ''
    return ', '.join(value for item in values[:limit] if (value := _short(item, width)))


def designation_candidate_id(label: str) -> str:
    prefix = 'OpenSanctions candidate '
    if label.startswith(prefix) and _OS_ID.fullmatch(label[len(prefix):]):
        return label[len(prefix):]
    raise HTTPException(422, 'Select a Dataset labeled OpenSanctions candidate followed by a record ID')


async def opensanctions_company_screen(value: str) -> dict:
    """One organization-only, sanctions-topic-screening request; no PEP/person scan."""
    name = _name(value)
    key = _secret('ATLAS_OPENSANCTIONS_API_KEY')
    data = await _request_json('POST', _OS,
        headers={'Authorization': f'ApiKey {key}', 'Accept': 'application/json'},
        params={'topics': 'sanction', 'limit': 5},
        body={'queries': {'company': {'schema': 'Company',
                                     'properties': {'name': [name]}}}})
    responses = data.get('responses')
    obj = responses.get('company') if isinstance(responses, dict) else None
    rows = obj.get('results') if isinstance(obj, dict) else None
    if not isinstance(rows, list) or obj.get('status', 200) != 200:
        raise HTTPException(502, 'Provider did not return successful company screening results')
    findings, seen = [], set()
    checked = _now()
    for row in rows[:5]:
        if not isinstance(row, dict) or row.get('schema') != 'Company':
            continue
        ident = row.get('id')
        if not isinstance(ident, str) or not _OS_ID.fullmatch(ident) or ident in seen:
            continue
        seen.add(ident)
        candidate = _short(row.get('caption'), 130) or 'Unnamed company record'
        score = row.get('score')
        if not isinstance(score, (int, float)) or isinstance(score, bool) or not 0 <= score <= 1:
            continue
        properties = row.get('properties')
        properties = properties if isinstance(properties, dict) else {}
        tags = properties.get('topics', [])
        if not isinstance(tags, list):
            tags = []
        tags = [_short(t, 48) for t in tags if isinstance(t, str)][:8]
        datasets = row.get('datasets', [])
        if not isinstance(datasets, list):
            datasets = []
        datasets = [_short(d, 48) for d in datasets if isinstance(d, str)][:6]
        findings.append({
            'type': 'Dataset', 'label': f'OpenSanctions candidate {ident}'[:130],
            'relation': 'potential organization screening match; requires independent confirmation',
            'externalId': ident[:80],
            'sourceUrl': f'{_OS_PUBLIC_ENTITIES}{ident}/',
            'citation': f'OpenSanctions name-only company screening; retrieved {checked}; match score {score:.3f}',
            'notes': (f'Candidate name: {candidate}; provider similarity score: {score:.3f}; '
                      f'provider match flag: {row.get("match") is True}; '
                      f'candidate jurisdiction: {_values(properties, "jurisdiction") or "not supplied"}; '
                      f'registration number: {_values(properties, "registrationNumber") or "not supplied"}; '
                      f'provider topics: {", ".join(tags) or "not supplied"}; '
                      f'provider datasets: {", ".join(datasets) or "not supplied"}. '
                      'Name-only screening is not an identification, sanctions determination, '
                      'legal opinion, or evidence of wrongdoing.'),
            'confidence': 'Unverified',
        })
    return {'provider': 'OpenSanctions', 'subject': name,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'notice': (f'{len(findings)} potential company matches shown (up to five). '
                       'Compare jurisdiction and registration numbers. Similarity scores describe identity '
                       'matching, not financial risk. No result is not sanctions clearance: coverage, jurisdictions, update times and '
                       'thresholds vary. Check primary sanctions authority and organization identifiers.')}


async def opensanctions_designation_history(label: str) -> dict:
    """Retrieve bounded designation observations for one explicitly selected record."""
    ident = designation_candidate_id(label)
    key = _secret('ATLAS_OPENSANCTIONS_API_KEY')
    data = await _request_json('GET', _OS_ENTITIES + ident,
        headers={'Authorization': f'ApiKey {key}', 'Accept': 'application/json'},
        params={'nested': 'true'})
    properties = data.get('properties')
    if data.get('id') != ident or data.get('schema') != 'Company' or not isinstance(properties, dict):
        raise HTTPException(502, 'Provider record did not match the selected company candidate')
    sanctions = properties.get('sanctions', [])
    if not isinstance(sanctions, list):
        raise HTTPException(502, 'Provider designation schema changed')

    findings, seen = [], set()
    checked = _now()
    for row in sanctions[:_MAX_RESULTS]:
        if not isinstance(row, dict) or row.get('schema') != 'Sanction':
            continue
        record_id, fields = row.get('id'), row.get('properties')
        if (not isinstance(record_id, str) or not _OS_ID.fullmatch(record_id)
                or record_id in seen or not isinstance(fields, dict)):
            continue
        if not isinstance(fields.get('entity'), list) or ident not in fields['entity']:
            continue
        seen.add(record_id)
        authority = _values(fields, 'authority', limit=1, width=80)
        program = _values(fields, 'program', limit=1) or _values(fields, 'programId', limit=1)
        jurisdiction = _values(fields, 'country', limit=2, width=12)
        reference = _values(fields, 'authorityId', limit=1)
        listed = _values(fields, 'listingDate', limit=1, width=24)
        start = _values(fields, 'startDate', limit=1, width=24)
        end = _values(fields, 'endDate', limit=1, width=24)
        amended = _values(fields, 'modifiedAt', limit=1, width=24)
        datasets = _values(row, 'datasets', limit=3)
        findings.append({
            'type': 'Dataset', 'label': f'OpenSanctions designation {record_id}',
            'relation': 'provider-reported designation for the candidate record',
            'externalId': record_id,
            'sourceDatasets': datasets,
            'sourceUrl': f'{_OS_PUBLIC_ENTITIES}{ident}/',
            'citation': (f'OpenSanctions nested designation {record_id}; candidate {ident}; '
                         f'retrieved {checked}; datasets: {datasets or "unreported"}'),
            'notes': (f'Authority: {authority or "unreported"}; jurisdiction: {jurisdiction or "unreported"}; '
                      f'program: {program or "unreported"}; reference: {reference or "unreported"}. '
                      f'Listed: {listed or "unreported"}; effective: {start or "unreported"}; '
                      f'end: {end or "unreported"}; amended: {amended or "unreported"}.'),
            'confidence': 'Unverified',
        })

    coverage = (f'Showing {len(findings)} observations from the first '
                f'{min(len(sanctions), _MAX_RESULTS)} provider records.'
                if sanctions else 'The provider returned no nested designation records.')
    return {'provider': 'OpenSanctions', 'subject': label, 'findings': findings,
            'notice': (f'{coverage} Dates and jurisdiction are as reported. '
                       'Verify the candidate identity and current status with the issuing authority. '
                       'A missing record or date does not establish clearance.')}
