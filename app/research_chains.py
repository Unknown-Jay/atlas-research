"""Bounded passive domain -> public DNS -> IP -> ASN/threat evidence chain.

No arbitrary URLs, redirects, scans, authentication probes or active enumeration.
Only public, globally routable DNS answers feed IP-level transforms. Every
finding remains a *candidate* pending version-checked analyst review.
"""
from __future__ import annotations

import ipaddress
from datetime import datetime, timezone

from fastapi import HTTPException

from . import infrastructure_intel, intelligence_sources, providers

MAX_PUBLIC_ADDRESSES = 2  # across A and AAAA for each input domain
IP_STEPS = frozenset({'ip_routing', 'ip_otx', 'ip_abuseipdb'})


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def public_ip(value: str, *, version: int | None = None) -> str | None:
    """Drop unsafe, malformed and unroutable answers, including local addresses."""
    try:
        parsed = ipaddress.ip_address(value)
    except (ValueError, TypeError):
        return None
    if not parsed.is_global or version is not None and parsed.version != version:
        return None
    return str(parsed)


def dns_address_findings(domain: str, record: str, response: dict) -> list[dict]:
    if record not in ('A', 'AAAA'):
        raise ValueError('Unsupported DNS address type')
    if not isinstance(response, dict) or response.get('Status') != 0:
        return []
    version, rr_type = (4, 1) if record == 'A' else (6, 28)
    found: set[str] = set()
    for answer in (response.get('Answer') or [])[:32]:
        if not isinstance(answer, dict) or answer.get('type') != rr_type:
            continue
        addr = public_ip(str(answer.get('data', '')), version=version)
        if addr:
            found.add(addr)
    # Deterministic candidate ordering; the *worker* enforces the global cap.
    timestamp = _utc()
    return [
        {'type': 'IP Address', 'label': addr, 'relation': f'public DNS {record} record (observed)',
         'sourceUrl': f'https://dns.google/resolve?name={domain}&type={record}',
         'citation': f'Google Public DNS · {record} · {timestamp}',
         'notes': ('A DNS response publicly associated this IP with the domain at lookup time. '
                   'Records change and may reflect shared/CDN hosting; this does NOT establish '
                   'domain ownership, account control, physical location, or actor attribution.'),
         'externalId': '', 'confidence': 'Documented'}
        for addr in sorted(found, key=lambda v: (ipaddress.ip_address(v).version, int(ipaddress.ip_address(v))))
    ]


async def execute(step: str, subject: str) -> dict:
    """Use only Atlas's already-approved bounded read-only providers."""
    if step in ('dns_a', 'dns_aaaa'):
        domain = providers.domain_name(subject)
        record = 'A' if step == 'dns_a' else 'AAAA'
        response = await providers.dns_lookup(domain, record)
        return {'provider': 'Public DNS', 'subject': domain,
                'findings': dns_address_findings(domain, record, response)}
    addr = public_ip(subject)
    if not addr or step not in IP_STEPS:
        raise HTTPException(422, 'A validated public IP address is required for this workflow stage')
    if step == 'ip_routing':
        return await intelligence_sources.inspect('ripestat', addr)
    if step == 'ip_otx':
        return await infrastructure_intel.inspect('otx', addr)
    return await infrastructure_intel.inspect('abuseipdb', addr)
