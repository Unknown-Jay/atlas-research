"""Atlas v0.34.3: bounded, read-only threat-context enhancements.

These are provider-reported observations, not proof of malicious behavior,
attribution, ownership, or compromise. Requests use fixed HTTPS providers,
no active scanning/submission, no retries or automatic pagination.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
from ipaddress import IPv4Address, ip_address
import json
import os
import re
from urllib.parse import quote

import httpx
from fastapi import HTTPException

MAX_BODY = 750_000
MAX_ITEMS = 12
_DOMAIN_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')
_HASH = re.compile(r'[a-f0-9]{64}\Z')
_PULSE = re.compile(r'[a-f0-9]{24}\Z')
_UUID = re.compile(r'[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\Z')


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _ip(value: object) -> str:
    if not isinstance(value, str) or value != value.strip():
        raise HTTPException(422, 'A saved public IPv4 address is required')
    try:
        parsed = ip_address(value)
    except ValueError as exc:
        raise HTTPException(422, 'A saved public IPv4 address is required') from exc
    if not isinstance(parsed, IPv4Address) or not parsed.is_global or parsed.is_multicast or parsed.is_reserved:
        raise HTTPException(422, 'Private, special-use and IPv6 addresses are not supported by this lookup')
    return str(parsed)


def _domain(value: object) -> str:
    if not isinstance(value, str) or value != value.strip() or not 4 <= len(value) <= 253:
        raise HTTPException(422, 'A saved public ASCII domain is required')
    name = value.lower()
    labels = name.split('.')
    if (len(labels) < 2 or any(not _DOMAIN_LABEL.fullmatch(p) for p in labels)
            or len(labels[-1]) < 2 or labels[-1].isdigit()
            or labels[-1] in {'local', 'localhost', 'internal', 'invalid', 'test'}):
        raise HTTPException(422, 'A saved public ASCII domain is required')
    return name


def _secret(name: str, *, required: bool = True) -> str:
    value = os.getenv(name, '').strip()
    if not value and not required:
        return ''
    if (not value or value.lower().startswith(('your_', 'replace_', 'example_'))
            or len(value) > 512 or any(ord(ch) < 33 or ord(ch) > 126 for ch in value)):
        raise HTTPException(503, 'Provider API key is not configured')
    return value


def _observation(label: str, relation: str, source: str, identity: str, citation: str,
                 notes: str) -> dict:
    return {'type': 'Dataset', 'label': label[:130], 'relation': relation[:130],
            'sourceUrl': source, 'citation': citation[:600], 'externalId': identity[:80],
            'notes': notes[:1000], 'confidence': 'Unverified'}


def _result(provider: str, subject: str, findings: list[dict], notice: str) -> dict:
    return {'provider': provider, 'subject': subject, 'findings': findings[:MAX_ITEMS],
            'notice': notice + ' All observations require analyst verification; no graph changes.'}


async def _get_json(url: str, *, headers: dict[str, str], params: dict[str, str] | None = None,
                    not_found_empty: bool = False) -> dict:
    """One no-retry request. Never follow redirects or surface provider bodies/errors."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0),
                                     follow_redirects=False, trust_env=False) as client:
            async with client.stream('GET', url, headers=headers, params=params) as response:
                code = response.status_code
                if code == 404 and not_found_empty:
                    return {}
                if code in (401, 403):
                    raise HTTPException(503, 'Provider API authorization or entitlement denied')
                if code == 429:
                    raise HTTPException(429, 'Provider rate or request allowance reached; no retry performed')
                if code == 404:
                    return {}
                if code != 200:
                    raise HTTPException(502, 'Provider lookup was unsuccessful')
                size = 0
                chunks = []
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_BODY:
                        raise HTTPException(502, 'Provider response exceeds the safety limit')
                    chunks.append(chunk)
    except HTTPException:
        raise
    except (httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(502, 'Provider lookup could not be completed') from exc
    try:
        payload = json.loads(b''.join(chunks))
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(502, 'Provider returned invalid JSON') from exc
    if not isinstance(payload, dict):
        raise HTTPException(502, 'Provider returned an invalid response object')
    return payload


async def greynoise_community(value: str) -> dict:
    """Community endpoint only: not paid v3 /ip, GNQL, or scan/search."""
    address = _ip(value)
    url = f'https://api.greynoise.io/v3/community/{address}'
    key = _secret('ATLAS_GREYNOISE_API_KEY', required=False)
    headers = {'Accept': 'application/json'}
    if key:
        headers['key'] = key
    payload = await _get_json(url, headers=headers, not_found_empty=True)
    if not payload:
        return _result('GreyNoise Community', address, [],
                       'No community record returned (not evidence of benign activity).')
    if payload.get('ip') != address:
        raise HTTPException(502, 'GreyNoise returned an unrelated IP address')
    if type(payload.get('noise')) is not bool or type(payload.get('riot')) is not bool:
        raise HTTPException(502, 'GreyNoise classification response is malformed')
    classification = payload.get('classification', 'unknown')
    if not isinstance(classification, str) or classification.lower() not in {'benign', 'malicious', 'unknown'}:
        classification = 'unknown'
    classification = classification.lower()
    last_seen = payload.get('last_seen')
    if not isinstance(last_seen, str) or len(last_seen) > 30 or not re.fullmatch(r'[0-9T:Z.+-]+', last_seen):
        last_seen = 'not supplied'
    source = f'https://viz.greynoise.io/ip/{address}'
    identity = 'gn:' + sha256(f'{address}|{classification}|{payload["noise"]}|{payload["riot"]}|{last_seen}'.encode()).hexdigest()[:32]
    finding = _observation(f'GreyNoise community context · {address}',
        'GreyNoise community observation for public IP', source, identity,
        f'GreyNoise Community: noise={payload["noise"]}; riot={payload["riot"]}; '
        f'classification={classification}; last seen={last_seen}; retrieved={_now()}',
        'A community classification is not proof of attack, attribution or compromise. '
        'RIOT identifies known benign services; noise refers to observed internet scanning. '
        'Coverage and date are provider-specific.')
    return _result('GreyNoise Community', address, [finding],
                   'Read-only single IP lookup; community data coverage and allowances vary.')


async def virustotal_ip_certificates(value: str) -> dict:
    address = _ip(value)
    key = _secret('ATLAS_VIRUSTOTAL_API_KEY')
    url = f'https://www.virustotal.com/api/v3/ip_addresses/{address}/historical_ssl_certificates'
    payload = await _get_json(url, headers={'Accept': 'application/json', 'x-apikey': key},
                              params={'limit': '10'})
    rows = payload.get('data', [])
    if not isinstance(rows, list):
        raise HTTPException(502, 'VirusTotal returned invalid certificate records')
    seen, findings = set(), []
    for row in rows[:MAX_ITEMS]:
        if not isinstance(row, dict) or row.get('type') != 'ssl_cert':
            continue
        fingerprint = row.get('id')
        attrs = row.get('attributes')
        if not isinstance(fingerprint, str) or not _HASH.fullmatch(fingerprint.lower()) or not isinstance(attrs, dict):
            continue
        fingerprint = fingerprint.lower()
        if fingerprint in seen or (isinstance(attrs.get('thumbprint_sha256'), str)
                 and attrs['thumbprint_sha256'].lower() != fingerprint):
            continue
        seen.add(fingerprint)
        context = row.get('context_attributes')
        first = context.get('first_seen_date') if isinstance(context, dict) else None
        if not isinstance(first, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', first):
            first = 'unknown'
        issuer = attrs.get('issuer')
        issuer_name = issuer.get('CN') if isinstance(issuer, dict) else None
        if not isinstance(issuer_name, str):
            issuer_name = 'not supplied'
        findings.append(_observation(f'Historical TLS certificate {fingerprint[:22]}…',
            'VirusTotal historically associated certificate with IP',
            f'https://www.virustotal.com/gui/ip-address/{address}/relations',
            'vt:ssl:' + fingerprint,
            f'VirusTotal indexed TLS SHA-256 {fingerprint} for IP {address}; first seen {first}; issuer {issuer_name[:80]}; retrieved {_now()}',
            'An indexed historical IP–certificate association does not establish current deployment, '
            'shared ownership, or malicious activity. Only the first page was retrieved.'))
    return _result('VirusTotal historical TLS', address, findings,
        'One existing-data relationship request (first 10 results only); no URL/file submissions or scans.' +
        (' More pages may exist.' if isinstance(payload.get('links'), dict) and payload['links'].get('next') else ''))


async def otx_pulse_chronology(value: str) -> dict:
    address = _ip(value)
    key = _secret('ATLAS_OTX_API_KEY')
    url = f'https://otx.alienvault.com/api/v1/indicators/IPv4/{address}/general'
    payload = await _get_json(url, headers={'Accept': 'application/json', 'X-OTX-API-KEY': key})
    if payload and payload.get('indicator') != address:
        raise HTTPException(502, 'OTX returned a different indicator')
    info = payload.get('pulse_info', {})
    pulses = info.get('pulses', []) if isinstance(info, dict) else None
    if not isinstance(pulses, list):
        raise HTTPException(502, 'OTX returned invalid pulse references')
    seen, findings = set(), []
    for item in pulses[:25]:
        if not isinstance(item, dict):
            continue
        pulse_id = item.get('id')
        if not isinstance(pulse_id, str) or not _PULSE.fullmatch(pulse_id.lower()):
            continue
        pulse_id = pulse_id.lower()
        if pulse_id in seen:
            continue
        seen.add(pulse_id)
        name = item.get('name', '')
        if not isinstance(name, str) or not name.strip():
            name = 'Untitled OTX pulse'
        modified = item.get('modified')
        if not isinstance(modified, str) or len(modified) > 40:
            modified = 'unknown'
        findings.append(_observation(f'OTX pulse · {name.strip()[:78]}',
            'Community pulse references IP indicator',
            f'https://otx.alienvault.com/pulse/{pulse_id}', 'otx:pulse:' + pulse_id,
            f'OTX pulse {pulse_id} references IP {address}; pulse modified {modified[:40]}; retrieved {_now()}',
            'Community-authored pulse is a reference, not independent verification, legal designation or attribution.'))
        if len(findings) == MAX_ITEMS:
            break
    return _result('AlienVault OTX pulse chronology', address, findings,
        'One read-only general indicator lookup; up to 12 pulse references, without fetching pulse contents.')


async def urlscan_scan_timeline(value: str) -> dict:
    domain = _domain(value)
    key = _secret('ATLAS_URLSCAN_API_KEY')
    url = 'https://urlscan.io/api/v1/search/'
    payload = await _get_json(url, headers={'Accept': 'application/json', 'API-Key': key},
                              params={'q': 'page.domain:"' + domain + '"', 'size': '10'})
    rows = payload.get('results', [])
    if not isinstance(rows, list):
        raise HTTPException(502, 'urlscan.io returned invalid search results')
    findings, seen = [], set()
    for item in rows[:MAX_ITEMS]:
        if not isinstance(item, dict):
            continue
        page, task = item.get('page'), item.get('task')
        if not isinstance(page, dict) or not isinstance(task, dict):
            continue
        if page.get('domain') != domain:
            continue
        identity = task.get('uuid') or item.get('_id')
        if not isinstance(identity, str) or not _UUID.fullmatch(identity.lower()):
            continue
        identity = identity.lower()
        when = task.get('time')
        if not isinstance(when, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T[0-9:.+-]{8,26}Z?', when):
            continue
        if identity in seen:
            continue
        seen.add(identity)
        findings.append(_observation(f'Archived website scan · {domain} · {when[:10]}',
            'urlscan.io indexed scan of exact domain',
            f'https://urlscan.io/result/{identity}/', 'urlscan:' + identity,
            f'urlscan.io public result {identity}; scan time {when[:40]}; retrieved {_now()}',
            'A public archive scan is not a live website scan, evidence of current hosting, '
            'or proof of malicious behavior. Only existing indexed scans were searched.'))
    return _result('urlscan.io historical scan timeline', domain, findings,
        'One exact-domain archive search, first 10 results only; no new website scan or submission.')
