"""Atlas v0.28.1: bounded, analyst-reviewed public OSINT transforms.

Username discovery only calls existing exact-public-profile adapters on fixed hosts.
Candidate links for restricted services are NOT fetched, verified, or importable.
No graph writes or claims that matching handles belong to the same person.
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass
from urllib.parse import quote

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
                  ('github', 'gitlab', 'bluesky'),
                  'Three exact public API checks; separate unverified links for other sites.'),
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

    pending = any(check['status'] == 'unavailable' for check in checks)
    attempted = any(check['status'] in ('found', 'not_found') for check in checks)
    overall = ('partial' if pending else 'found' if findings else
               'not_found' if attempted else 'unavailable')
    return {
        'provider': 'Atlas Public Username Discovery',
        'subject': handle,
        'status': overall,
        'metadata': {'identityVerified': False, 'otherPlatformsMatched': False,
                     'providerChecks': checks,
                     'unverifiedLinks': profile_link_candidates(handle)},
        'findings': findings,
        'notice': ('Only exact API-returned public account handles are reviewable findings. '
                   'Other platform links are URL templates, never checked and never importable. '
                   'Matching usernames do not establish shared ownership or identity. '
                   'Provider failures mean unknown, not absent. No private contact, account recovery, '
                   'follower harvesting, or IP attribution performed.'),
    }
