"""Atlas v0.34.2.1: bounded, explicit Censys Platform v3 asset lookups.

Only fixed, read-only asset endpoints. The caller (Transform Hub) requires a saved
entity, editor permissions, case version, and explicit billable confirmation.
No data writes, enumeration, search, live rescan, or user-provided destinations.
"""
from __future__ import annotations

from datetime import datetime, timezone
from ipaddress import ip_address
from uuid import UUID
import json
import os
import re

import httpx
from fastapi import HTTPException


API_BASE = 'https://api.platform.censys.io/v3/global/asset/'
MAX_RESPONSE_BYTES = 2_000_000
MAX_SERVICES = 12
MAX_DNS_NAMES = 6
MAX_CERT_REFS = 4
MAX_CERT_NAMES = 10
_HEX_64 = re.compile(r'[a-fA-F0-9]{64}\Z')
_DNS_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _clean(value: object, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ''
    return ' '.join(value.split())[:limit]


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _public_ip(value: str) -> str:
    if not isinstance(value, str) or value != value.strip() or len(value) > 45:
        raise HTTPException(422, 'Censys host lookup requires a public IP address')
    try:
        addr = ip_address(value)
    except ValueError as exc:
        raise HTTPException(422, 'Censys host lookup requires a public IP address') from exc
    if not addr.is_global:
        raise HTTPException(422, 'Censys host lookup requires a globally routable IP address')
    return str(addr)


def _fingerprint(value: str) -> str:
    if not isinstance(value, str) or not _HEX_64.fullmatch(value):
        raise HTTPException(422, 'Censys certificate lookup requires a 64-character SHA-256 fingerprint')
    return value.lower()


def _token() -> str:
    token = os.getenv('ATLAS_CENSYS_API_TOKEN', '').strip()
    if (not token or token.lower().startswith(('your_', 'replace_', 'example_'))
            or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in token)):
        raise HTTPException(503, 'Censys Platform Personal Access Token is not configured')
    return token


def _organization_id() -> str:
    raw = os.getenv('ATLAS_CENSYS_ORGANIZATION_ID', '').strip()
    if not raw:
        return ''  # Free account: omit organization ID and use the Free credit wallet.
    try:
        return str(UUID(raw))
    except ValueError as exc:
        raise HTTPException(503, 'Censys organization ID must be a UUID') from exc


async def _lookup(kind: str, identifier: str) -> dict | None:
    """At most one outbound API request. No automatic retry or credit multiplication."""
    if kind not in {'host', 'certificate'}:
        raise ValueError('Unsupported Censys asset type')
    token = _token()
    organization_id = _organization_id()
    headers = {
        'Authorization': f'Bearer {token}',
        'Accept': f'application/vnd.censys.api.v3.{kind}.v1+json',
    }
    if organization_id:
        headers['X-Organization-ID'] = organization_id
    url = f'{API_BASE}{kind}/{identifier}'
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(12.0, connect=5.0), follow_redirects=False,
            trust_env=False, headers=headers,
        ) as client:
            async with client.stream('GET', url) as response:
                status = response.status_code
                if status == 404:
                    return None  # May also mean entitlement denial; report uncertainty.
                if status == 401:
                    raise HTTPException(503, 'Censys rejected the configured Personal Access Token')
                if status == 403:
                    raise HTTPException(403, 'Censys account is not authorized for this asset')
                if status == 429:
                    raise HTTPException(429, 'Censys API rate or concurrency limit reached')
                if status in {402, 409}:
                    raise HTTPException(503, 'Censys credit balance or account state prevents this lookup')
                if status == 503:
                    raise HTTPException(503, 'Censys API temporarily unavailable or throttled')
                if status != 200:
                    raise HTTPException(502, 'Censys API returned an unsuccessful asset response')
                parts, size = [], 0
                async for chunk in response.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, 'Censys asset response exceeds the safety limit')
                    parts.append(chunk)
    except HTTPException:
        raise
    except (httpx.HTTPError, TimeoutError) as exc:
        # Do not propagate request/exception strings: they can include credentials.
        raise HTTPException(502, 'Censys API could not be reached') from exc
    try:
        payload = json.loads(b''.join(parts))
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(502, 'Censys API returned invalid JSON') from exc
    result = _mapping(_mapping(payload).get('result'))
    resource = result.get('resource')
    if not isinstance(resource, dict):
        raise HTTPException(502, 'Censys API response is missing an asset resource')
    return resource


def _host_link(ip: str) -> str:
    return 'https://platform.censys.io/hosts/' + ip


def _certificate_link(fingerprint: str) -> str:
    return 'https://platform.censys.io/certificates/' + fingerprint


def _domain(value: object) -> str:
    if not isinstance(value, str):
        return ''
    name = value.lower().rstrip('.')
    if len(name) > 253 or len(name) < 4 or name.startswith('*.') or '.' not in name:
        return ''
    parts = name.split('.')
    return name if all(_DNS_LABEL.fullmatch(part) for part in parts) and not parts[-1].isdigit() else ''


def _finding(kind: str, label: str, relation: str, source: str, ident: str,
             citation: str, notes: str) -> dict:
    return {'type': kind, 'label': label, 'relation': relation,
            'sourceUrl': source, 'externalId': ident, 'citation': citation,
            'notes': notes, 'confidence': 'Unverified'}


def _host_findings(ip: str, data: dict) -> list[dict]:
    source = _host_link(ip)
    checked = _utc()
    asn = _mapping(data.get('autonomous_system'))
    services = data.get('services') if isinstance(data.get('services'), list) else []
    dns = _mapping(data.get('dns'))
    name_candidates = list(dns.get('names') or []) if isinstance(dns.get('names'), list) else []
    rdns = _mapping(dns.get('reverse_dns')).get('names')
    if isinstance(rdns, list):
        name_candidates += rdns[:30]
    observed_count = data.get('service_count')
    count_text = str(observed_count) if type(observed_count) is int and 0 <= observed_count <= 65535 else 'unknown'
    asn_value = asn.get('asn')
    asn_text = f'AS{asn_value}' if type(asn_value) is int and 0 < asn_value <= 4294967295 else 'not reported'
    findings = [_finding('Dataset', f'Censys host observation {ip}',
        'indexed host observation for IP', source, 'censys:host:' + ip,
        f'Censys Platform v3 host asset {ip}; checked {checked}',
        f'Indexed service count: {count_text}; observed ASN: {asn_text}; '
        f'BGP prefix: {_clean(asn.get("bgp_prefix"), 55) or "not reported"}. '
        'Censys observations are time-dependent, do not prove ownership or current exposure.')]
    seen_names = set()
    for raw in name_candidates[:40]:
        name = _domain(raw)
        if not name or name in seen_names:
            continue
        seen_names.add(name)
        findings.append(_finding('Domain', name, 'DNS name observed on indexed IP',
            source, 'censys:dns:' + ip,
            f'Censys Platform v3 host {ip}; checked {checked}',
            'A reported forward or reverse DNS name is not proof of current resolution or common ownership.'))
        if len(seen_names) >= MAX_DNS_NAMES:
            break
    seen_services, seen_certs = set(), set()
    for item in services[:75]:
        if not isinstance(item, dict):
            continue
        port = item.get('port')
        transport = _clean(item.get('transport_protocol'), 10).lower()
        proto = _clean(item.get('protocol'), 28).upper() or 'UNKNOWN'
        if type(port) is not int or not 1 <= port <= 65535 or transport not in ('tcp', 'udp', 'quic', 'sctp'):
            continue
        identity = (transport, port, proto)
        if identity in seen_services:
            continue
        seen_services.add(identity)
        scan = _clean(item.get('scan_time'), 48) or 'not reported'
        tls = _mapping(item.get('tls'))
        software = item.get('software')
        product = ''
        if isinstance(software, list) and software:
            product = _clean(_mapping(software[0]).get('product'), 75)
        notes = (f'Last indexed scan: {scan}; product label: {product or "not reported"}. '
                 'A passive index observation, not a live port test or vulnerability confirmation.')
        if len(seen_services) <= MAX_SERVICES:
            findings.append(_finding('Dataset', f'{ip} {transport.upper()}/{port} {proto}',
                'service indexed on host', source,
                f'censys:service:{ip}:{transport}:{port}',
                f'Censys Platform v3 host service {ip} {transport}/{port}; checked {checked}', notes))
        fingerprint = tls.get('fingerprint_sha256')
        if (isinstance(fingerprint, str) and _HEX_64.fullmatch(fingerprint)
                and fingerprint.lower() not in seen_certs and len(seen_certs) < MAX_CERT_REFS):
            fp = fingerprint.lower()
            seen_certs.add(fp)
            findings.append(_finding('Dataset', fp, 'TLS certificate fingerprint indexed on host',
                _certificate_link(fp), 'censys:cert:' + fp[:64],
                f'Censys Platform v3 host {ip} {transport}/{port}; checked {checked}',
                'SHA-256 fingerprint observed in a Censys TLS service; does not establish certificate trust or current deployment.'))
        if len(seen_services) >= MAX_SERVICES and len(seen_certs) >= MAX_CERT_REFS:
            break
    return findings[:25]


def _certificate_findings(fp: str, data: dict) -> list[dict]:
    source = _certificate_link(fp)
    checked = _utc()
    parsed = _mapping(data.get('parsed'))
    validity = _mapping(parsed.get('validity_period'))
    names = parsed.get('names') if isinstance(parsed.get('names'), list) else []
    common_names = _mapping(parsed.get('subject')).get('common_name')
    if isinstance(common_names, list):
        names = list(names[:60]) + common_names[:20]
    findings = [_finding('Dataset', fp, 'indexed certificate record for SHA-256',
        source, 'censys:cert:' + fp,
        f'Censys Platform v3 certificate asset {fp}; checked {checked}',
        f'Subject: {_clean(parsed.get("subject_dn"), 130) or "not reported"}; '
        f'issuer: {_clean(parsed.get("issuer_dn"), 130) or "not reported"}; '
        f'not before: {_clean(validity.get("not_before"), 48) or "not reported"}; '
        f'not after: {_clean(validity.get("not_after"), 48) or "not reported"}. '
        'Indexed certificate data does not establish trust, ownership, or present deployment.')]
    seen = set()
    for name_raw in names[:80]:
        name = _domain(name_raw)
        if not name or name in seen:
            continue
        seen.add(name)
        findings.append(_finding('Domain', name, 'named on indexed TLS certificate',
            source, 'censys:cert:' + fp,
            f'Censys certificate SHA-256 {fp}; checked {checked}',
            'A certificate identity may be historical, unrelated to current DNS, or hosted on shared infrastructure.'))
        if len(seen) >= MAX_CERT_NAMES:
            break
    return findings


async def host(value: str) -> dict:
    ip = _public_ip(value)
    resource = await _lookup('host', ip)
    if resource is None:
        return {'provider': 'Censys Platform v3 host', 'subject': value, 'findings': [],
                'notice': 'No accessible Censys host record (not indexed or restricted by entitlement). No graph writes.'}
    returned = resource.get('ip')
    try:
        matches = isinstance(returned, str) and ip_address(returned) == ip_address(ip)
    except ValueError:
        matches = False
    if not matches:
        raise HTTPException(502, 'Censys host response does not match the requested IP')
    return {'provider': 'Censys Platform v3 host', 'subject': value,
            'findings': _host_findings(ip, resource),
            'notice': ('One credit-consuming, read-only Platform host lookup. Reported services, '
                       'DNS names and certificate fingerprints are unverified observations; '
                       'no live scanning, automatic import, or graph writes. Checked ' + _utc())}


async def certificate(value: str) -> dict:
    fp = _fingerprint(value)
    resource = await _lookup('certificate', fp)
    if resource is None:
        return {'provider': 'Censys Platform v3 certificate', 'subject': value, 'findings': [],
                'notice': 'No accessible Censys certificate record (not indexed or restricted by entitlement). No graph writes.'}
    returned = resource.get('fingerprint_sha256')
    if not isinstance(returned, str) or returned.lower() != fp:
        raise HTTPException(502, 'Censys certificate response does not match the requested SHA-256')
    return {'provider': 'Censys Platform v3 certificate', 'subject': value,
            'findings': _certificate_findings(fp, resource),
            'notice': ('One credit-consuming, read-only Platform certificate lookup. SAN/CN names '
                       'are not proof of active hosting, ownership, or trust; no graph writes. Checked ' + _utc())}
