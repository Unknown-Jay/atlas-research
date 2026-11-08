"""Atlas v0.34.2.2: reviewed, single-page SecurityTrails historical DNS.

Each transform executes ONE fixed HTTPS GET for one hostname and RR type. The
Transform Hub requires a saved Domain entity, editor permissions, and explicit
credit consent. This module never scans, imports evidence, or writes graphs.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
from ipaddress import ip_address, IPv4Address, IPv6Address
import json
import os
import re

import httpx
from fastapi import HTTPException


API_ROOT = 'https://api.securitytrails.com/v1/history/'
TYPES = frozenset({'a', 'aaaa', 'mx', 'ns'})
MAX_RESPONSE_BYTES = 1_000_000
MAX_RECORDS = 100
MAX_VALUES_PER_RECORD = 50
MAX_FINDINGS = 24
_HOST_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')
_DATE = re.compile(r'\d{4}-\d{2}-\d{2}\Z')


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _domain(raw: object) -> str:
    """Reject URL/port/path, local hostnames, control chars, wildcards and IDN unicode.

    Punycode domains are acceptable; no DNS resolution is performed here.
    """
    if not isinstance(raw, str) or raw != raw.strip() or not 4 <= len(raw) <= 253:
        raise HTTPException(422, 'SecurityTrails requires a saved, valid ASCII DNS hostname')
    value = raw.lower()
    parts = value.split('.')
    if (len(parts) < 2 or any(not _HOST_LABEL.fullmatch(p) for p in parts)
            or len(parts[-1]) < 2 or parts[-1].isdigit()
            or parts[-1] in {'local', 'localhost', 'internal', 'invalid'}):
        raise HTTPException(422, 'SecurityTrails requires a valid public DNS hostname')
    return value


def _key() -> str:
    value = os.getenv('ATLAS_SECURITYTRAILS_API_KEY', '').strip()
    if (not value or value.lower().startswith(('your_', 'replace_', 'example_'))
            or any(ord(ch) < 33 or ord(ch) > 126 for ch in value)):
        raise HTTPException(503, 'SecurityTrails API key is not configured')
    return value


def _date(raw: object) -> str:
    if not isinstance(raw, str) or not _DATE.fullmatch(raw):
        return ''
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        return ''


def _rr_value(raw: object, record_type: str) -> tuple[str, str] | None:
    """Normalize only typed, well-formed DNS observations from the provider."""
    if isinstance(raw, dict):
        if record_type in {'a', 'aaaa'}:
            raw = raw.get('ip')
        else:
            raw = next((raw[k] for k in ('nameserver', 'exchange', 'hostname', 'host', 'target', 'value')
                        if isinstance(raw.get(k), str)), None)
    if not isinstance(raw, str):
        return None
    if record_type in {'a', 'aaaa'}:
        try:
            ip = ip_address(raw)
        except ValueError:
            return None
        if not ip.is_global or (record_type == 'a' and not isinstance(ip, IPv4Address)) or (record_type == 'aaaa' and not isinstance(ip, IPv6Address)):
            return None
        return ('IP Address', str(ip))
    try:
        return ('Domain', _domain(raw.rstrip('.')))
    except HTTPException:
        return None


def _source(hostname: str, record_type: str) -> str:
    # This API reference contains NO credentials. Browsers may require auth.
    return f'{API_ROOT}{hostname}/dns/{record_type}?page=1'


def _parse(hostname: str, record_type: str, payload: dict) -> tuple[list[dict], str]:
    if not isinstance(payload, dict) or not isinstance(payload.get('records'), list):
        raise HTTPException(502, 'SecurityTrails returned an invalid DNS history response')
    returned_name = payload.get('hostname', payload.get('domain'))
    if returned_name is not None and (not isinstance(returned_name, str) or returned_name.lower() != hostname):
        raise HTTPException(502, 'SecurityTrails returned history for a different hostname')
    returned_type = payload.get('type')
    if returned_type is not None and (not isinstance(returned_type, str) or returned_type.lower().split('/')[0] != record_type):
        raise HTTPException(502, 'SecurityTrails returned a different DNS record type')
    pages = payload.get('pages', 1)
    if not isinstance(pages, int) or isinstance(pages, bool) or pages < 0:
        raise HTTPException(502, 'SecurityTrails returned an invalid page count')
    records = payload['records']
    findings: list[dict] = []
    seen = set()
    checked = _utc()
    source = _source(hostname, record_type)
    for record in records[:MAX_RECORDS]:
        if not isinstance(record, dict) or not isinstance(record.get('values'), list):
            continue
        first = _date(record.get('first_seen'))
        last = _date(record.get('last_seen'))
        if not first or not last or last < first:
            continue
        for raw in record['values'][:MAX_VALUES_PER_RECORD]:
            value = _rr_value(raw, record_type)
            if value is None:
                continue
            entity_type, label = value
            identity = (entity_type, label, first, last)
            if identity in seen:
                continue
            seen.add(identity)
            digest = sha256(f'{hostname}|{record_type}|{label}|{first}|{last}'.encode()).hexdigest()[:30]
            findings.append({
                'type': entity_type,
                'label': label,
                'relation': f'historically observed DNS {record_type.upper()} for {hostname}',
                'sourceUrl': source,
                'citation': (f'SecurityTrails historical DNS {record_type.upper()} for {hostname}; '
                             f'first seen {first}; last seen {last}; page 1; retrieved {checked}'),
                'externalId': f'st:{record_type}:{digest}',
                'notes': ('Historical provider observation only. The dates reflect SecurityTrails visibility, '
                          'not necessarily the true start/end of DNS configuration. '
                          'Historical association is NOT evidence of current hosting or common ownership.'),
                'confidence': 'Unverified',
            })
            if len(findings) == MAX_FINDINGS:
                break
        if len(findings) == MAX_FINDINGS:
            break
    note = (f'One read-only, credit-using SecurityTrails {record_type.upper()} history lookup for {hostname}; '
            f'first page only (provider reports {pages} page(s)); '
            f'{len(findings)} review candidates from {len(records)} returned record sets. '
            'Other pages are NOT fetched. No active DNS scan, automatic graph writes or ownership claims.')
    if len(records) > MAX_RECORDS or len(findings) == MAX_FINDINGS:
        note += ' Results capped; additional records or values may be omitted.'
    return findings, note


async def history(hostname: str, record_type: str) -> dict:
    """Single, bounded, no-retry request; billable consent is enforced by Hub."""
    if record_type not in TYPES:
        raise HTTPException(422, 'Unsupported SecurityTrails history record type')
    domain = _domain(hostname)
    key = _key()
    source = _source(domain, record_type)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False,
            trust_env=False, headers={'APIKEY': key, 'Accept': 'application/json'},
        ) as client:
            async with client.stream('GET', source) as response:
                code = response.status_code
                if code == 404:
                    return {'provider': 'SecurityTrails DNS history', 'subject': domain, 'findings': [],
                            'notice': 'No accessible historical DNS record; missing data or account entitlement. No graph writes.'}
                if code == 401:
                    raise HTTPException(503, 'SecurityTrails rejected the configured API key')
                if code == 403:
                    raise HTTPException(403, 'SecurityTrails history access is not included in this account or is restricted')
                if code in {402, 409}:
                    raise HTTPException(503, 'SecurityTrails subscription or account status prevents this lookup')
                if code == 429:
                    raise HTTPException(429, 'SecurityTrails request quota or rate limit reached; no retry performed')
                if code == 503:
                    raise HTTPException(503, 'SecurityTrails temporarily unavailable')
                if code != 200:
                    raise HTTPException(502, 'SecurityTrails returned an unsuccessful DNS history response')
                parts, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, 'SecurityTrails DNS history response exceeds the safety limit')
                    parts.append(chunk)
    except HTTPException:
        raise
    except (httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(502, 'SecurityTrails API could not be reached') from exc
    try:
        payload = json.loads(b''.join(parts))
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(502, 'SecurityTrails returned invalid JSON') from exc
    findings, notice = _parse(domain, record_type, payload)
    return {'provider': 'SecurityTrails DNS history', 'subject': domain,
            'findings': findings, 'notice': notice}
