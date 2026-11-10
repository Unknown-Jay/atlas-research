"""Explicitly opted-in observations of exact financial provider records."""
from __future__ import annotations

import asyncio
import os

from fastapi import HTTPException

from . import blockchain_intelligence, corporate_compliance, corporate_ownership
from . import intelligence_sources, provider_usage, transform_hub

MIN_INTERVAL = 1440
MAX_DESIGNATIONS = 64
BITCOIN = 'bitcoin-confirmed-address'
GLEIF = 'gleif-parent-observations'
SANCTIONS = 'opensanctions-designations'

TARGET_HINTS = {
    BITCOIN: 'Use a Dataset labeled BTC followed by the exact mainnet address.',
    GLEIF: 'Use an Organization labeled LEI: followed by its verified LEI.',
    SANCTIONS: 'Use a Dataset imported from OpenSanctions company screening.',
}

ADAPTERS = {
    BITCOIN: 'bitcoin_address_snapshot',
    GLEIF: corporate_ownership.TRANSFORM_ID,
    SANCTIONS: corporate_compliance.SANCTIONS_HISTORY_ID,
}


def validate_target(kind: str, label: str) -> None:
    if kind == BITCOIN:
        blockchain_intelligence.btc_address(label)
    elif kind == GLEIF:
        corporate_ownership.input_lei(label)
    else:
        corporate_compliance.designation_candidate_id(label)


def provider_for(kind: str) -> str:
    return transform_hub.ADAPTERS[ADAPTERS[kind]].manifest.provider


def unavailable_reason(kind: str) -> str:
    _, _, reason = transform_hub.availability(transform_hub.ADAPTERS[ADAPTERS[kind]])
    if reason:
        return reason
    if kind == SANCTIONS and os.getenv('ATLAS_ALLOW_RECURRING_SANCTIONS_LOOKUPS', '0') != '1':
        return 'Recurring credit-using sanctions lookups are disabled'
    try:
        limit = provider_usage.configured_limits().get(provider_for(kind), 0)
    except HTTPException as exc:
        return exc.detail
    if limit <= 0:
        return 'Set a positive Atlas daily request limit for this provider'
    return ''


async def lookup(kind: str, label: str) -> tuple[dict, str]:
    # Total operation deadline, including adapters with multiple provider calls.
    async with asyncio.timeout(25):
        if kind == BITCOIN:
            return await blockchain_intelligence.bitcoin_confirmed_snapshot(label)
        if kind == GLEIF:
            lei = corporate_ownership.input_lei(label)
            result = await corporate_ownership.inspect(lei)
            if not result['metadata'].get('subjectVerified'):
                raise ValueError('No verified GLEIF source record returned')
            parents = {row['relation']: {
                'parent': row['externalId'],
                'recordId': row['sourceRecordId'],
                'sourceUrl': row['sourceUrl'],
                'details': row['notes'],
            } for row in result['findings']}
            return {**parents, 'coverage': result['notice']}, f'{intelligence_sources.GLEIF}/{lei}'
        result = await corporate_compliance.opensanctions_designation_history(label)
        # Dates and reported fields are stable. Retrieval timestamps are kept by
        # the monitor check, outside the fingerprint.
        observations = {row['externalId']: {'details': row['notes'], 'datasets': row['sourceDatasets']}
                        for row in result['findings']}
        ident = corporate_compliance.designation_candidate_id(label)
        return observations, f'https://www.opensanctions.org/entities/{ident}/'


def merge_designations(previous: dict | None, current: dict) -> dict:
    # The nested response is capped. A missing designation cannot establish
    # removal, so only alert on a new record or a change to its reported fields.
    merged = {**(previous or {}), **current}
    if len(merged) > MAX_DESIGNATIONS:
        raise ValueError('Designation observation limit reached')
    return merged
