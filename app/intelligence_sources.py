"""v0.24 public, passive intelligence adapters.

Only hard-coded HTTPS provider hosts and paths are queried. Results are bounded
candidate findings for the existing review step; no graph/database writes here.
No login recovery, subscriber account enumeration, or private data harvesting.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, Field
from typing import Literal


class IntelligenceQuery(BaseModel):
    provider: Literal["ripestat", "gleif", "bluesky", "mastodon"]
    value: str = Field(min_length=1, max_length=130)

MAX_BYTES = 384_000
USER_AGENT = 'AtlasResearch/0.24 (passive-public-data-research)'
RIPE = 'https://stat.ripe.net/data/'
GLEIF = 'https://api.gleif.org/api/v1/lei-records'
BLUESKY = 'https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile'
# An explicitly reviewed host allowlist avoids arbitrary-instance SSRF and DNS rebinding.
MASTODON_INSTANCES = frozenset({'mastodon.social', 'mastodon.online', 'hachyderm.io'})
SUPPORTED = frozenset({'ripestat', 'gleif', 'bluesky', 'mastodon'})


def checked_input(provider: str, raw: str) -> str:
    provider = provider.strip().lower()
    if provider not in SUPPORTED:
        raise HTTPException(422, 'Supported intelligence sources: ripestat, gleif, bluesky, mastodon')
    disabled = {x.strip().lower() for x in os.environ.get('ATLAS_DISABLED_CONNECTORS', '').split(',')}
    if provider in disabled:
        raise HTTPException(403, 'This intelligence provider is disabled by the Atlas administrator')
    value = raw.strip()
    if not value or len(value) > 130 or any(ord(c) < 32 for c in value):
        raise HTTPException(422, 'Invalid or empty research input')
    if provider == 'ripestat':
        if re.fullmatch(r'(?i)AS[0-9]{1,10}', value):
            asn = int(value[2:])
            if 0 < asn <= 4294967295:
                return f'AS{asn}'
        try:
            ip = ipaddress.ip_address(value)
        except ValueError:
            raise HTTPException(422, 'RIPEstat accepts a public IP address or AS number (AS3333)') from None
        if not ip.is_global:
            raise HTTPException(422, 'Only publicly routable IP addresses are supported')
        return str(ip)
    if provider == 'gleif':
        if not 2 <= len(value) <= 120 or not re.fullmatch(r"[\w\s.&,()'’/+\-]+", value, re.UNICODE):
            raise HTTPException(422, 'Enter a legal organization name (2–120 characters)')
        return value
    if provider == 'bluesky':
        value = value.lstrip('@').lower()
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{1,100}[a-z0-9])?', value) or '.' not in value or '..' in value:
            raise HTTPException(422, 'Enter an exact Bluesky handle, such as example.bsky.social')
        if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]*[a-z0-9])?', p) for p in value.split('.')):
            raise HTTPException(422, 'Invalid Bluesky handle')
        return value
    value = value.lstrip('@').lower()
    parts = value.split('@')
    if len(parts) != 2 or not re.fullmatch(r'[a-z0-9_]{1,30}', parts[0]) or parts[1] not in MASTODON_INSTANCES:
        raise HTTPException(422, 'Use an exact @username@instance address on a supported public instance: '
                            + ', '.join(sorted(MASTODON_INSTANCES)))
    return '@'.join(parts)


async def provider_json(url: str, params: dict[str, str] | None = None):
    """Server-side only, exact-host and path checks; never follow redirects."""
    allowed = (url in {BLUESKY, GLEIF, RIPE + 'network-info/data.json', RIPE + 'as-overview/data.json',
                       RIPE + 'announced-prefixes/data.json'} or
               any(url == f'https://{host}/api/v2/search' for host in MASTODON_INSTANCES))
    allowed = allowed or bool(re.fullmatch(
        re.escape(GLEIF) + r'/[A-Z0-9]{18}[0-9]{2}(?:/(?:direct|ultimate)-parent-(?:relationship|reporting-exception))?',
        url,
    ))
    if not allowed:
        raise HTTPException(422, 'Unapproved public intelligence API endpoint')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(12, connect=4), follow_redirects=False,
                                     trust_env=False, headers={'User-Agent': USER_AGENT,
                                     'Accept': 'application/json, application/vnd.api+json'}) as client:
            async with client.stream('GET', url, params=params) as res:
                if res.status_code == 404:
                    return None
                if res.status_code in (401, 403, 429):
                    raise HTTPException(503, 'Provider requires access, is unavailable, or is rate limited')
                if res.is_redirect or res.status_code >= 400:
                    raise HTTPException(502, 'Intelligence provider returned an unexpected status')
                ct = res.headers.get('content-type', '').lower()
                if 'json' not in ct:
                    raise HTTPException(502, 'Intelligence provider did not return JSON')
                buf = bytearray()
                async for chunk in res.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_BYTES:
                        raise HTTPException(502, 'Intelligence provider response exceeds size limit')
                try:
                    return json.loads(buf)
                except ValueError:
                    raise HTTPException(502, 'Intelligence provider returned invalid JSON') from None
    except HTTPException:
        raise
    except httpx.RequestError:
        raise HTTPException(502, 'Public intelligence provider could not be reached') from None


def finding(node_type: str, label: str, relation: str, source: str, citation: str,
            notes: str, external_id: str = '') -> dict:
    return {'type': node_type, 'label': str(label)[:130], 'relation': relation[:130],
            'sourceUrl': source[:1000], 'citation': citation[:600], 'notes': notes[:1000],
            'externalId': external_id[:80], 'confidence': 'Unverified'}


def result(provider: str, value: str, findings: list[dict], notice: str,
           metadata: dict | None = None) -> dict:
    return {'provider': provider, 'subject': value, 'status': 'found' if findings else 'not_found',
            'metadata': metadata or {}, 'findings': findings[:25], 'notice': notice}


async def inspect_ripestat(resource: str) -> dict:
    disclaimer = ('BGP announcements and registrant descriptions are network observations; '
                  'they do not establish ownership of a domain, actor attribution or physical location.')
    rows: list[dict] = []
    if resource.startswith('AS'):
        asn = resource
        url = RIPE + 'as-overview/data.json'
        response = await provider_json(url, {'resource': asn, 'sourceapp': 'AtlasResearch'})
        data = response.get('data', {}) if isinstance(response, dict) else {}
        holder = str(data.get('holder') or '').strip()
        if holder and len(holder) < 130:
            rows.append(finding('Organization', holder, 'ASN registered holder name',
                                f'https://stat.ripe.net/AS{asn[2:]}', f'RIPEstat AS Overview · {asn}',
                                disclaimer))
        response = await provider_json(RIPE + 'announced-prefixes/data.json',
                                       {'resource': asn, 'sourceapp': 'AtlasResearch'})
        info = response.get('data', {}) if isinstance(response, dict) else {}
        for record in (info.get('prefixes') or [])[:18]:
            try:
                prefix = str(ipaddress.ip_network(str(record.get('prefix', '')), strict=False))
            except (ValueError, AttributeError):
                continue
            rows.append(finding('Dataset', prefix, 'observed BGP announced prefix',
                                f'https://stat.ripe.net/{asn}', f'RIPEstat Announced Prefixes · {asn}',
                                disclaimer + ' See provider for observation windows.', 'prefix:' + prefix))
    else:
        url = RIPE + 'network-info/data.json'
        response = await provider_json(url, {'resource': resource, 'sourceapp': 'AtlasResearch'})
        data = response.get('data', {}) if isinstance(response, dict) else {}
        if data.get('prefix'):
            try:
                prefix = str(ipaddress.ip_network(str(data['prefix']), strict=False))
                rows.append(finding('Dataset', prefix, 'observed routed prefix',
                                    f'https://stat.ripe.net/{quote(resource)}',
                                    f'RIPEstat Network Info · {resource}', disclaimer, 'prefix:' + prefix))
            except ValueError:
                pass
        for asn in (data.get('asns') or [])[:12]:
            try:
                asn_num = int(str(asn).lstrip('ASas'))
                if not 0 < asn_num <= 4294967295:
                    continue
            except ValueError:
                continue
            rows.append(finding('Dataset', f'AS{asn_num}', 'observed announcing ASN',
                                f'https://stat.ripe.net/AS{asn_num}',
                                f'RIPEstat Network Info · {resource}', disclaimer,
                                f'asn:AS{asn_num}'))
    for row in rows: row['confidence'] = 'Documented'
    return result('RIPEstat', resource, rows, disclaimer)


async def inspect_gleif(name: str) -> dict:
    response = await provider_json(GLEIF, {'filter[entity.legalName]': name, 'page[size]': '8'})
    records = response.get('data', []) if isinstance(response, dict) else []
    if not isinstance(records, list):
        raise HTTPException(502, 'GLEIF returned unexpected registry data')
    rows = []
    for record in records[:8]:
        if not isinstance(record, dict):
            continue
        lei = str(record.get('id') or '')
        attrs = record.get('attributes') or {}
        entity = attrs.get('entity') or {}
        legal = entity.get('legalName') or {}
        label = (legal.get('name') if isinstance(legal, dict) else legal) or ''
        if not isinstance(label, str) or not label.strip() or not re.fullmatch(r'[A-Z0-9]{20}', lei):
            continue
        jurisdiction = str(entity.get('jurisdiction') or '')[:12]
        rows.append(finding('Organization', label.strip(), 'candidate LEI record',
                            f'https://api.gleif.org/api/v1/lei-records/{lei}',
                            f'GLEIF LEI Golden Copy · {lei}' + (f' · jurisdiction {jurisdiction}' if jurisdiction else ''),
                            'Registry search candidate only. Similar legal names are not proof of the same entity; '
                            'verify jurisdiction, address and official LEI before approving.', 'lei:' + lei))
    return result('GLEIF Legal Entity Records', name, rows,
                  'GLEIF name search results are candidates. Compare legal identifiers and jurisdiction before importing.')


async def inspect_bluesky(handle: str) -> dict:
    response = await provider_json(BLUESKY, {'actor': handle})
    if response is None:
        return result('Bluesky Public Profile', handle, [],
                      'No public profile returned. This does not establish that the account never existed.')
    if not isinstance(response, dict):
        raise HTTPException(502, 'Unexpected Bluesky profile response')
    returned = str(response.get('handle') or '').lower()
    did = str(response.get('did') or '')
    if returned != handle or not re.fullmatch(r'did:(?:plc:[a-z2-7]{24}|web:[A-Za-z0-9._:%-]{3,150})', did):
        raise HTTPException(502, 'Bluesky profile did not match the requested handle or DID')
    url = 'https://bsky.app/profile/' + quote(did, safe=':')
    row = finding('Website', url, 'public Bluesky profile', url,
                  f'Bluesky public AppView · exact handle {handle} · DID {did}',
                  'Stable account DID observed; handles may change. Not proof of identity or other account control.',
                  'bluesky:' + did)
    return result('Bluesky Public Profile', handle, [row],
                  'Exact public profile matched. DID links a platform account, not a real-world person.',
                  {'handle': returned, 'did': did, 'displayName': str(response.get('displayName') or '')[:130],
                   'identityVerified': False})


async def inspect_mastodon(address: str) -> dict:
    username, instance = address.split('@', 1)
    data = await provider_json(f'https://{instance}/api/v2/search',
                               {'q': username, 'type': 'accounts', 'limit': '10'})
    accounts = data.get('accounts') if isinstance(data, dict) else None
    if not isinstance(accounts, list):
        raise HTTPException(502, 'Mastodon instance returned an unexpected search response')
    match = None
    for account in accounts[:10]:
        if not isinstance(account, dict):
            continue
        acct = str(account.get('acct') or '').lower()
        # A remote result or partial match must never be treated as a local exact match.
        if acct in {username, address} and str(account.get('username') or '').lower() == username:
            link = str(account.get('url') or '')
            if link.startswith(f'https://{instance}/@{username}'):
                match = account
                break
    if match is None:
        return result('Mastodon Public Profile', address, [],
                      'No exact local profile was returned. Indexing, instance policy and federation affect recall.')
    url = f'https://{instance}/@{username}'
    account_id = str(match.get('id') or '')
    if not account_id.isdecimal():
        raise HTTPException(502, 'Unexpected Mastodon account ID')
    row = finding('Website', url, 'public Mastodon profile', url,
                  f'Mastodon public account search · {address} · local account ID {account_id}',
                  'An instance-local account ID is not globally stable; a matching handle does not prove identity.',
                  f'mastodon:{instance}:{account_id}')
    return result('Mastodon Public Profile', address, [row],
                  'Public instance search only. No remote-account resolution or identity attribution performed.',
                  {'handle': address, 'accountId': account_id,
                   'displayName': str(match.get('display_name') or '')[:130], 'identityVerified': False})


async def inspect(provider: str, input_value: str) -> dict:
    provider = provider.strip().lower()
    value = checked_input(provider, input_value)
    if provider == 'ripestat':
        return await inspect_ripestat(value)
    if provider == 'gleif':
        return await inspect_gleif(value)
    if provider == 'bluesky':
        return await inspect_bluesky(value)
    return await inspect_mastodon(value)
