"""Atlas v0.25: opt-in, read-only provider enrichment.

Live requests go only to four hard-coded HTTPS APIs. Secrets stay server-side.
Every finding requires analyst approval through the existing review flow.
No active scanning, account recovery, arbitrary URL fetching, or direct DB writes.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from .intelligence_sources import finding, result

class PremiumQuery(BaseModel):
    provider: Literal['hunter', 'twilio', 'virustotal', 'urlscan']
    value: str = Field(min_length=1, max_length=130)
    allow_paid: bool = False

HUNTER = 'https://api.hunter.io/v2/domain-search'
TWILIO = 'https://lookups.twilio.com/v2/PhoneNumbers/'
VIRUSTOTAL = 'https://www.virustotal.com/api/v3/domains/'
URLSCAN = 'https://urlscan.io/api/v1/search'
MAX_BYTES = 384_000
USER_AGENT = 'AtlasResearch/0.25 (+passive-provider-enrichment)'
# Bounded, per-process usage budgets; provider-side quotas remain authoritative.
# Production multi-worker deployments should use a shared PostgreSQL budget.
BUDGETS = {'hunter': (4, 86400), 'twilio': (25, 86400),
           'virustotal': (3, 60), 'urlscan': (20, 86400)}
_usage: dict[str, deque[float]] = defaultdict(deque)


def _configured(provider):
    disabled = {x.strip().lower() for x in os.environ.get('ATLAS_DISABLED_CONNECTORS', '').split(',')}
    if provider in disabled:
        raise HTTPException(403, 'Provider disabled by administrator')
    required = {
        'hunter': ('ATLAS_HUNTER_API_KEY',),
        'twilio': ('ATLAS_TWILIO_API_KEY', 'ATLAS_TWILIO_API_SECRET'),
        'virustotal': ('ATLAS_VIRUSTOTAL_API_KEY',),
        'urlscan': ('ATLAS_URLSCAN_API_KEY',),
    }[provider]
    secrets = [os.environ.get(k, '').strip() for k in required]
    if any(not v or v.lower().startswith(('your_', 'replace_', 'example_')) for v in secrets):
        raise HTTPException(503, 'Provider credentials are not configured server-side')
    return secrets


def _input(provider, raw):
    value = raw.strip()
    if not value or len(value) > 130 or any(ord(c) < 33 for c in value):
        raise HTTPException(422, 'Invalid input: enter a single domain, IP or E.164 telephone number')
    if provider == 'twilio':
        if not re.fullmatch(r'\+[1-9][0-9]{6,14}', value):
            raise HTTPException(422, 'Use an international E.164 number, e.g. +358401234567')
        return value
    if provider == 'virustotal':
        try:
            ip = ipaddress.ip_address(value)
            if not ip.is_global:
                raise HTTPException(422, 'Only global public addresses are supported')
            return str(ip)
        except ValueError:
            pass
    value = value.lower().rstrip('.')
    if len(value) > 253 or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}', value):
        raise HTTPException(422, 'Enter an exact public DNS domain, without URL scheme, path, or query')
    return value


def _is_paid(provider, allow_paid):
    # Hunter Domain Search can consume credits. Twilio's paid package is
    # deliberately opt-in; Basic Lookup (without Fields) is free.
    if provider == 'hunter' or (provider == 'twilio' and allow_paid):
        if not allow_paid:
            raise HTTPException(403, 'This lookup may consume credits; explicit confirmation required')
        if os.environ.get('ATLAS_ALLOW_BILLABLE_LOOKUPS', '0') != '1':
            raise HTTPException(403, 'Billable lookups are disabled in Atlas server settings')
        if provider == 'twilio' and os.environ.get('ATLAS_TWILIO_LINE_TYPE_ENABLED', '0') != '1':
            raise HTTPException(403, 'Paid Twilio Line Type Intelligence is not enabled')


def _budget(provider):
    limit, interval = BUDGETS[provider]
    now = time.monotonic()
    hits = _usage[provider]
    while hits and hits[0] <= now - interval:
        hits.popleft()
    if len(hits) >= limit:
        raise HTTPException(429, 'Atlas local provider budget reached; try later')
    # Conservative accounting: failed requests also count against our budget.
    hits.append(now)


async def provider_json(provider, url, *, params=None, key='', secret=''):
    """Hard-coded endpoint validation and bounded streaming; never redirects."""
    allowed = ((provider == 'hunter' and url == HUNTER) or
               (provider == 'twilio' and url.startswith(TWILIO) and
                bool(re.fullmatch(r'%2B[1-9][0-9]{6,14}', url[len(TWILIO):]))) or
               (provider == 'virustotal' and url.startswith(VIRUSTOTAL) and
                bool(re.fullmatch(r'[a-z0-9.\-]{3,130}', url[len(VIRUSTOTAL):]))) or
               (provider == 'urlscan' and url == URLSCAN))
    if not allowed:
        raise HTTPException(422, 'Unapproved provider endpoint')
    headers = {'Accept': 'application/json', 'User-Agent': USER_AGENT}
    if provider == 'hunter':
        headers['Authorization'] = 'Bearer ' + key
    elif provider == 'virustotal':
        headers['x-apikey'] = key
    elif provider == 'urlscan':
        headers['api-key'] = key
    auth = httpx.BasicAuth(key, secret) if provider == 'twilio' else None
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12, connect=4),
                                     follow_redirects=False, trust_env=False,
                                     headers=headers, auth=auth) as client:
            async with client.stream('GET', url, params=params) as response:
                if response.status_code == 404:
                    return None
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'Provider rejected the configured credentials or plan access')
                if response.status_code == 429:
                    raise HTTPException(429, 'Provider request quota reached')
                if response.is_redirect or response.status_code >= 400:
                    raise HTTPException(502, 'Provider returned an unexpected HTTP response')
                if 'json' not in response.headers.get('content-type', '').lower():
                    raise HTTPException(502, 'Provider returned a non-JSON response')
                body = bytearray()
                async for part in response.aiter_bytes():
                    body.extend(part)
                    if len(body) > MAX_BYTES:
                        raise HTTPException(502, 'Provider response too large')
                try:
                    return json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    raise HTTPException(502, 'Provider returned invalid JSON') from None
    except HTTPException:
        raise
    except httpx.RequestError:
        raise HTTPException(502, 'Provider connection failed') from None


def _safe_domain(value):
    try:
        return _input('urlscan', str(value))
    except HTTPException:
        return None


def _safe_ip(value):
    try:
        ip = ipaddress.ip_address(str(value))
        return str(ip) if ip.is_global else None
    except ValueError:
        return None


def _date(epoch):
    try:
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).date().isoformat()
    except (ValueError, TypeError, OverflowError, OSError):
        return 'unknown'


async def inspect(provider: str, raw: str, *, allow_paid: bool = False):
    provider = provider.lower().strip()
    if provider not in BUDGETS:
        raise HTTPException(422, 'Unsupported optional provider')
    value = _input(provider, raw)
    _is_paid(provider, allow_paid)
    secrets = _configured(provider)
    _budget(provider)
    if provider == 'hunter':
        data = await provider_json('hunter', HUNTER,
                                   params={'domain': value, 'limit': '10'}, key=secrets[0])
        info = data.get('data', {}) if isinstance(data, dict) else {}
        items = info.get('emails', []) if isinstance(info, dict) else []
        rows = []
        for item in (items if isinstance(items, list) else [])[:10]:
            email = str(item.get('value', '')).strip().lower() if isinstance(item, dict) else ''
            if not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,190}', email) or email.rsplit('@', 1)[-1] != value:
                continue
            sources = item.get('sources') or []
            first = next((s for s in sources if isinstance(s, dict) and
                          str(s.get('uri', '')).startswith('https://')), None)
            evidence = str(first['uri']) if first else 'https://hunter.io/domain-search/' + value
            provenance = str(item.get('provenance') or 'provider_observation')[:60]
            rows.append(finding('Email', email, 'provider-listed professional email (candidate)',
                                evidence, 'Hunter Domain Search: ' + value,
                                'Public professional email discovery; provenance=' + provenance +
                                '. Does not prove inbox ownership, current employment, or validity.'))
        return result('Hunter', value, rows,
                      'Credit-using domain search. Publicly indexed or inferred email candidates are not verified identities.',
                      {'returned': len(rows), 'paidLookup': True})

    if provider == 'twilio':
        params = {'Fields': 'line_type_intelligence'} if allow_paid else None
        data = await provider_json('twilio', TWILIO + quote(value, safe=''),
                                   params=params, key=secrets[0], secret=secrets[1])
        if not isinstance(data, dict):
            raise HTTPException(502, 'Unexpected phone lookup response')
        # No social account discovery or subscriber identity inference.
        valid = data.get('valid') is True
        country = str(data.get('country_code') or '')[:2]
        rows = []
        if valid and re.fullmatch(r'[A-Z]{2}', country):
            rows.append(finding('Place', country, 'phone numbering country metadata',
                                'https://www.twilio.com/docs/lookup/v2-api', 'Twilio Lookup v2',
                                'Numbering-plan information is not subscriber location or identity.'))
        line = data.get('line_type_intelligence')
        if allow_paid and isinstance(line, dict):
            carrier = str(line.get('carrier_name') or '').strip()
            kind = str(line.get('type') or '').strip()
            if carrier and 2 <= len(carrier) <= 130:
                rows.append(finding('Organization', carrier, 'carrier metadata (not subscriber ownership)',
                                    'https://www.twilio.com/docs/lookup/v2-api/line-type-intelligence',
                                    'Twilio Line Type Intelligence',
                                    'Carrier metadata may be stale due to number portability. Line type: ' + kind))
        return result('Twilio Lookup', value, rows,
                      'Number-range validation is not proof that a number is assigned, in service, or tied to a person.',
                      {'valid': valid, 'country': country, 'lineType': line.get('type') if isinstance(line, dict) else None,
                       'paidLookup': bool(allow_paid)})

    if provider == 'virustotal':
        # Domain summary only: no file submissions, URL scans, uploads or premium relationship enumeration.
        if _safe_ip(value):
            raise HTTPException(422, 'This release currently supports VirusTotal domain reports only')
        data = await provider_json('virustotal', VIRUSTOTAL + quote(value, safe=''), key=secrets[0])
        attrs = data.get('data', {}).get('attributes', {}) if isinstance(data, dict) else {}
        rows = []
        for record in (attrs.get('last_dns_records') or [])[:12]:
            if not isinstance(record, dict):
                continue
            rtype = str(record.get('type', '')).upper()
            candidate = str(record.get('value') or record.get('rname') or '').strip()
            if rtype in ('A', 'AAAA') and _safe_ip(candidate):
                rows.append(finding('IP Address', candidate, 'last observed DNS ' + rtype,
                                    'https://www.virustotal.com/gui/domain/' + value,
                                    'VirusTotal domain report',
                                    'Historical aggregated DNS observation. Not proof of control.'))
            elif rtype in ('MX', 'NS') and _safe_domain(candidate):
                rows.append(finding('Domain', candidate.lower().rstrip('.'), 'last observed DNS ' + rtype,
                                    'https://www.virustotal.com/gui/domain/' + value,
                                    'VirusTotal domain report',
                                    'Aggregated DNS record. May no longer be current.'))
        stats = attrs.get('last_analysis_stats') or {}
        return result('VirusTotal', value, rows,
                      'Detection statistics are third-party reputation signals, not proof of malicious activity or attribution.',
                      {'lastDnsDate': _date(attrs.get('last_dns_records_date')),
                       'maliciousEngines': stats.get('malicious') if isinstance(stats, dict) else None})

    response = await provider_json('urlscan', URLSCAN,
                                  params={'q': 'page.domain:' + value, 'size': '10',
                                          'datasource': 'scans'}, key=secrets[0])
    scans = response.get('results', []) if isinstance(response, dict) else []
    rows = []
    for record in (scans if isinstance(scans, list) else [])[:10]:
        if not isinstance(record, dict):
            continue
        page = record.get('page') or {}
        task = record.get('task') or {}
        if not isinstance(page, dict) or not isinstance(task, dict):
            continue
        # Archive results can contain other domains; link only exact matches.
        if str(page.get('domain') or '').lower().rstrip('.') != value:
            continue
        evidence = str(record.get('result') or '')
        if not evidence.startswith('https://urlscan.io/result/'):
            continue
        url = str(page.get('url') or task.get('url') or '').strip()
        parsed = urlparse(url)
        if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.hostname.lower() != value:
            continue
        timestamp = str(task.get('time') or 'unknown')[:40]
        rows.append(finding('Website', url[:130], 'archived public website observation',
                            evidence, 'urlscan.io public scan archive · ' + timestamp,
                            'An existing public scan, not a fresh scan or a current activity assertion.'))
        ip = _safe_ip(page.get('ip'))
        if ip:
            rows.append(finding('IP Address', ip, 'IP observed in archived website scan',
                                evidence, 'urlscan.io public scan archive · ' + timestamp,
                                'Historical website-IP association; no ownership claim.'))
    return result('urlscan.io', value, rows,
                  'Only existing public scan records were searched. Atlas did not submit or scan this site.',
                  {'scansReviewed': len(scans) if isinstance(scans, list) else 0})
