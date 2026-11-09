"""v0.34.2.3 passive infrastructure snapshots for existing Atlas monitors.

A public index observation is NOT proof of current hosting, ownership, compromise,
certificate deployment, or security risk. Snapshots contain stable identifiers,
not provider retrieval timestamps, citations or free-text responses.
"""
from __future__ import annotations

import re
from ipaddress import ip_network
from urllib.parse import quote

from fastapi import HTTPException

from . import infrastructure_expansion

MAX_CERT_HISTORY = 250
_CERT = re.compile(r'crtsh:([1-9][0-9]{0,17})\Z')
_RPKI = re.compile(r'rpki:(.{1,52}):AS([1-9][0-9]{0,9})\Z')
_STATES = ('valid', 'invalid_asn', 'invalid_length', 'unknown')


def valid_target(kind: str, label: str) -> str:
    if kind == 'ct-issuance':
        return infrastructure_expansion._domain(label)
    if kind == 'rpki-origin':
        return infrastructure_expansion._public_ip(label)
    raise ValueError('Unsupported infrastructure monitoring source')


def extract_ct(payload: dict) -> dict:
    """Track certificate *IDs* (not SAN names, unstable timestamps or response order)."""
    if not isinstance(payload, dict) or not isinstance(payload.get('findings'), list):
        raise ValueError('Unexpected CT observations')
    ids = set()
    for finding in payload['findings'][:100]:
        if not isinstance(finding, dict) or finding.get('type') != 'Dataset':
            continue
        identity = finding.get('externalId')
        match = _CERT.fullmatch(identity) if isinstance(identity, str) else None
        if match:
            ids.add(match.group(1))
    return {'records': sorted(ids, key=lambda x: int(x))}


def merge_ct(previous: dict | None, current: dict) -> dict:
    """Never treat disappearance from a capped CT search as revocation/deletion.

    Once the historical observation set has reached the cap, fail closed rather
    than silently evict old certificate IDs and report misleading differences.
    """
    old = previous.get('records', []) if isinstance(previous, dict) else []
    new = current.get('records', []) if isinstance(current, dict) else []
    if (not isinstance(old, list) or not isinstance(new, list)
            or any(not isinstance(v, str) or not v.isascii() or not v.isdecimal()
                   for v in old + new)):
        raise ValueError('Existing CT snapshot has an invalid shape')
    merged = set(old) | set(new)
    if len(merged) > MAX_CERT_HISTORY:
        raise ValueError('CT monitor has reached the bounded history limit; pause and review')
    return {'records': sorted(merged, key=lambda x: int(x))}


def extract_rpki(payload: dict, address: str) -> dict:
    """A routing status observation, not a threat score or ownership claim."""
    if not isinstance(payload, dict) or not isinstance(payload.get('findings'), list):
        raise ValueError('Unexpected RIPEstat validation response')
    if not payload['findings']:
        raise ValueError('RIPEstat supplied no validated route origin; old baseline retained')
    states = {}
    for finding in payload['findings'][:25]:
        if not isinstance(finding, dict) or finding.get('type') != 'Dataset':
            continue
        identity, label = finding.get('externalId'), finding.get('label')
        match = _RPKI.fullmatch(identity) if isinstance(identity, str) else None
        if not match or not isinstance(label, str):
            continue
        prefix, asn = match.groups()
        try:
            if infrastructure_expansion.ip_address(address) not in ip_network(prefix, strict=False):
                continue
        except ValueError:
            continue
        for state in _STATES:
            if label == f'{prefix} · AS{asn} · RPKI {state}':
                states[f'{prefix} AS{asn}'] = state
                break
    if not states:
        raise ValueError('RIPEstat provided no usable origin-validation observation')
    return {'routeOrigins': dict(sorted(states.items()))}


async def lookup(kind: str, label: str) -> tuple[dict, str]:
    target = valid_target(kind, label)
    if kind == 'ct-issuance':
        response = await infrastructure_expansion.certificate_issuance(target)
        result = extract_ct(response)
        source = 'https://crt.sh/?q=' + quote('%.' + target, safe='')
        return result, source
    response = await infrastructure_expansion.rpki_origin(target)
    result = extract_rpki(response, target)
    return result, 'https://stat.ripe.net/data/network-info/data.json?resource=' + quote(target, safe='')
