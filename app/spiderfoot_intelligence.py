"""v0.34.1: read-only intake from completed, matching SpiderFoot OSS scans.

This adapter never initiates, alters or deletes scans. A saved Atlas node is the
only query subject; the configured SpiderFoot host is an administrator setting.
Returned observations are unverified candidates for the existing review UI.
"""
from __future__ import annotations

from ipaddress import ip_address
from hashlib import sha256
import json
import os
import re
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import HTTPException

MAX_SCANLIST_BYTES = 1_000_000
MAX_EXPORT_BYTES = 4_000_000
MAX_SCANLIST_ROWS = 500
MAX_EXPORT_EVENTS = 15_000
MAX_FINDINGS = 25
# Deliberately fixed network destinations. No analyst-supplied URL or arbitrary
# host routing. Remote HTTPS gateways may be added after a dedicated auth review.
TRUSTED_HOSTS = frozenset({'spiderfoot', '127.0.0.1', 'localhost', 'host.docker.internal'})
EVENT_NODE_TYPES = {
    'INTERNET_NAME': 'Domain', 'DOMAIN_NAME': 'Domain',
    'INTERNET_NAME_UNRESOLVED': 'Domain', 'IP_ADDRESS': 'IP Address',
    'IPV6_ADDRESS': 'IP Address', 'EMAILADDR': 'Email',
    'URL': 'Website', 'LINKED_URL_INTERNAL': 'Website',
    'LINKED_URL_EXTERNAL': 'Website', 'USERNAME': 'Username',
    'PHONE_NUMBER': 'Phone', 'COMPANY_NAME': 'Organization',
    'PERSON_NAME': 'Person',
}
SCAN_ID_PATTERN = re.compile(r'^[a-zA-Z0-9_-]{4,80}$')


def _endpoint() -> str:
    value = os.environ.get('ATLAS_SPIDERFOOT_URL', '').strip()
    if not value:
        raise HTTPException(503, 'SpiderFoot is not configured (ATLAS_SPIDERFOOT_URL)')
    try:
        parts = urlsplit(value)
        if (parts.scheme != 'http' or (parts.hostname or '').lower() not in TRUSTED_HOSTS
                or parts.port != 5001 or parts.username or parts.password or parts.path not in ('', '/')
                or parts.query or parts.fragment):
            raise ValueError('untrusted endpoint')
    except ValueError as exc:
        raise HTTPException(503, 'SpiderFoot service URL must be an approved internal HTTP host on port 5001') from exc
    return value.rstrip('/')


def _viewer_url(scan_id: str) -> str:
    # By default the optional Compose overlay binds the UI only to local loopback.
    # A remote deployment may supply an authenticated viewer URL separately.
    raw = os.getenv('ATLAS_SPIDERFOOT_VIEW_URL', 'http://127.0.0.1:5001').strip()
    try:
        parsed = urlsplit(raw)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ('', '/') or len(raw) > 200):
            return ''
    except ValueError:
        return ''
    return raw.rstrip('/') + '/scaninfo?' + urlencode({'id': scan_id})


def _target(value: str, entity_type: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 130:
        raise HTTPException(422, 'Invalid SpiderFoot target')
    value = value.strip()
    if any(ord(c) < 32 for c in value):
        raise HTTPException(422, 'Invalid SpiderFoot target')
    if entity_type == 'IP Address':
        try:
            return str(ip_address(value))
        except ValueError as exc:
            raise HTTPException(422, 'SpiderFoot IP target is invalid') from exc
    if entity_type == 'Domain':
        value = value.casefold().rstrip('.')
        if not re.fullmatch(r'(?=.{1,253}$)[a-z0-9][a-z0-9.-]*[a-z0-9]', value) or '..' in value:
            raise HTTPException(422, 'SpiderFoot domain target is invalid')
        return value
    if entity_type == 'Email':
        if '@' not in value or ' ' in value:
            raise HTTPException(422, 'SpiderFoot email target is invalid')
        return value.casefold()
    if entity_type == 'Username':
        return value.casefold()
    raise HTTPException(422, 'SpiderFoot supports only saved domains, IPs, emails and usernames')


def _same_target(value: object, target: str, entity_type: str) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return _target(value, entity_type) == target
    except HTTPException:
        return False


async def _fetch_json(method: str, endpoint: str, *, body: dict | None = None, limit: int) -> list:
    """Never follow redirects. Bound payload before JSON parsing or logging."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=4.0),
                                     follow_redirects=False, trust_env=False) as client:
            async with client.stream(method, endpoint, data=body,
                                     headers={'Accept': 'application/json'}) as response:
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'SpiderFoot access was refused; check its local configuration')
                if response.status_code == 429:
                    raise HTTPException(429, 'SpiderFoot request limit reached')
                if response.status_code != 200:
                    raise HTTPException(502, 'SpiderFoot did not return a successful response')
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > limit:
                        raise HTTPException(502, 'SpiderFoot response exceeded the bounded intake limit')
                    data.extend(chunk)
    except HTTPException:
        raise
    except (httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(502, 'SpiderFoot service is unavailable') from exc
    try:
        decoded = json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(502, 'SpiderFoot returned invalid JSON') from exc
    if not isinstance(decoded, list):
        raise HTTPException(502, 'SpiderFoot returned an unexpected response shape')
    return decoded


def _finished_scan(scans: list, target: str, entity_type: str) -> str | None:
    if len(scans) > MAX_SCANLIST_ROWS:
        raise HTTPException(502, 'SpiderFoot scan list exceeds the safe intake limit')
    eligible: list[tuple[str, str]] = []
    for row in scans:
        # OSS /scanlist shape: [id, name, target, created, started,
        # finished, status, total events, risk matrix]
        if not isinstance(row, list) or len(row) < 7 or row[6] != 'FINISHED':
            continue
        sid = row[0]
        if (isinstance(sid, str) and SCAN_ID_PATTERN.fullmatch(sid)
                and _same_target(row[2], target, entity_type)):
            eligible.append((str(row[5]), sid))
    return max(eligible)[1] if eligible else None


def _false_positive(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() not in ('', '0', 'false', 'no', 'none')


def _label(value: object, node_type: str) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip().replace('<SFURL>', '').replace('</SFURL>', '')
    if not value or len(value) > 130 or any(ord(c) < 32 for c in value):
        return None
    if node_type == 'IP Address':
        try:
            return str(ip_address(value))
        except ValueError:
            return None
    if node_type == 'Domain':
        value = value.casefold().rstrip('.')
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]*[a-z0-9]', value) or '..' in value:
            return None
    if node_type == 'Website':
        try:
            u = urlsplit(value)
            if u.scheme not in ('http', 'https') or not u.hostname or u.username or u.password:
                return None
        except ValueError:
            return None
    if '<' in value or '>' in value:
        return None
    return value


def _convert_events(events: list, *, scan_id: str, target: str, entity_type: str) -> list[dict]:
    if len(events) > MAX_EXPORT_EVENTS:
        raise HTTPException(502, 'SpiderFoot export exceeds the supported event count')
    findings, seen = [], set()
    for row in events:
        if not isinstance(row, dict) or not _same_target(row.get('scan_target'), target, entity_type):
            continue
        if _false_positive(row.get('false_positive')):
            continue
        event_type = row.get('event_type')
        if not isinstance(event_type, str):
            continue
        node_type = EVENT_NODE_TYPES.get(event_type)
        if not node_type:
            continue
        label = _label(row.get('data'), node_type)
        if not label:
            continue
        key = node_type, label.casefold()
        if key in seen:
            continue
        seen.add(key)
        module = row.get('module')
        module = module[:100] if isinstance(module, str) else 'unknown'
        observed = row.get('last_seen')
        observed = observed[:40] if isinstance(observed, str) else 'not supplied'
        # SpiderFoot local display timestamp has no timezone suffix; do not
        # misrepresent it as UTC or as an independently verified observation.
        detail = row.get('source_data')
        detail = detail[:180] if isinstance(detail, str) else ''
        event_id = sha256(f'{scan_id}\0{node_type}\0{label}'.encode('utf-8')).hexdigest()[:32]
        findings.append({
            'type': node_type, 'label': label, 'relation': 'Observed in SpiderFoot scan',
            'sourceUrl': _viewer_url(scan_id),
            'externalId': f'sf:{event_id}', 'confidence': 'Unverified',
            'citation': f'SpiderFoot scan {scan_id}; module {module}; event {event_type}; last seen (SpiderFoot local time): {observed}',
            'notes': f'Imported candidate from completed matching SpiderFoot scan. Original source data: {detail}. Requires analyst verification; no attribution inferred.',
        })
        if len(findings) == MAX_FINDINGS:
            break
    return findings


async def completed_scan(value: str, entity_type: str) -> dict:
    target = _target(value, entity_type)
    base = _endpoint()
    scans = await _fetch_json('GET', base + '/scanlist', limit=MAX_SCANLIST_BYTES)
    scan_id = _finished_scan(scans, target, entity_type)
    if scan_id is None:
        return {'provider': 'SpiderFoot OSS completed scan', 'subject': value,
                'findings': [], 'notice': 'No completed SpiderFoot scan exactly matches this saved Atlas entity. Run an authorized scan in SpiderFoot first; Atlas never launches scans.'}
    exported = await _fetch_json('POST', base + '/scanexportjsonmulti',
                                 body={'ids': scan_id}, limit=MAX_EXPORT_BYTES)
    findings = _convert_events(exported, scan_id=scan_id, target=target, entity_type=entity_type)
    return {'provider': 'SpiderFoot OSS completed scan', 'subject': value,
            'findings': findings,
            'notice': f'Completed scan {scan_id}; up to {MAX_FINDINGS} unverified candidates. The source scan may contain active collection; review its module selection before relying on results. No scan was initiated by Atlas.'}
