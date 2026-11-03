"""Conservative contact intelligence: numbering-plan metadata and public DNS only.

No account enumeration, mailbox verification, SMTP probing, owner identification,
phone reverse lookup, or private/social account correlation.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from fastapi import HTTPException
from . import providers

# Character/length check is intentionally not a claim that the mailbox exists.
LOCAL_PART = re.compile(r"^[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+$")


def _finding(type_: str, label: str, relation: str, citation: str,
             notes: str, url: str = "") -> dict:
    return {"type": type_, "label": label[:130], "relation": relation,
            "sourceUrl": url, "citation": citation[:600],
            "notes": notes[:4000], "externalId": ""}


async def inspect_email(raw: str) -> dict:
    raw = raw.strip()
    if len(raw) > 254 or raw.count('@') != 1:
        raise HTTPException(422, "Expected a valid email-address structure")
    local, domain_raw = raw.rsplit('@', 1)
    if not 1 <= len(local) <= 64 or not LOCAL_PART.fullmatch(local) or local.startswith('.') or local.endswith('.') or '..' in local:
        raise HTTPException(422, "Unsupported or malformed email local-part")
    domain = providers.domain_name(domain_raw)
    findings = [_finding('Domain', domain, 'email domain',
                         'Domain parsed from analyst-supplied email address',
                         'Structural relationship only. It does not verify the mailbox, its owner, or any account registration.')]
    mx_source = f"https://dns.google/resolve?name={quote(domain)}&type=MX"
    status, mx_hosts, note = 'unavailable', [], ''
    try:
        dns = await providers.dns_lookup(domain, 'MX')
        code = dns.get('Status')
        if code == 0:
            status = 'no_explicit_mx'
            for row in dns.get('Answer') or []:
                if row.get('type') != 15:
                    continue
                value = str(row.get('data') or '').strip().split()
                if len(value) != 2 or not value[0].isdigit() or value[1] == '.':
                    continue
                try:
                    host = providers.domain_name(value[1])
                except HTTPException:
                    continue
                if host in mx_hosts:
                    continue
                mx_hosts.append(host)
                findings.append(_finding('Domain', host, 'domain MX server',
                            f"Public DNS MX answer for {domain} (priority {value[0]})",
                            'The MX record applies to the address domain, not the individual mailbox. It does not demonstrate account existence, ownership, or correspondence.',
                            mx_source))
                if len(mx_hosts) >= 12:
                    break
            if mx_hosts:
                status = 'records_found'
        elif code == 3:
            status = 'domain_not_found'
        else:
            note = 'DNS resolver did not provide a successful MX response.'
    except Exception:
        # A third-party lookup failure must not become a false "no MX" conclusion.
        note = 'MX lookup unavailable; structural domain extraction is still available.'
    return {"provider": "Email Intelligence", "subject": raw,
            "metadata": {"domain": domain, "syntaxSupported": True,
                         "mxStatus": status, "mxHosts": mx_hosts,
                         "mailboxVerified": False}, "findings": findings,
            "notice": ("Only the email domain and public domain-level MX records were examined. "
                       "No SMTP probe or account-existence test was performed. " + note).strip()}


def inspect_phone(raw: str, region: str | None = None) -> dict:
    """Return numbering metadata; no network request and no owner inference."""
    raw = raw.strip()
    if not 5 <= len(raw) <= 40 or not re.fullmatch(r"\+?[0-9\s().-]+", raw):
        raise HTTPException(422, "Phone number should contain digits and optional international + prefix")
    region = (region or '').strip().upper() or None
    if region and not re.fullmatch(r'[A-Z]{2}', region):
        raise HTTPException(422, "Region must be a two-letter ISO code (for example FI)")
    try:
        import phonenumbers
        from phonenumbers import PhoneNumberFormat, PhoneNumberType
    except ImportError:
        raise HTTPException(503, "Phone metadata library is not installed; install project requirements") from None
    try:
        value = phonenumbers.parse(raw, None if raw.startswith('+') else region)
    except phonenumbers.NumberParseException:
        raise HTTPException(422, "Phone number cannot be parsed; use +countrycode format or supply a region") from None
    possible = bool(phonenumbers.is_possible_number(value))
    valid = bool(phonenumbers.is_valid_number(value))
    normalized = phonenumbers.format_number(value, PhoneNumberFormat.E164)
    code = int(value.country_code)
    iso = phonenumbers.region_code_for_number(value) or ''
    # Assignment metadata is often stale after porting, and is not evidence of live connectivity.
    kind = phonenumbers.number_type(value)
    line_types = {
        PhoneNumberType.MOBILE: 'mobile numbering range',
        PhoneNumberType.FIXED_LINE: 'fixed-line numbering range',
        PhoneNumberType.FIXED_LINE_OR_MOBILE: 'fixed-line or mobile range',
        PhoneNumberType.TOLL_FREE: 'toll-free numbering range',
        PhoneNumberType.PREMIUM_RATE: 'premium-rate numbering range',
        PhoneNumberType.VOIP: 'VoIP numbering range',
    }
    line_type = line_types.get(kind, 'unclassified numbering range') if valid else 'unknown'
    findings = []
    if valid and iso and iso != '001':
        findings.append(_finding('Place', f'{iso} numbering region', 'numbering plan region',
            f'libphonenumber numbering metadata (+{code}, region {iso})',
            'This describes telephone numbering allocation only. It does not show where the phone, subscriber, or user is located, and does not establish ownership or current service.',
            'https://github.com/google/libphonenumber'))
    return {"provider": "Phone Intelligence", "subject": raw,
            "metadata": {"e164": normalized, "countryCallingCode": code,
                         "numberingRegion": iso or 'unknown', "possible": possible,
                         "validNumberingPattern": valid, "lineType": line_type,
                         "ownerKnown": False, "activeServiceKnown": False},
            "findings": findings,
            "notice": "Offline numbering-plan metadata only. Valid format is not proof of an active number, subscriber identity, current location, or app usage."}
