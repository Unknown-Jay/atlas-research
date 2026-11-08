"""v0.34.2 reviewed certificate issuance and RPKI routing context.

These are passive, fixed-endpoint lookups for saved Atlas graph entities.
They return evidence-linked *candidates* and never modify cases or run scans.
Existing CT subdomain, RDAP, and RIPEstat transforms remain unchanged.
"""
from __future__ import annotations

from datetime import datetime, timezone
from ipaddress import ip_address, ip_network
import json
import re

from fastapi import HTTPException
import httpx

CT_ENDPOINT = 'https://crt.sh/'
RIPE_ENDPOINT = 'https://stat.ripe.net/data/'
MAX_RESPONSE_BYTES = 2_000_000
MAX_CT_ROWS = 3000
MAX_CT_CERTIFICATES = 8
MAX_CT_HOSTNAMES = 15
MAX_ASNS = 3
_DOMAIN_LABEL = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$')
_CERT_ID = re.compile(r'^[1-9][0-9]{0,17}$')
_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?)?$')


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _domain(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 130 or value.strip() != value:
        raise HTTPException(422, 'Enter a valid saved domain name')
    result = value.lower().rstrip('.')
    parts = result.split('.')
    if (len(parts) < 2 or len(result) > 130
            or not all(_DOMAIN_LABEL.fullmatch(part) for part in parts)
            or parts[-1].isdigit() or len(parts[-1]) < 2):
        raise HTTPException(422, 'Enter a valid saved domain name')
    return result


def _public_ip(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 45 or value.strip() != value:
        raise HTTPException(422, 'Enter a public IP address')
    try:
        result = ip_address(value)
    except ValueError as exc:
        raise HTTPException(422, 'Enter a public IP address') from exc
    if not result.is_global or result.is_multicast or result.is_reserved:
        raise HTTPException(422, 'Only globally routable IP addresses are supported')
    return str(result)


def _clean(value: object, limit: int = 120) -> str:
    if not isinstance(value, str):
        return ''
    # Plaintext only; no control characters or markup from public indexes.
    return ''.join(c for c in value.strip() if 32 <= ord(c) < 127 and c not in '<>')[:limit]


def _date(value: object) -> str:
    result = _clean(value, 32)
    return result if _DATE.fullmatch(result) else 'unspecified'


async def _get_json(endpoint: str, params: dict[str, str], *, is_list: bool) -> list | dict:
    """Bounded JSON from two reviewed HTTPS destinations, no redirect or URL input."""
    if endpoint not in (CT_ENDPOINT, RIPE_ENDPOINT + 'network-info/data.json',
                        RIPE_ENDPOINT + 'rpki-validation/data.json'):
        raise ValueError('Unapproved infrastructure data endpoint')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(25.0 if is_list else 12.0, connect=5.0),
                                     follow_redirects=False, trust_env=False) as client:
            async with client.stream('GET', endpoint, params=params,
                                     headers={'Accept': 'application/json',
                                              'User-Agent': 'AtlasResearch/0.34.2 passive-intel'}) as response:
                if response.status_code == 429:
                    raise HTTPException(429, 'Infrastructure data provider rate limit reached')
                if response.status_code in (502, 503, 504):
                    raise HTTPException(503, 'Infrastructure data source is temporarily unavailable')
                if response.status_code != 200:
                    raise HTTPException(502, 'Infrastructure data provider lookup failed')
                chunks, total = [], 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_RESPONSE_BYTES:
                        raise HTTPException(502, 'Infrastructure response exceeds the safety limit')
                    chunks.append(chunk)
    except HTTPException:
        raise
    except (httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(502, 'Infrastructure data provider could not be reached') from exc
    try:
        payload = json.loads(b''.join(chunks))
    except (UnicodeError, ValueError) as exc:
        raise HTTPException(502, 'Infrastructure data provider returned invalid JSON') from exc
    if not isinstance(payload, list if is_list else dict):
        raise HTTPException(502, 'Infrastructure data provider returned an unexpected response')
    return payload


def _hostname(raw: object, root: str) -> str:
    if not isinstance(raw, str):
        return ''
    hostname = raw.strip().lower().rstrip('.')
    if hostname.startswith('*.'):
        return ''  # Wildcards do not prove a specific hostname exists.
    if len(hostname) > 130 or not hostname.endswith('.' + root) or hostname == root:
        return ''
    return hostname if all(_DOMAIN_LABEL.fullmatch(p) for p in hostname.split('.')) else ''


def _ct_findings(root: str, rows: list) -> list[dict]:
    # Limit sorting, parsing, and emitted candidates even for unusually large indexes.
    records = [r for r in rows[:MAX_CT_ROWS] if isinstance(r, dict)]
    records.sort(key=lambda r: _clean(r.get('entry_timestamp'), 32), reverse=True)
    findings, cert_ids, hostnames = [], set(), set()
    for row in records:
        cert_id = str(row.get('id', ''))
        if not _CERT_ID.fullmatch(cert_id):
            continue
        source = f'https://crt.sh/?id={cert_id}'
        # A certificate may contain unrelated SANs; only in-scope names are considered.
        names = row.get('name_value', '')
        names = names.splitlines()[:100] if isinstance(names, str) else []
        in_scope = []
        for name in names:
            candidate = _hostname(name, root)
            if candidate and candidate not in in_scope:
                in_scope.append(candidate)
        common_name = _clean(row.get('common_name'), 130).lower()
        if common_name == root or _hostname(common_name, root):
            if common_name not in in_scope:
                in_scope.append(common_name)
        # A root or wildcard SAN is itself a certificate observation, not a
        # discoverable concrete subdomain. Keep it as a Dataset only.
        root_seen = any(isinstance(n, str) and n.strip().lower().rstrip('.') == root for n in names)
        wildcard_seen = any(isinstance(n, str) and n.strip().lower().rstrip('.').startswith('*.')
                            and (n.strip().lower().rstrip('.')[2:] == root or
                                 _hostname(n.strip()[2:], root)) for n in names)
        if not (in_scope or root_seen or wildcard_seen):
            continue
        issuer = _clean(row.get('issuer_name'), 160) or 'unknown issuer'
        start, end = _date(row.get('not_before')), _date(row.get('not_after'))
        seen = _date(row.get('entry_timestamp'))
        if cert_id not in cert_ids and len(cert_ids) < MAX_CT_CERTIFICATES:
            cert_ids.add(cert_id)
            findings.append({
                'type': 'Dataset', 'label': f'CT certificate {cert_id} · {root}',
                'relation': 'listed in certificate transparency for',
                'sourceUrl': source, 'externalId': 'crtsh:' + cert_id,
                'citation': f'crt.sh certificate {cert_id}; observed {seen}',
                'notes': (f'Issuer: {issuer}. Valid from {start} to {end}. '
                          'CT index observation, not evidence of current deployment, ownership or trust.'),
                'confidence': 'Unverified'})
        for host in in_scope:
            if host == root or host in hostnames or len(hostnames) >= MAX_CT_HOSTNAMES:
                continue
            hostnames.add(host)
            findings.append({
                'type': 'Domain', 'label': host,
                'relation': 'named on CT-listed certificate',
                'sourceUrl': source, 'externalId': 'crtsh:' + cert_id,
                'citation': f'SAN/CN of crt.sh certificate {cert_id}',
                'notes': ('Certificate identity only; the host may not resolve or be active, '
                          'and does not establish shared ownership.'),
                'confidence': 'Unverified'})
        if len(cert_ids) >= MAX_CT_CERTIFICATES and len(hostnames) >= MAX_CT_HOSTNAMES:
            break
    return findings[:MAX_CT_CERTIFICATES + MAX_CT_HOSTNAMES]


async def certificate_issuance(value: str) -> dict:
    root = _domain(value)
    # crt.sh's JSON search is a best-effort public index, not a contractual API.
    rows = await _get_json(CT_ENDPOINT, {'q': '%.' + root, 'output': 'json'}, is_list=True)
    findings = _ct_findings(root, rows)
    return {'provider': 'crt.sh certificate issuance context', 'subject': value,
            'findings': findings,
            'notice': ('Read-only CT index; issuer, validity and SAN names are unverified historical '
                       'observations, not proof of DNS resolution, exposure, ownership or a current certificate. '
                       'crt.sh may be incomplete or unavailable. No graph writes. Checked ' + _utc())}


def _ripe_data(payload: object) -> dict:
    if not isinstance(payload, dict) or payload.get('status') != 'ok' or not isinstance(payload.get('data'), dict):
        raise HTTPException(502, 'RIPEstat returned an unsuccessful data response')
    return payload['data']


def _network_prefix(value: object, address: str) -> str:
    if not isinstance(value, str) or len(value) > 52:
        raise HTTPException(502, 'RIPEstat did not return a routed prefix')
    try:
        network = ip_network(value, strict=False)
    except ValueError as exc:
        raise HTTPException(502, 'RIPEstat returned an invalid prefix') from exc
    if ip_address(address) not in network:
        raise HTTPException(502, 'RIPEstat returned an unrelated prefix')
    return str(network)


def _asns(raw: object) -> list[int]:
    if not isinstance(raw, list):
        return []
    result = []
    for value in raw[:30]:
        if type(value) is int and 1 <= value <= 4294967295 and value not in result:
            result.append(value)
        elif isinstance(value, str) and re.fullmatch(r'(?:AS)?[0-9]{1,10}', value, re.I):
            n = int(value.upper().removeprefix('AS'))
            if 1 <= n <= 4294967295 and n not in result:
                result.append(n)
        if len(result) >= MAX_ASNS:
            break
    return result


async def rpki_origin(value: str) -> dict:
    address = _public_ip(value)
    network_data = _ripe_data(await _get_json(
        RIPE_ENDPOINT + 'network-info/data.json',
        {'resource': address, 'sourceapp': 'atlas-research'}, is_list=False))
    prefix_value = network_data.get('prefix')
    if not prefix_value or not network_data.get('asns'):
        return {'provider': 'RIPEstat RPKI route-origin validation', 'subject': value,
                'findings': [],
                'notice': 'No observed routed prefix/origin ASN for this IP. This is not a safety or ownership assessment.'}
    prefix = _network_prefix(prefix_value, address)
    asns = _asns(network_data.get('asns'))
    if not asns:
        raise HTTPException(502, 'RIPEstat did not return a usable origin ASN')
    findings = []
    for asn in asns:
        data = _ripe_data(await _get_json(
            RIPE_ENDPOINT + 'rpki-validation/data.json',
            {'resource': str(asn), 'prefix': prefix, 'sourceapp': 'atlas-research'},
            is_list=False))
        # An upstream response must belong to the requested prefix and ASN.
        # Older endpoint revisions may omit either identity field.
        returned_prefix = data.get('prefix')
        if returned_prefix is not None and returned_prefix != prefix:
            raise HTTPException(502, 'RIPEstat returned an unrelated RPKI prefix')
        returned_resource = data.get('resource')
        if returned_resource is not None and str(returned_resource).upper().removeprefix('AS') != str(asn):
            raise HTTPException(502, 'RIPEstat returned an unrelated origin ASN')
        state = data.get('status')
        if state not in ('valid', 'invalid_asn', 'invalid_length', 'unknown'):
            raise HTTPException(502, 'RIPEstat returned an unknown RPKI state')
        # Never claim that unknown means malicious or invalid that an attack occurred.
        notes = {
            'valid': 'A matching route-origin authorization was observed; this does not prove ownership.',
            'invalid_asn': 'ROA exists for the prefix but not this origin ASN; investigate, not proof of hijack.',
            'invalid_length': 'Announced prefix is longer than the applicable ROA maximum; investigate.',
            'unknown': 'No covering ROA was observed. Unknown does not mean malicious or unsafe.',
        }[state]
        url = (f'https://stat.ripe.net/data/rpki-validation/data.json?'
               f'resource={asn}&prefix={prefix.replace("/", "%2F")}')
        findings.append({
            'type': 'Dataset', 'label': f'{prefix} · AS{asn} · RPKI {state}',
            'relation': 'observed route-origin validation for IP',
            'sourceUrl': url, 'externalId': f'rpki:{prefix}:AS{asn}',
            'citation': f'RIPEstat network-info {address} + rpki-validation AS{asn} {prefix}',
            'notes': f'Observed routing prefix {prefix}, origin ASN AS{asn}. {notes} Checked {_utc()}.',
            'confidence': 'Unverified'})
    return {'provider': 'RIPEstat RPKI route-origin validation', 'subject': value,
            'findings': findings,
            'notice': ('Observed routing state and RPKI origin validity can change. Results are not '
                       'network ownership, malicious intent, or proof of service exposure; '
                       'review before importing. No graph writes.')}
