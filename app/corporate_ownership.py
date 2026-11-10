"""GLEIF Level 2 observations for an exact, analyst-selected legal entity."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import re

from fastapi import HTTPException

from . import intelligence_sources as sources, provider_usage

TRANSFORM_ID = 'gleif_corporate_structure'
_LEI = re.compile(r'(?:LEI:\s*)?([A-Z0-9]{18}[0-9]{2})', re.ASCII | re.IGNORECASE)
_PERIODS = {
    'RELATIONSHIP_PERIOD': 'Relationship period',
    'ACCOUNTING_PERIOD': 'Accounting period',
    'DOCUMENT_FILING_PERIOD': 'Document filing period',
}
_RELATIONSHIPS = {
    'direct': 'IS_DIRECTLY_CONSOLIDATED_BY',
    'ultimate': 'IS_ULTIMATELY_CONSOLIDATED_BY',
}
_EXCEPTION_REASONS = {
    'NO_LEI': 'parent has no LEI',
    'NATURAL_PERSONS': 'natural-person control was reported under the consolidation exception',
    'NON_CONSOLIDATING': 'no accounting consolidation under the applicable definition',
    'NO_KNOWN_PERSON': 'no known controlling person under the applicable definition',
    'NON_PUBLIC': 'parent information was withheld',
}


def _parse_lei(value: object) -> str:
    match = _LEI.fullmatch(value.strip()) if isinstance(value, str) else None
    if not match:
        return ''
    lei = match[1].upper()
    digits = ''.join(c if c.isdigit() else str(ord(c) - 55) for c in lei)
    return lei if int(digits) % 97 == 1 else ''


def input_lei(label: object, external_id: object = '') -> str:
    from_label = _parse_lei(label)
    if isinstance(external_id, str) and external_id.lower().startswith('lei:'):
        from_id = _parse_lei(external_id)
        if not from_id or (from_label and from_label != from_id):
            raise HTTPException(422, 'Saved LEI is invalid or conflicts with the entity label')
        return from_id
    if from_label:
        return from_label
    raise HTTPException(422, 'Requires a checksum-valid LEI in the Organization label or its saved LEI identifier')


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _text(value: object, limit: int = 120) -> str:
    return ' '.join(value.split())[:limit] if isinstance(value, str) else ''


def _record(response: object, resource_type: str) -> tuple[dict, dict]:
    record = _object(_object(response).get('data'))
    attributes = record.get('attributes')
    if record.get('type') != resource_type or not isinstance(attributes, dict):
        raise HTTPException(502, 'GLEIF returned an unexpected corporate structure record')
    return record, attributes


def _parent_finding(response: object, lei: str, role: str, url: str,
                    jurisdiction: str, checked: str) -> dict | None:
    record, attrs = _record(response, 'relationship-records')
    relationship = _object(attrs.get('relationship'))
    registration = _object(attrs.get('registration'))
    start = _object(relationship.get('startNode'))
    end = _object(relationship.get('endNode'))
    if (relationship.get('type') != _RELATIONSHIPS[role]
            or start.get('type') != 'LEI' or start.get('id') != lei):
        raise HTTPException(502, 'GLEIF relationship did not match the selected LEI and scope')
    parent = end.get('id')
    if end.get('type') != 'LEI' or not parent or _parse_lei(parent) != parent:
        return None
    record_id = _text(record.get('id'), 210)
    if parent == lei or not record_id:
        raise HTTPException(502, 'GLEIF relationship lacked a usable source identifier')
    periods = relationship.get('periods')
    dates = []
    for period in periods[:6] if isinstance(periods, list) else []:
        period = _object(period)
        period_type = _text(period.get('type'))
        if period_type in _PERIODS:
            dates.append(f"{_PERIODS[period_type]}: "
                         f"{_text(period.get('startDate'), 30) or 'unreported'} to "
                         f"{_text(period.get('endDate'), 30) or 'unreported'}")
    finding = sources.finding(
        'Organization', f'LEI: {parent}', f'GLEIF reported {role} accounting consolidating parent', url,
        f'GLEIF Level 2 · retrieved {checked} · record {record_id}',
        f"Child LEI {lei} · child jurisdiction {jurisdiction or 'unreported'}. "
        f"Relationship status: {_text(relationship.get('status'), 30) or 'unreported'}. "
        f"Registration: {_text(registration.get('status'), 30) or 'unreported'}. "
        f"Updated: {_text(registration.get('lastUpdateDate'), 30) or 'unreported'}. "
        f"{'; '.join(sorted(dates)) or 'No relationship, accounting or filing dates supplied'}.",
        'lei:' + parent,
    )
    return {**finding, 'sourceRecordId': record_id}


async def inspect(lei: str) -> dict:
    """Inspect an LEI after the Hub reserves the first request."""
    lei = input_lei(lei)
    url = f'{sources.GLEIF}/{lei}'
    checked = datetime.now(timezone.utc).isoformat(timespec='seconds')
    notice = ['GLEIF reports accounting consolidation. Review the relationship and registration dates. '
              'These records do not establish beneficial owners or shareholdings.']
    findings = []
    try:
        async with asyncio.timeout(18):
            response = await sources.provider_json(url)
            if response is None:
                return sources.result('GLEIF', lei, [], 'No GLEIF record for this LEI. Registry coverage varies.')
            record, attrs = _record(response, 'lei-records')
            if record.get('id') != lei:
                raise HTTPException(502, 'GLEIF returned a different subject LEI')
            jurisdiction = _text(_object(attrs.get('entity')).get('jurisdiction'), 16)
            for role in _RELATIONSHIPS:
                scope = f'{role}-parent'
                links = _object(_object(_object(record.get('relationships')).get(scope)).get('links'))
                relationship_url = f'{url}/{scope}-relationship'
                exception_url = f'{url}/{scope}-reporting-exception'
                if links.get('relationship-record') == relationship_url:
                    provider_usage.reserve('gleif')
                    detail = await sources.provider_json(relationship_url)
                    row = None
                    if detail is not None:
                        row = _parent_finding(detail, lei, role, relationship_url, jurisdiction, checked)
                    if row:
                        findings.append(row)
                    else:
                        notice.append(f'{role.title()} parent: no usable parent LEI was returned.')
                elif links.get('reporting-exception') == exception_url:
                    provider_usage.reserve('gleif')
                    detail = await sources.provider_json(exception_url)
                    _, exception = _record(detail, 'reporting-exceptions')
                    if (exception.get('lei') != lei
                            or exception.get('category') != f'{role.upper()}_ACCOUNTING_CONSOLIDATION_PARENT'):
                        raise HTTPException(502, 'GLEIF reporting exception did not match the selected LEI and scope')
                    reason = _EXCEPTION_REASONS.get(_text(exception.get('reason')), 'other reporting exception')
                    notice.append(f'{role.title()} parent: {reason} ({exception_url}).')
                else:
                    notice.append(f'{role.title()} parent: GLEIF supplied no usable relationship or reporting exception.')
    except TimeoutError as exc:
        raise HTTPException(504, 'GLEIF corporate structure lookup timed out') from exc
    return sources.result('GLEIF', lei, findings, ' '.join(notice), {'subjectVerified': True})
