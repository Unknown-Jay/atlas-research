"""Project-scoped visual investigation plans built only from reviewed Transform Hub adapters.

No arbitrary code, URLs, dynamic plugin loading or automatic graph mutations.
The bounded synchronous execution is v0.31.0's local-first initial implementation;
long-lived scheduled/background orchestration is intentionally deferred.
"""
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from . import transform_hub

MAX_STEPS = 4
MAX_CALLS = 8
MAX_INPUTS_PER_STEP = 2
MAX_FINDINGS = 48
MAX_FINDINGS_PER_CALL = 12
PROVIDER_TIMEOUT_SECONDS = 10
STEP_NAME = re.compile(r'^[a-z][a-z0-9_-]{0,23}$')


class StepInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(min_length=1, max_length=24)
    transformId: str = Field(min_length=1, max_length=60)
    source: str = Field(min_length=1, max_length=24)


class DefinitionInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=100)
    seedType: str = Field(min_length=1, max_length=40)
    steps: list[StepInput] = Field(min_length=1, max_length=MAX_STEPS)


class SaveDefinition(DefinitionInput):
    expectedVersion: int | None = Field(default=None, ge=1)


class ExecuteDefinition(BaseModel):
    model_config = ConfigDict(extra='forbid')
    nodeId: str = Field(min_length=1, max_length=100)
    projectVersion: int = Field(ge=1)


class PlanDefinition(DefinitionInput):
    model_config = ConfigDict(extra='forbid')


def validated_plan(definition: DefinitionInput, *, require_available: bool = False) -> dict:
    """Validate DAG, typed edges, and provider spend before touching external services."""
    seed_type = definition.seedType
    if seed_type not in transform_hub._ALLOWED_TYPES:
        raise HTTPException(422, 'Invalid starting entity type')
    name = definition.name.strip()
    if not name or any(ord(c) < 32 for c in name):
        raise HTTPException(422, 'Invalid workflow name')
    known = {'seed': (seed_type,)}
    steps = []
    for step in definition.steps:
        if step.id == 'seed' or not STEP_NAME.fullmatch(step.id) or step.id in known:
            raise HTTPException(422, 'Step identifiers must be distinct and contain lowercase letters, numbers, _ or -')
        adapter = transform_hub.ADAPTERS.get(step.transformId)
        if adapter is None:
            raise HTTPException(422, 'Unknown installed transform')
        if step.source not in known:
            raise HTTPException(422, 'A step must depend on the seed or a preceding step')
        manifest = adapter.manifest
        compatible = sorted(set(manifest.input_types).intersection(known[step.source]))
        if not compatible:
            raise HTTPException(422, f'Transform {step.transformId} cannot accept outputs from {step.source}')
        if manifest.cost == 'billable':
            raise HTTPException(422, 'Billable transforms are excluded from reusable workflows')
        enabled, configured, reason = transform_hub.availability(adapter)
        if require_available and reason:
            raise HTTPException(409, f'Transform {manifest.id} is unavailable: {reason}')
        known[step.id] = manifest.output_types
        steps.append({'id': step.id, 'transformId': step.transformId, 'source': step.source,
                      'inputTypes': compatible, 'outputTypes': list(manifest.output_types),
                      'cost': manifest.cost, 'available': enabled and configured and not reason,
                      'unavailableReason': reason, 'name': manifest.name})
    return {'name': name, 'seedType': seed_type, 'steps': steps,
            'limits': {'maxSteps': MAX_STEPS, 'maxProviderCalls': MAX_CALLS,
                       'maxInputsPerStep': MAX_INPUTS_PER_STEP, 'maxFindings': MAX_FINDINGS},
            'graphModified': False, 'reviewRequired': True}


def stored_definition(value: DefinitionInput) -> dict:
    return {'name': value.name.strip(), 'seedType': value.seedType,
            'steps': [s.model_dump() for s in value.steps]}


def preview_from_saved(data: dict) -> dict:
    return validated_plan(DefinitionInput(**data))


async def execute(data: dict, *, seed: dict, guard) -> dict:
    """Traverse an ordered DAG; each finding retains the originating subject.

    guard() must revalidate access, the project version and seed identity before
    and after *every* third-party call. If revoked, nothing is persisted.
    """
    plan = validated_plan(DefinitionInput(**data), require_available=True)
    if seed['type'] != plan['seedType']:
        raise HTTPException(422, 'Starting entity type does not match the workflow')
    results: dict[str, list[dict]] = {'seed': [{**seed, 'originStep': 'seed'}]}
    stages: list[dict] = []
    calls = 0
    total = 0
    for step in plan['steps']:
        candidates = [item for item in results[step['source']] if item['type'] in step['inputTypes']]
        # Deduplicate inputs in insertion order, retaining their original provenance.
        unique = list({(item['type'], item['label'].casefold(),
                        item.get('parentStep'), item.get('parentLabel'), item.get('externalId')): item
                       for item in reversed(candidates)}.values())
        unique.reverse()
        inputs = unique[:MAX_INPUTS_PER_STEP]
        findings = []
        failures = 0
        stage_status = 'inputs_truncated' if len(unique) > MAX_INPUTS_PER_STEP else 'completed'
        for item in inputs:
            if calls >= MAX_CALLS or total >= MAX_FINDINGS:
                stage_status = 'budget_exhausted'
                break
            guard()
            calls += 1
            try:
                response = await asyncio.wait_for(transform_hub.execute(step['transformId'],
                    item['type'], item['label'], project_id=seed['projectId'],
                    node_id=seed['id'], allow_paid=False, external_id=item.get('externalId', '')),
                    timeout=PROVIDER_TIMEOUT_SECONDS)
            except HTTPException as exc:
                if exc.status_code in (403, 409, 422):
                    raise  # Configuration/permission failures must not be silently skipped.
                failures += 1
                response = {'findings': []}
            except asyncio.TimeoutError:
                failures += 1
                response = {'findings': []}
            except Exception:
                failures += 1
                response = {'findings': []}
            guard()  # Discard remote response if access or graph changed in flight.
            for finding in response.get('findings', [])[:MAX_FINDINGS_PER_CALL]:
                if total >= MAX_FINDINGS:
                    stage_status = 'budget_exhausted'
                    break
                findings.append({**finding, 'originStep': step['id'],
                                 'parentStep': step['source'], 'parentType': item['type'],
                                 'parentLabel': item['label'],
                                 'parentNodeId': item['id'] if step['source'] == 'seed' else None})
                total += 1
        results[step['id']] = findings
        if not inputs:
            stage_status = 'skipped_no_matching_inputs'
        elif failures and stage_status == 'completed':
            stage_status = 'partial_provider_failure' if findings else 'provider_failed'
        stages.append({'id': step['id'], 'transformId': step['transformId'],
                       'source': step['source'], 'status': stage_status,
                       'inputCount': len(inputs), 'findingCount': len(findings),
                       'providerFailures': failures, 'findings': findings})
    guard()
    return {'stages': stages, 'providerCalls': calls, 'findingCount': total,
            'graphModified': False, 'reviewRequired': True,
            'notice': ('Only findings whose parent is the original saved entity can be '
                       'imported directly. Downstream findings retain their immediate '
                       'parent provenance and are not converted into direct seed links.'),
            'completedAt': datetime.now(timezone.utc).isoformat()}
