"""v0.34.0 Shodan indexed-IP intelligence for the existing reviewed Transform Hub.

Read-only HTTPS lookups of previously indexed data. No active scans, search,
background scheduling, arbitrary URL dispatch, data persistence, or graph writes.
All observations are unverified candidates and require analyst review to import.
"""
from __future__ import annotations

from datetime import datetime, timezone
import ipaddress
import json
import os
import re

from fastapi import HTTPException
import httpx

INTERNETDB_BASE = 'https://internetdb.shodan.io'
SHODAN_BASE = 'https://api.shodan.io'
MAX_RESPONSE_BYTES = 2_000_000
MAX_HOSTNAMES = 8
MAX_SERVICES = 24


def public_ip(value: str) -> str:
    """Reject private/reserved/loopback IPs before constructing a fixed API URL."""
    try:
        if not isinstance(value, str) or len(value) > 45 or value.strip() != value:
            raise ValueError('invalid IP')
        ip = ipaddress.ip_address(value)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, 'A valid public IPv4 address is required') from exc
    if not isinstance(ip, ipaddress.IPv4Address) or not ip.is_global:
        raise HTTPException(422, 'Only globally routable IPv4 addresses can be looked up')
    return str(ip)


def _shodan_key() -> str:
    key = os.environ.get('ATLAS_SHODAN_API_KEY', '').strip()
    if not key or key.lower().startswith(('your_', 'replace_', 'example_')):
        raise HTTPException(503, 'Shodan API key is not configured')
    return key


async def _get_json(kind: str, address: str) -> dict | None:
    """Bounded GET to the fixed provider host; never return/log the secret URL."""
    if kind == 'internetdb':
        url, params = f'{INTERNETDB_BASE}/{address}', None
    elif kind == 'shodan_host':
        url, params = f'{SHODAN_BASE}/shodan/host/{address}', {'key': _shodan_key(), 'minify': 'true'}
    else:
        raise ValueError('Unrecognized installed Shodan provider')
    timeout = httpx.Timeout(12.0, connect=5.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            async with client.stream('GET', url, params=params,
                                     headers={'Accept': 'application/json'}) as response:
                if response.status_code == 404:
                    return None
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'Shodan API authentication or entitlement refused this lookup')
                if response.status_code == 429:
                    raise HTTPException(429, 'Shodan rate limit reached; retry later')
                if response.status_code != 200:
                    raise HTTPException(502, 'Shodan lookup failed')
                chunks, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, 'Shodan response exceeded the safe size limit')
                    chunks.append(chunk)
    except HTTPException:
        raise
    except (httpx.HTTPError, OSError) as exc:
        # Avoid forwarding HTTP exceptions that might contain the ?key= parameter.
        raise HTTPException(502, 'Shodan lookup was unavailable') from None
    try:
        data = json.loads(b''.join(chunks))
    except (UnicodeError, ValueError) as exc:
        raise HTTPException(502, 'Shodan returned invalid JSON') from exc
    if not isinstance(data, dict):
        raise HTTPException(502, 'Shodan returned an unexpected result')
    return data


def _text_list(source: object, *, limit: int = 20, width: int = 100) -> list[str]:
    if not isinstance(source, list):
        return []
    found, seen = [], set()
    for item in source[:100]:
        if not isinstance(item, str):
            continue
        value = item.strip()
        if not value or len(value) > width or any(ord(c) < 32 for c in value):
            continue
        if value not in seen:
            found.append(value)
            seen.add(value)
        if len(found) == limit:
            break
    return found


def _ports(source: object) -> list[int]:
    if not isinstance(source, list):
        return []
    return sorted({n for n in source[:500] if type(n) is int and 1 <= n <= 65535})[:MAX_SERVICES]


def _hostnames(source: object) -> list[str]:
    values = _text_list(source, limit=MAX_HOSTNAMES, width=253)
    valid = re.compile(r'^(?=.{4,253}$)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])$', flags=re.I)
    return [s.lower().rstrip('.') for s in values if valid.fullmatch(s.rstrip('.')) and '.' in s]


def _stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _findings(kind: str, address: str, data: dict | None) -> dict:
    provider = 'Shodan InternetDB' if kind == 'internetdb' else 'Shodan Host Intelligence'
    source = (f'https://internetdb.shodan.io/{address}' if kind == 'internetdb'
              else f'https://www.shodan.io/host/{address}')
    if data is None:
        return {'provider': provider, 'findings': [],
                'notice': 'This address has no indexed result. Absence from the index does not imply the host is safe.'}
    returned_ip = data.get('ip') if kind == 'internetdb' else data.get('ip_str')
    if returned_ip is not None and returned_ip != address:
        raise HTTPException(502, 'Shodan returned a different address than requested')
    if kind == 'internetdb':
        ports = _ports(data.get('ports'))
    else:
        observations = data.get('data', [])
        if not isinstance(observations, list):
            observations = []
        ports = _ports([row.get('port') for row in observations[:100] if isinstance(row, dict)]
                         + (data.get('ports') if isinstance(data.get('ports'), list) else []))
    hosts = _hostnames(data.get('hostnames'))
    tags = _text_list(data.get('tags'), limit=12)
    cpes = _text_list(data.get('cpes'), limit=12)
    vulns = _text_list(data.get('vulns'), limit=16, width=40)
    checked = _stamp()
    parts = ['Indexed provider observation only; not a live scan, confirmed exposure, verified vulnerability, ownership, or attribution.',
             'Ports observed: ' + (', '.join(str(p) for p in ports) if ports else 'none listed') + '.',
             'Tags: ' + (', '.join(tags) if tags else 'none listed') + '.',
             'CPEs: ' + (', '.join(cpes) if cpes else 'none listed') + '.',
             'Unverified CVE associations: ' + (', '.join(vulns) if vulns else 'none listed') + '.']
    if kind == 'shodan_host':
        asn = data.get('asn')
        org = data.get('org')
        if isinstance(asn, str) and len(asn) < 80:
            parts.append('Reported ASN: ' + asn + '.')
        if isinstance(org, str) and len(org) < 160:
            parts.append('Reported network operator: ' + org + '; not attribution.')
    notes = ' '.join(parts)[:1000]
    findings = [{'type': 'Dataset', 'label': f'{provider} observations · {address}',
                 'relation': 'indexed public network observation', 'sourceUrl': source,
                 'citation': f'{provider}, public IP {address}, retrieved {checked}',
                 'notes': notes, 'confidence': 'Unverified'}]
    for host in hosts:
        findings.append({'type': 'Domain', 'label': host,
                         'relation': 'provider-indexed hostname candidate', 'sourceUrl': source,
                         'citation': f'{provider}, hostname reported for {address}, retrieved {checked}',
                         'notes': 'Reverse DNS or certificate-derived hostname; not proof of current ownership or identity.',
                         'confidence': 'Unverified'})
    return {'provider': provider, 'findings': findings,
            'notice': ('Read-only indexed lookup. Vulnerability identifiers are unverified associations; '
                       'review sources and timestamps before importing any candidate.')}


async def internetdb(value: str) -> dict:
    address = public_ip(value)
    return _findings('internetdb', address, await _get_json('internetdb', address))


async def shodan_host(value: str) -> dict:
    address = public_ip(value)
    _shodan_key()  # Fail before any network request when credentials are absent.
    return _findings('shodan_host', address, await _get_json('shodan_host', address))
