"""Strict v0.29.1 hand-off contract for a future opt-in model integration.

No transport or provider implementation is registered in this release. The
existing /assistant endpoint remains separate and unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Protocol

MAX_CONTEXT_BYTES = 18000
TAG = re.compile(r'\[(R\d+)\]')


@dataclass(frozen=True)
class AnalysisEnvelope:
    project_id: str
    project_version: int
    content: str
    permitted_refs: tuple[str, ...]


class AnalysisProvider(Protocol):
    """Future providers must be explicitly invoked by a separate consent flow."""

    async def generate(self, envelope: AnalysisEnvelope) -> str: ...


def prepare_envelope(analysis: dict) -> AnalysisEnvelope:
    """Minimize context: no descriptions, notes, secrets or whole graph export."""
    if analysis.get('mode') != 'deterministic' or analysis.get('modelUsed') is not False:
        raise ValueError('Only the reviewed deterministic analysis may be prepared')
    allowed = tuple(item['ref'] for item in analysis['references'])
    context = {
        'disclaimer': 'Saved observations, not established facts. Source tags refer to Atlas graph records.',
        'overview': analysis['overview'],
        'findings': [{'id': f['id'], 'statement': f['statement'],
                      'evidenceRefs': f['evidenceRefs']} for f in analysis['findings']],
        'questions': [{'id': q['id'], 'question': q['question'],
                       'evidenceRefs': q['evidenceRefs']} for q in analysis['researchQuestions']],
        'references': [{'ref': r['ref'], 'edgeId': r['edgeId'],
                        'citation': r['citation'], 'url': r['url']}
                       for r in analysis['references']],
    }
    payload = json.dumps(context, ensure_ascii=False, separators=(',', ':'))
    if len(payload.encode('utf-8')) > MAX_CONTEXT_BYTES:
        raise ValueError('Analysis exceeds future model context limit; reduce selected evidence')
    return AnalysisEnvelope(analysis['projectId'], analysis['version'], payload, allowed)


def validate_model_citations(text: str, envelope: AnalysisEnvelope) -> bool:
    """Fail closed on invented [R...] references. Not a factuality validator."""
    if len(text) > 12000:
        return False
    return all(tag in envelope.permitted_refs for tag in TAG.findall(text))
