"""v0.28.2: passive IP/domain evidence from fixed public provider APIs.

Only server-stored optional API keys, publicly routable IPs and validated DNS
names. No port scanning, user-supplied URLs, redirects, account lookups, graph
writes or attribution claims. Each result is an analyst-review candidate.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import providers
from .intelligence_sources import finding


class InfrastructureQuery(BaseModel):
    provider: Literal['otx', 'abuseipdb', 'rdap']
    value: str = Field(min_length=1, max_length=253)


OTX_ROOT = 'https://otx.alienvault.com/api/v1/indicators/'
ABUSE_CHECK = 'https://api.abuseipdb.com/api/v2/check'
MAX_RESPONSE_BYTES = 256_000
USER_AGENT = 'AtlasResearch/0.28.2 (read-only public infrastructure research)'
# Conservative per-process budgets; these are NOT global rate limits across
# horizontally scaled deployments. Provider-side quotas remain authoritative.
BUDGETS = {'otx': (60, 3600), 'abuseipdb': (100, 86400)}
_usage: dict[str, deque[float]] = defaultdict(deque)


def normalize_input(raw: str, provider: str) -> tuple[str, str]:
    value = raw.strip()
    if not value or len(value) > 253 or any(c.isspace() or ord(c) < 33 for c in value):
        raise HTTPException(422, 'Enter one exact public IP address or domain, not a URL or list')
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        if provider == 'abuseipdb':
            raise HTTPException(422, 'AbuseIPDB accepts one public IPv4 or IPv6 address') from None
        return 'domain', providers.domain_name(value)
    if not ip.is_global:
        raise HTTPException(422, 'Only globally routable public IP addresses are supported')
    if provider == 'rdap':
        raise HTTPException(422, 'RDAP domain registration lookup accepts domains only')
    return ('IPv4' if ip.version == 4 else 'IPv6'), str(ip)


def _key(provider: str) -> str:
    blocked = {v.strip().lower() for v in os.getenv('ATLAS_DISABLED_CONNECTORS', '').split(',') if v.strip()}
    if provider in blocked or 'infrastructure_intel' in blocked:
        raise HTTPException(403, 'Infrastructure intelligence provider disabled by administrator')
    if provider == 'rdap':
        return ''
    env = {'otx': 'ATLAS_OTX_API_KEY', 'abuseipdb': 'ATLAS_ABUSEIPDB_API_KEY'}[provider]
    key = os.getenv(env, '').strip()
    if not key or key.lower().startswith(('your_', 'replace_', 'example_')):
        raise HTTPException(503, 'Provider API key is not configured server-side')
    return key


def _budget(provider: str) -> None:
    limit, window = BUDGETS[provider]
    now = time.monotonic()
    hits = _usage[provider]
    while hits and hits[0] <= now - window:
        hits.popleft()
    if len(hits) >= limit:
        raise HTTPException(429, 'Atlas local lookup budget reached; try later')
    hits.append(now)  # Account conservatively for failed requests, too.


async def provider_json(provider: str, url: str, *, params: dict | None = None, key: str = '') -> dict | None:
    """Do exactly one bounded GET to an approved endpoint; never follow redirects."""
    approved = (provider == 'abuseipdb' and url == ABUSE_CHECK) or (
        provider == 'otx' and bool(re.fullmatch(
            r'https://otx\.alienvault\.com/api/v1/indicators/'
            r'(?:IPv4|IPv6|domain)/[A-Za-z0-9.:%-]+/general', url)))
    if not approved:
        raise HTTPException(422, 'Unapproved threat intelligence endpoint')
    headers = {'User-Agent': USER_AGENT, 'Accept': 'application/json'}
    if provider == 'otx':
        headers['X-OTX-API-KEY'] = key
    else:
        headers['Key'] = key
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12, connect=4),
                                     trust_env=False, follow_redirects=False,
                                     headers=headers) as client:
            async with client.stream('GET', url, params=params) as res:
                if res.status_code == 404:
                    return None
                if res.status_code in (401, 403):
                    raise HTTPException(503, 'Provider rejected the API credentials or plan access')
                if res.status_code == 429:
                    raise HTTPException(429, 'Provider rate limit reached; check provider quota')
                if res.is_redirect or res.status_code >= 400:
                    raise HTTPException(502, 'Threat intelligence provider returned an unexpected response')
                if 'json' not in res.headers.get('content-type', '').lower():
                    raise HTTPException(502, 'Threat intelligence provider returned non-JSON content')
                body = bytearray()
                async for chunk in res.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, 'Threat intelligence provider response exceeds limit')
                try:
                    data = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    raise HTTPException(502, 'Threat intelligence provider returned invalid JSON') from None
    except HTTPException:
        raise
    except httpx.RequestError:
        raise HTTPException(502, 'Threat intelligence provider could not be reached') from None
    if not isinstance(data, dict):
        raise HTTPException(502, 'Threat intelligence provider returned unexpected JSON structure')
    return data


def _count(value: object) -> int:
    # Never trust bools, negative numbers or gigantic provider-supplied counts.
    if isinstance(value, bool):
        return 0
    try:
        return max(0, min(int(value), 1_000_000))
    except (ValueError, TypeError, OverflowError):
        return 0


def _text(value: object, cap: int = 130) -> str:
    return str(value).strip()[:cap] if isinstance(value, (str, int)) and not isinstance(value, bool) else ''


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _same_indicator(kind: str, target: str, returned: object) -> bool:
    if not isinstance(returned, str):
        return False
    if kind == 'domain':
        return returned.casefold().rstrip('.') == target.casefold()
    try:
        return ipaddress.ip_address(returned) == ipaddress.ip_address(target)
    except ValueError:
        return False


async def inspect_otx(kind: str, target: str, key: str) -> dict:
    url = OTX_ROOT + kind + '/' + quote(target, safe='.') + '/general'
    data = await provider_json('otx', url, key=key)
    observed = _stamp()
    note = ('An OTX pulse is a community threat report mentioning this indicator. '
            'It is not proof of active compromise, maliciousness, common ownership or actor attribution.')
    if data is None:
        return {'provider': 'AlienVault OTX', 'subject': target, 'status': 'not_found',
                'metadata': {'checkedAt': observed, 'pulseCount': 0}, 'findings': [],
                'notice': 'No OTX indicator record returned; absence is not evidence of safety.'}
    if 'indicator' in data and not _same_indicator(kind, target, data['indicator']):
        raise HTTPException(502, 'OTX indicator did not match the requested value')
    info = data.get('pulse_info')
    if not isinstance(info, dict):
        raise HTTPException(502, 'OTX response did not contain pulse_info')
    count = _count(info.get('count'))
    pulses = info.get('pulses', [])
    if not isinstance(pulses, list):
        pulses = []
    rows = []
    seen = set()
    for item in pulses[:30]:
        if not isinstance(item, dict):
            continue
        pulse_id = _text(item.get('id'), 70)
        if not re.fullmatch(r'[A-Za-z0-9-]{12,64}', pulse_id) or pulse_id in seen:
            continue
        seen.add(pulse_id)
        link = 'https://otx.alienvault.com/pulse/' + pulse_id
        title = _text(item.get('name'), 95) or pulse_id
        rows.append(finding('Dataset', 'OTX pulse: ' + title,
                            'indicator mentioned in OTX pulse (candidate)', link,
                            f'AlienVault OTX Pulse · {pulse_id} · checked {observed}',
                            note, 'otx:pulse:' + pulse_id))
        if len(rows) >= 5:
            break
    return {'provider': 'AlienVault OTX', 'subject': target, 'status': 'found',
            'metadata': {'checkedAt': observed, 'pulseCount': count,
                         'pulseSamplesReturned': len(rows), 'indicatorType': kind},
            'findings': rows, 'notice': note + ' Findings require analyst review.'}


async def inspect_abuseipdb(target: str, key: str) -> dict:
    data = await provider_json('abuseipdb', ABUSE_CHECK,
                               params={'ipAddress': target, 'maxAgeInDays': '90'}, key=key)
    observed = _stamp()
    note = ('Community abuse reports are allegations and may be inaccurate or stale. '
            'An IP may be shared, reassigned, or hosted by an unrelated provider. '
            'These observations do not establish the identity of an operator or maliciousness.')
    if data is None:
        return {'provider': 'AbuseIPDB', 'subject': target, 'status': 'not_found',
                'metadata': {'checkedAt': observed}, 'findings': [],
                'notice': 'No public IP report returned; this is not a clean bill of health.'}
    record = data.get('data')
    if not isinstance(record, dict) or not _same_indicator('IPv4', target, record.get('ipAddress')):
        raise HTTPException(502, 'AbuseIPDB response does not match requested public IP')
    score = min(100, _count(record.get('abuseConfidenceScore')))
    reports = _count(record.get('totalReports'))
    lookup_link = 'https://www.abuseipdb.com/check/' + quote(target, safe=':')
    isp = _text(record.get('isp'))
    rows = []
    if isp:
        rows.append(finding('Organization', isp,
                            'IP listed with network provider (not attribution)', lookup_link,
                            f'AbuseIPDB IP Check · {target} · checked {observed}',
                            note))
    return {'provider': 'AbuseIPDB', 'subject': target, 'status': 'found',
            'metadata': {'checkedAt': observed, 'abuseConfidenceScore': score,
                         'totalReports': reports, 'maxAgeInDays': 90,
                         'lastReportedAt': _text(record.get('lastReportedAt'), 48),
                         'usageType': _text(record.get('usageType')), 'isp': isp,
                         'countryCode': _text(record.get('countryCode'), 4)},
            'findings': rows, 'notice': note + ' Even 0 reports is not proof that an IP is safe.'}


async def inspect(provider: str, raw: str) -> dict:
    if provider not in ('otx', 'abuseipdb', 'rdap'):
        raise HTTPException(422, 'Unsupported infrastructure provider')
    kind, value = normalize_input(raw, provider)
    key = _key(provider)
    if provider == 'rdap':
        result = await providers.rdap(value)
        result.setdefault('status', 'found')
        result.setdefault('metadata', {})
        result['metadata'].setdefault('checkedAt', _stamp())
        result['notice'] += ' Registration dates and statuses describe registry records, not entity attribution.'
        return result
    _budget(provider)
    if provider == 'otx':
        return await inspect_otx(kind, value, key)
    return await inspect_abuseipdb(value, key)
