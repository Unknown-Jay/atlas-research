"""Exact, public-only GitHub/GitLab username research.

No bulk username enumeration, auth recovery probing, follower harvesting, email
correlation, or automated claims that two accounts belong to the same person.
Providers are fixed HTTPS hosts, and only public response fields are used.
"""
from __future__ import annotations

import json
import re
from urllib.parse import quote

import httpx
from fastapi import HTTPException

GITHUB = 'https://api.github.com/users/'
GITLAB = 'https://gitlab.com/api/v4/users'
MAX_RESPONSE = 256_000


def valid_username(username: str, provider: str) -> str:
    value = username.strip().lstrip('@')
    if provider == 'github':
        ok = bool(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', value)) and '--' not in value
    else:
        ok = bool(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9_.-]{0,61}[A-Za-z0-9_])?', value))
    if not ok:
        raise HTTPException(422, f'Invalid {provider} username; enter an exact public handle, not a URL')
    return value


async def provider_json(url: str, params: dict | None = None):
    """Bounded request to fixed provider endpoint; never follow redirects."""
    # Caller passes only GITHUB + strictly validated username or GITLAB.
    if not (url.startswith(GITHUB) and '/' not in url[len(GITHUB):]) and url != GITLAB:
        raise HTTPException(422, 'Unapproved public profile provider')
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=4), follow_redirects=False,
                                     trust_env=False, headers={'Accept':'application/json',
                                     'User-Agent':'AtlasResearch/0.14 public profile research'}) as client:
            async with client.stream('GET', url, params=params) as response:
                if response.status_code == 404:
                    return None
                if response.status_code in (403, 429):
                    raise HTTPException(503, 'Provider unavailable or rate limited; profile status unknown')
                if response.status_code >= 400 or response.is_redirect:
                    raise HTTPException(502, 'Public profile provider returned an unexpected response')
                if 'application/json' not in response.headers.get('content-type','').lower():
                    raise HTTPException(502, 'Profile provider did not return JSON')
                data=bytearray()
                async for block in response.aiter_bytes():
                    data.extend(block)
                    if len(data)>MAX_RESPONSE:
                        raise HTTPException(502, 'Public profile response exceeded 256 KB')
                try:
                    return json.loads(data)
                except ValueError:
                    raise HTTPException(502, 'Profile provider returned invalid JSON') from None
    except HTTPException:
        raise
    except httpx.RequestError:
        raise HTTPException(502, 'Could not contact public profile provider') from None


def trimmed(value: object, max_length: int = 180) -> str:
    return str(value or '').strip()[:max_length]


def social_finding(platform: str, username: str, account_id: str, profile_url: str) -> dict:
    return {
        'type': 'Website', 'label': profile_url[:130],
        'relation': f'public {platform} profile', 'sourceUrl': profile_url,
        'citation': f'{platform} public user API · exact username {username}'[:600],
        'notes': ('Public platform profile observed for this handle. This does NOT establish '
                  'the account holder’s identity, control of another account, or a link to '
                  'a specific person. Usernames can be reassigned. Review the profile before importing.'),
        'externalId': f'{platform.lower()}:{account_id}'[:80],
    }


async def inspect_username(raw: str, platform: str) -> dict:
    platform = platform.strip().lower()
    if platform not in ('github','gitlab'):
        raise HTTPException(422, 'Supported platforms: github, gitlab')
    username = valid_username(raw, platform)
    display = {'github': 'GitHub', 'gitlab': 'GitLab'}[platform]
    result = await (provider_json(GITHUB+quote(username, safe='')) if platform == 'github' else
                    provider_json(GITLAB, {'username': username, 'per_page': 1}))
    row = None
    if platform == 'gitlab':
        if not isinstance(result, list):
            raise HTTPException(502, 'Unexpected GitLab response')
        row = next((v for v in result[:5] if isinstance(v,dict) and
                    str(v.get('username','')).casefold() == username.casefold()), None)
    elif isinstance(result, dict):
        row = result
    elif result is not None:
        raise HTTPException(502, 'Unexpected GitHub response')
    # A missing public result at lookup time is not proof of a permanent absence.
    if row is None:
        return {'provider': f'{display} Social Intelligence', 'subject': username,
                'status': 'not_found', 'metadata': {'platform': platform, 'username': username,
                'identityVerified': False}, 'findings': [],
                'notice': 'No matching public profile was returned at lookup time. This is not proof that the username is unregistered, and access restrictions can affect results.'}
    handle = trimmed(row.get('login') if platform=='github' else row.get('username'), 70)
    account_id = trimmed(row.get('id'), 60)
    if not account_id.isdecimal() or handle.casefold() != username.casefold():
        raise HTTPException(502, 'Provider response did not match the requested exact username')
    url = f'https://{platform}.com/{quote(handle, safe="")}'
    metadata = {
        'platform': platform, 'username': handle, 'publicDisplayName': trimmed(row.get('name'),130),
        'accountId': account_id, 'profileUrl': url,
        'publicBio': trimmed(row.get('bio'), 300) if platform == 'github' else '',
        'createdAt': trimmed(row.get('created_at'), 40),
        'identityVerified': False, 'otherPlatformsMatched': False,
    }
    return {'provider': f'{display} Social Intelligence', 'subject': username,
            'status': 'found', 'metadata': metadata,
            'findings': [social_finding(display, handle, account_id, url)],
            'notice': 'Exact public username match on one platform. This is not identity verification or evidence that accounts on different platforms belong to the same person. Analyst approval required before graph import.'}
