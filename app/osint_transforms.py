"""Atlas v0.28.1.1: bounded, analyst-reviewed public OSINT transforms.

Username discovery uses exact public APIs and optionally checks one Telegram
public CHANNEL preview. Restricted social-profile URLs are not scraped.
No automatic graph writes or cross-platform identity claims.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from dataclasses import asdict, dataclass
from urllib.parse import quote

import httpx

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import intelligence_sources, social_intel


@dataclass(frozen=True)
class TransformSpec:
    id: str
    name: str
    input_types: tuple[str, ...]
    providers: tuple[str, ...]
    description: str
    needs_secret: bool = False


TRANSFORMS = (
    TransformSpec('username_discovery', 'Public username discovery', ('Username',),
                  ('github', 'gitlab', 'bluesky', 'telegram_public_web'),
                  'Three exact public API checks, one Telegram public-channel preview; other links unverified.'),
)


class UsernameDiscoveryQuery(BaseModel):
    username: str = Field(min_length=2, max_length=32)


_HANDLE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,28}[A-Za-z0-9_]\Z')


def normalize_handle(raw: str) -> str:
    value = raw.strip()
    if value.startswith('@'):
        value = value[1:]
    if not _HANDLE.fullmatch(value) or '..' in value or any(ord(c) < 32 for c in value):
        raise HTTPException(422, 'Enter a single public username (2–30 characters), not a URL, email or account ID')
    return value


def disabled() -> set[str]:
    return {v.strip().lower() for v in os.getenv('ATLAS_DISABLED_CONNECTORS', '').split(',') if v.strip()}


def catalog() -> dict:
    blocked = disabled()
    return {'transforms': [
        {**asdict(spec), 'enabled': spec.id not in blocked,
         'providersEnabled': [provider for provider in spec.providers if provider not in blocked]}
        for spec in TRANSFORMS]}


def profile_link_candidates(handle: str) -> list[dict]:
    """URL templates only. Not evidence of account existence or shared ownership."""
    candidates = []
    encoded = quote(handle, safe='')
    tests = (
        ('Instagram', 'https://www.instagram.com/', '/',
         bool(re.fullmatch(r'[A-Za-z0-9_.]{1,30}', handle))),
        ('Facebook', 'https://www.facebook.com/', '',
         bool(re.fullmatch(r'[A-Za-z0-9.]{5,30}', handle)) and '..' not in handle),
        ('X', 'https://x.com/', '',
         bool(re.fullmatch(r'[A-Za-z0-9_]{1,15}', handle))),
        ('Telegram', 'https://t.me/', '',
         bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}', handle))),
    )
    for name, prefix, suffix, allowed in tests:
        if allowed:
            candidates.append({'platform': name, 'url': prefix + encoded + suffix,
                               'status': 'not_checked', 'importable': False})
    return candidates


# This is a public CHANNEL preview check, not a Telegram account/user lookup.
# Telegram has distinct interfaces for users, channels, groups and bots.
TELEGRAM_PREVIEW_MAX_BYTES = 160_000


class _TelegramChannelPage(HTMLParser):
    """Parse only the publicly displayed exact handle from Telegram's channel header.

    Generic 200 HTML or a sign-in prompt must NEVER be classified as a match.
    """
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.header_seen = False
        self._in_username = 0
        self.usernames: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]):
        if tag not in ('div', 'span'):
            return
        classes = dict(attrs).get('class') or ''
        if 'tgme_channel_info_header_title' in classes.split():
            self.header_seen = True
        if 'tgme_channel_info_header_username' in classes.split():
            self._in_username += 1
        elif self._in_username:
            self._in_username += 1

    def handle_endtag(self, tag: str):
        if tag in ('div', 'span') and self._in_username:
            self._in_username -= 1

    def handle_data(self, data: str):
        if self._in_username:
            self.usernames.append(data.strip())


def _telegram_page_matches(body: str, handle: str) -> bool:
    parser = _TelegramChannelPage()
    try:
        parser.feed(body)
        return parser.header_seen and any(
            part.strip().lstrip('@').casefold() == handle.casefold()
            for part in parser.usernames)
    except ValueError:
        return False


async def telegram_public_channel_preview(handle: str) -> dict:
    """Single GET to an exact, allowlisted HTTPS public channel preview URL.

    Conservative: no redirects, no cookies, no browser emulation, strict byte cap.
    A 404 means only 'no public channel preview', not 'no Telegram account'.
    """
    url = 'https://t.me/s/' + quote(handle, safe='')
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    result = {'provider': 'telegram_public_web', 'platform': 'Telegram',
              'url': 'https://t.me/' + quote(handle, safe=''),
              'status': 'inconclusive', 'checkedAt': stamp}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=4),
                                     follow_redirects=False, trust_env=False,
                                     headers={'User-Agent':'AtlasResearch/0.28.1 public-channel research',
                                              'Accept':'text/html'}) as client:
            async with client.stream('GET', url) as response:
                if response.status_code == 404:
                    result['status'] = 'no_public_channel_preview'
                    return result
                if response.status_code in (401, 403, 429) or response.status_code >= 500:
                    result['status'] = 'unavailable'
                    return result
                if response.status_code != 200:
                    return result
                if 'text/html' not in response.headers.get('content-type', '').lower():
                    return result
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > TELEGRAM_PREVIEW_MAX_BYTES:
                        # The relevant channel header appears near the start;
                        # never download long channel histories to confirm it.
                        if _telegram_page_matches(body[:TELEGRAM_PREVIEW_MAX_BYTES].decode('utf-8', 'replace'), handle):
                            result['status'] = 'found'
                            result['evidenceUrl'] = url
                        else:
                            result['status'] = 'unavailable'
                        return result
                    if _telegram_page_matches(body.decode('utf-8', 'replace'), handle):
                        result['status'] = 'found'
                        result['evidenceUrl'] = url
                        return result
                return result
    except httpx.RequestError:
        result['status'] = 'unavailable'
        return result


def _telegram_finding(handle: str, preview: dict) -> dict:
    return {
        'type': 'Website', 'label': preview['url'][:130],
        'relation': 'candidate public telegram channel',
        'sourceUrl': preview['evidenceUrl'],
        'citation': 'Telegram public channel web preview · exact visible @username',
        'notes': ('A public Telegram channel preview displayed this handle at lookup time ('
                  + preview['checkedAt'] + '). This does not check personal Telegram '
                  'accounts, identify an operator, or establish a link to any other profile. '
                  'Independently review this evidence before approving a graph relationship.'),
        'externalId': ('telegram-public-channel:' + handle.casefold())[:80],
        'confidence': 'Unverified',
    }


async def username_discovery(raw: str) -> dict:
    handle = normalize_handle(raw)
    blocked = disabled()
    if 'username_discovery' in blocked:
        raise HTTPException(403, 'Public username discovery is disabled by the Atlas administrator')

    findings: list[dict] = []
    checks: list[dict] = []
    # Each site is contacted at most once, sequentially. No crawls, no browser automation,
    # no session cookies, and no fallback to login or password-reset endpoints.
    for provider in ('github', 'gitlab', 'bluesky'):
        if provider in blocked:
            checks.append({'provider': provider, 'status': 'disabled'})
            continue
        try:
            if provider in ('github', 'gitlab'):
                # Provider-specific username grammars differ. An invalid username
                # is not the same as a negative API lookup.
                try:
                    social_intel.valid_username(handle, provider)
                except HTTPException:
                    checks.append({'provider': provider, 'status': 'inapplicable'})
                    continue
                response = await social_intel.inspect_username(handle, provider)
            else:
                # Bare usernames only: test the specific .bsky.social namespace.
                # A custom-domain Bluesky handle must be investigated separately.
                if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,27}[A-Za-z0-9])?', handle):
                    checks.append({'provider': provider, 'status': 'inapplicable'})
                    continue
                response = await intelligence_sources.inspect('bluesky', handle.lower() + '.bsky.social')
            for record in response.get('findings', [])[:1]:
                if not isinstance(record, dict):
                    continue
                # A confirmed public account is NOT proof of a link to a person,
                # original username lead, or any other platform account.
                findings.append({**record, 'relation': f'candidate public {provider} account',
                                 'confidence': 'Unverified',
                                 'notes': ('Exact public account handle observed. Linking this to the '
                                           'research username or another account is a candidate association '
                                           'only; independently verify before approval. '
                                           + str(record.get('notes') or ''))[:1000]})
            checks.append({'provider': provider,
                           'status': 'found' if response.get('findings') else 'not_found'})
        except HTTPException as exc:
            if exc.status_code == 403:
                checks.append({'provider': provider, 'status': 'disabled'})
            else:
                checks.append({'provider': provider, 'status': 'unavailable'})
        # Unexpected exceptions must not be silently converted into 'not found'.

    # An optional single public-page check provides independent channel evidence.
    # Other social sites are not queried through unsupported browser scraping.
    if 'telegram_public_web' in blocked:
        telegram = {'provider': 'telegram_public_web', 'platform': 'Telegram',
                    'status': 'disabled', 'url': 'https://t.me/' + quote(handle, safe='')}
    elif not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{4,31}', handle):
        telegram = {'provider': 'telegram_public_web', 'platform': 'Telegram',
                    'status': 'inapplicable', 'url': 'https://t.me/' + quote(handle, safe='')}
    else:
        telegram = await telegram_public_channel_preview(handle)
        if telegram['status'] == 'found':
            findings.append(_telegram_finding(handle, telegram))
    checks.append({'provider': 'telegram_public_web', 'status': telegram['status']})
    links = profile_link_candidates(handle)
    for link in links:
        if link['platform'] == 'Telegram':
            link['status'] = telegram['status']
            link['checkedAt'] = telegram.get('checkedAt')
            # Still not importable via the template. Only evidence-backed
            # findings enter the analyst-reviewed transform results.
    pending = any(check['status'] in ('unavailable','inconclusive') for check in checks)
    attempted = any(check['status'] in ('found', 'not_found', 'no_public_channel_preview') for check in checks)
    overall = ('found' if findings else 'partial' if pending else
               'not_found' if attempted else 'unavailable')
    return {
        'provider': 'Atlas Public Username Discovery',
        'subject': handle,
        'status': overall,
        'metadata': {'identityVerified': False, 'otherPlatformsMatched': False,
                     'providerChecks': checks,
                     'unverifiedLinks': links,
                     'publicWebChecks': [telegram]},
        'findings': findings,
        'notice': ('Exact API matches and a confirmed public Telegram CHANNEL preview are reviewable. '
                   'Instagram, Facebook and X URLs are unchecked templates, never importable. '
                   'Matching usernames do not establish shared ownership or identity. '
                   'A missing Telegram preview does not mean an account is absent. Provider failures mean unknown. No private contact, account recovery, '
                   'follower harvesting, or IP attribution performed.'),
    }
