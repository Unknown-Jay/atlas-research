"""Atlas v0.35.0: bounded, read-only historical URL-index discovery.

Queries only the fixed Internet Archive and Common Crawl INDEX services.
Never follows redirects, contacts an investigation target, fetches archived
page bodies, executes content, or inserts graph evidence automatically.

Provider index digests are comparison hints, NOT independently verified hashes
of material in Atlas's evidence vault. A missing capture is not proof a page
never existed. All rows remain unverified pending analyst review.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import ipaddress
import json
import re
from urllib.parse import quote, urlsplit, urlunsplit

import httpx
from fastapi import HTTPException

_WAYBACK = 'https://web.archive.org/cdx/search/cdx'
_COLLECTIONS = 'https://index.commoncrawl.org/collinfo.json'
_INDEX_BASE = 'https://index.commoncrawl.org/'
_INDEX_ID = re.compile(r'CC-MAIN-(?:20\d{2})-(?:0[1-9]|[1-4]\d|5[0-3])\Z')
_HOST_LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')
_FINGERPRINT = re.compile(r'[A-Za-z0-9]{8,80}\Z')
_TIMESTAMP = re.compile(r'\d{14}\Z')
_BODY_MAX = 400_000
_RESULTS_MAX = 18


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _text(value: object, maximum: int = 120) -> str:
    return ' '.join(value.split())[:maximum] if isinstance(value, str) else ''


def _hostname(name: str) -> str:
    """Require a public DNS name; never pass internal/private hosts to indexes."""
    try:
        ascii_host = name.rstrip('.').encode('idna').decode('ascii').lower()
        if (len(ascii_host) > 253 or len(ascii_host) < 4
                or ascii_host.endswith(('.local', '.localhost', '.internal', '.test', '.invalid'))
                or '.' not in ascii_host or '..' in ascii_host):
            raise ValueError('Internal or unqualified host')
        if any(not _HOST_LABEL.fullmatch(part) for part in ascii_host.split('.')):
            raise ValueError('Invalid DNS label')
        try:
            ipaddress.ip_address(ascii_host)
        except ValueError:
            pass
        else:
            raise ValueError('IP literal not supported')
        # Decimal/hex/octal and integer IP forms are not safe DNS targets.
        if ascii_host.split('.')[-1].isdigit():
            raise ValueError('Numeric or address-like hostname')
        return ascii_host
    except (UnicodeError, ValueError) as exc:
        raise HTTPException(422, 'Use a public domain or a public HTTP(S) website URL') from exc


def target(value: str, entity_type: str) -> str:
    """Conservative, canonical URL for a SAVED Domain or Website entity."""
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 130:
        raise HTTPException(422, 'Invalid saved entity label')
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise HTTPException(422, 'Invalid characters in saved entity label')
    if entity_type == 'Domain':
        if any(mark in value for mark in '/?#:@\\'):
            raise HTTPException(422, 'Domain entities must contain only a public hostname')
        return 'https://' + _hostname(value) + '/'
    if entity_type != 'Website':
        raise HTTPException(422, 'Select a saved Domain or Website entity')
    try:
        parsed = urlsplit(value)
        if (parsed.scheme.lower() not in ('http', 'https') or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or parsed.query or parsed.fragment or parsed.port not in (None, 80, 443)
                or '\\' in value):
            raise ValueError('Unsupported website URL')
        host = _hostname(parsed.hostname)
        if ':' in parsed.netloc and parsed.port is not None:
            raise ValueError('Port-bearing websites excluded from archive lookup')
        return urlunsplit((parsed.scheme.lower(), host, parsed.path or '/', '', ''))
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, 'Use an HTTP(S) website URL without credentials, query or fragment') from exc


def _same_target(original: object, requested: str) -> bool:
    if not isinstance(original, str) or len(original) > 2048:
        return False
    try:
        current, expected = urlsplit(original), urlsplit(requested)
        return (current.scheme.lower() in {'http', 'https'}
                and not current.username and not current.password
                and current.port in (None, 80, 443)
                and _hostname(current.hostname or '') == expected.hostname
                and (current.path or '/').rstrip('/') == (expected.path or '/').rstrip('/')
                and not current.query and not current.fragment)
    except (ValueError, HTTPException):
        return False


def _date(value: object) -> str:
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        return ''
    try:
        return datetime.strptime(value, '%Y%m%d%H%M%S').replace(tzinfo=timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    except ValueError:
        return ''


async def _get(url: str, *, params: dict | None = None) -> str | None:
    """Fixed-host GET, bounded byte stream, 404-as-no-records, no redirects."""
    if url not in {_WAYBACK, _COLLECTIONS} and not (
            url.startswith(_INDEX_BASE) and _INDEX_ID.fullmatch(url[len(_INDEX_BASE):].removesuffix('-index'))
            and url.endswith('-index')):
        raise ValueError('Non-allowlisted archive index endpoint')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(14.0, connect=4.0),
                                     trust_env=False, follow_redirects=False) as client:
            async with client.stream('GET', url, params=params,
                                     headers={'Accept': 'application/json',
                                              'User-Agent': 'AtlasResearch/0.35.0 (+read-only archive metadata)'}) as response:
                if response.status_code in (404, 410):
                    return None
                if response.status_code == 429:
                    raise HTTPException(429, 'Archive index rate limit reached; retry later')
                if response.status_code in (401, 403):
                    raise HTTPException(503, 'Archive index denied access')
                if response.status_code != 200:
                    raise HTTPException(502, 'Archive index is temporarily unavailable')
                size, blocks = 0, []
                async for block in response.aiter_bytes():
                    size += len(block)
                    if size > _BODY_MAX:
                        raise HTTPException(502, 'Archive index response exceeded 400 KB limit')
                    blocks.append(block)
        return b''.join(blocks).decode('utf-8', errors='strict')
    except HTTPException:
        raise
    except (httpx.HTTPError, UnicodeError) as exc:
        raise HTTPException(502, 'Archive index request failed') from exc


def _sha_key(*values: str) -> str:
    return sha256('\x00'.join(values).encode('utf-8')).hexdigest()[:32]


async def wayback(value: str, entity_type: str) -> dict:
    """One bounded CDX request for matching, successful historical HTML captures."""
    requested = target(value, entity_type)
    raw = await _get(_WAYBACK, params={
        'url': requested, 'output': 'json',
        'fl': 'timestamp,original,statuscode,mimetype,digest',
        'filter': 'statuscode:200', 'collapse': 'timestamp:8',
        'limit': '-30', 'matchType': 'exact',
    })
    try:
        data = json.loads(raw) if raw is not None else []
        if not isinstance(data, list):
            raise ValueError('Unexpected CDX result')
        if not data:
            records = []
        else:
            columns = data[0]
            required = {'timestamp', 'original', 'statuscode', 'mimetype', 'digest'}
            if not isinstance(columns, list) or not required.issubset(columns):
                raise ValueError('Unexpected CDX columns')
            records = [dict(zip(columns, row)) for row in data[1:65]
                       if isinstance(row, list) and len(row) == len(columns)]
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(502, 'Wayback capture index schema unavailable') from exc

    checked, findings, seen = _utc(), [], set()
    # Sort chronologically before marking changes in the provider's digest.
    valid = []
    for record in records:
        stamp = record.get('timestamp')
        if (_date(stamp) and str(record.get('statuscode')) == '200'
                and str(record.get('mimetype', '')).lower().startswith(('text/html', 'application/xhtml'))
                and _same_target(record.get('original'), requested)):
            fingerprint = str(record.get('digest') or '')
            valid.append((stamp, str(record['original']), fingerprint if _FINGERPRINT.fullmatch(fingerprint) else ''))
    previous = None
    for stamp, original, digest in sorted(valid):
        if stamp in seen:
            continue
        seen.add(stamp)
        capture_url = f'https://web.archive.org/web/{stamp}/{original}'
        change = ('First comparable indexed capture' if previous is None else
                  'Different provider digest from preceding listed capture' if digest and previous and digest != previous else
                  'Same provider digest as preceding listed capture' if digest and previous else
                  'Index digest unavailable; content difference cannot be assessed')
        previous = digest
        findings.append({
            'type': 'Website', 'label': f'Wayback {stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} · {urlsplit(requested).hostname}'[:130],
            'relation': 'has archived web capture (review before import)',
            'sourceUrl': capture_url, 'externalId': 'wb:' + _sha_key(stamp, original),
            'citation': f'Wayback Machine CDX index; archived { _date(stamp) }; index retrieved {checked}',
            'notes': (f'Original URL: {original}. {change}. '
                      f'Index digest: {digest or "not supplied"}. '
                      'Provider index metadata only; a different digest does not establish a meaningful textual change.'),
            'confidence': 'Unverified',
        })
        if len(findings) >= _RESULTS_MAX:
            break
    return {'provider': 'Internet Archive Wayback Machine', 'subject': requested,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'notice': ('Historical CDX metadata only: no archived HTML fetched or compared, and no archive capture '
                       'was created. Capture timestamps are not publication dates. Missing results do not prove '
                       'a page never existed. Provider digests are comparison hints, not Atlas evidence hashes.')}


async def common_crawl(value: str, entity_type: str) -> dict:
    """Discover captures from one current Common Crawl index (2 bounded GETs)."""
    requested = target(value, entity_type)
    metadata = await _get(_COLLECTIONS)
    try:
        collections = json.loads(metadata) if metadata is not None else []
        if not isinstance(collections, list):
            raise ValueError('Invalid collection list')
        available = [row['id'] for row in collections[:1000] if isinstance(row, dict)
                     and isinstance(row.get('id'), str) and _INDEX_ID.fullmatch(row['id'])]
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(502, 'Common Crawl collection index schema unavailable') from exc
    if not available:
        raise HTTPException(503, 'No Common Crawl index currently available')
    index_id = max(available)
    endpoint = _INDEX_BASE + index_id + '-index'
    # Only the collection identifier is extracted from the external response;
    # the HTTPS host and path structure are fixed by Atlas.
    params = {'url': requested, 'output': 'json', 'limit': '24'}
    raw = await _get(endpoint, params=params)
    findings, seen, checked = [], set(), _utc()
    for line in (raw or '').splitlines()[:100]:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise HTTPException(502, 'Common Crawl index returned invalid JSONL') from exc
        if not isinstance(row, dict):
            raise HTTPException(502, 'Common Crawl index returned an invalid record')
        stamp = row.get('timestamp')
        original = row.get('url')
        if (not _date(stamp) or not _same_target(original, requested)
                or str(row.get('status')) != '200'
                or not str(row.get('mime') or row.get('mime-detected') or '').lower().startswith(('text/html', 'application/xhtml'))):
            continue
        key = (str(stamp), str(original))
        if key in seen:
            continue
        seen.add(key)
        digest = str(row.get('digest') or '')
        digest = digest if _FINGERPRINT.fullmatch(digest) else ''
        findings.append({
            'type': 'Dataset',
            'label': f'Common Crawl {stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} · {urlsplit(requested).hostname}'[:130],
            'relation': 'has indexed historical crawl record (review before import)',
            'sourceUrl': endpoint + '?url=' + quote(requested, safe='') + '&output=json',
            'externalId': 'cc:' + _sha_key(index_id, str(stamp), str(original)),
            'citation': f'Common Crawl {index_id} URL Index; captured {_date(stamp)}; retrieved {checked}',
            'notes': (f'Provider index references {original}; reported status 200 and HTML. '
                      f'Index digest: {digest or "not supplied"}. '
                      'A crawl index row is not an archived-page playback URL; no WARC content was retrieved.'),
            'confidence': 'Unverified',
        })
        if len(findings) >= _RESULTS_MAX:
            break
    return {'provider': 'Common Crawl', 'subject': requested,
            'status': 'found' if findings else 'no_results', 'findings': findings,
            'notice': (f'Only the latest indexed collection ({index_id}) was checked; older collections were not searched. '
                       'Two public index requests; no archived content downloaded. No results do not establish absence '
                       'from Common Crawl. Capture dates are not publication dates.')}
