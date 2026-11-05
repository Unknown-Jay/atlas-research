"""Atlas v0.26: read-only, project-scoped investigation workbench.

All identity matches are *candidates*, never automatic merges.  Bulk external
lookups are explicitly requested, limited, and returned for analyst review.
No graph or case records are written by this module.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
import ipaddress
import re
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

from . import intelligence_sources

MAX_SEARCH = 35
MAX_PAIRS = 40
MAX_BATCH = 4
SUPPORTED_BATCH = {'ripestat': {'IP Address', 'Dataset'},
                   'gleif': {'Organization'},
                   'bluesky': {'Username'},
                   'mastodon': {'Username'}}


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=130)
    entityType: str | None = Field(default=None, max_length=40)


class BulkInput(BaseModel):
    entityId: str = Field(min_length=1, max_length=100)
    provider: Literal['ripestat', 'gleif', 'bluesky', 'mastodon']


class BatchRequest(BaseModel):
    projectVersion: int = Field(ge=1)
    requests: list[BulkInput] = Field(min_length=1, max_length=MAX_BATCH)

    @model_validator(mode='after')
    def unique_requests(self):
        pairs = [(r.entityId, r.provider) for r in self.requests]
        if len(set(pairs)) != len(pairs):
            raise ValueError('Duplicate entity/provider requests')
        return self


def _norm(node):
    """Only explicit, type-specific normalization; never infer a person's identity."""
    raw = (node.label or '').strip()
    typ = node.type
    if typ == 'Domain':
        return raw.casefold().rstrip('.')
    if typ == 'IP Address':
        try:
            return str(ipaddress.ip_address(raw))
        except ValueError:
            return None
    if typ == 'Email':
        local, separator, domain = raw.partition('@')
        return local + separator + domain.casefold() if separator and local and domain else None
    if typ == 'Phone':
        return raw if re.fullmatch(r'\+[1-9][0-9]{6,14}', raw) else None
    if typ in {'Username', 'Organization', 'Person', 'Website', 'Dataset'}:
        return ' '.join(raw.casefold().split())
    return None


def _preview(n):
    return {'id': n.id, 'type': n.type, 'label': n.label,
            'externalId': (n.external_id or '')[:80],
            'citation': (n.citation or '')[:200], 'url': (n.url or '')[:500]}


def search(project, sources, query, entity_type=None):
    query = query.strip().casefold()
    if len(query) < 2:
        raise HTTPException(422, 'Search requires at least two characters')
    nodes = []
    for n in sorted(project.nodes, key=lambda n: (n.type, n.label.casefold(), n.id)):
        if entity_type and entity_type != 'All' and n.type != entity_type:
            continue
        parts = (n.label, n.description, n.citation, n.url, n.external_id)
        if any(query in str(p or '').casefold() for p in parts):
            nodes.append(_preview(n))
    edges = []
    for e in sorted(project.edges, key=lambda e: e.id):
        if any(query in str(p or '').casefold() for p in (e.label, e.citation, e.provider, e.notes, e.url)):
            edges.append({'id': e.id, 'source': e.source, 'target': e.target,
                          'label': e.label, 'confidence': e.confidence,
                          'citation': (e.citation or '')[:200]})
    refs = []
    for s in sorted(sources, key=lambda s: s.id):
        if any(query in str(p or '').casefold() for p in (s.title, s.notes, s.citation, s.url)):
            refs.append({'id': s.id, 'title': s.title, 'citation': s.citation, 'url': s.url})
    return {'projectId': project.id, 'version': project.version, 'query': query,
            'totals': {'entities': len(nodes), 'relationships': len(edges), 'sources': len(refs)},
            'entities': nodes[:MAX_SEARCH], 'relationships': edges[:MAX_SEARCH],
            'sources': refs[:MAX_SEARCH],
            'truncated': max(len(nodes), len(edges), len(refs)) > MAX_SEARCH,
            'notice': 'Local investigation search only. Results reflect saved records; a mention is not an identity or attribution claim.'}


def resolution(project):
    """Candidate pairs for human review. No merges or inferred person equivalence."""
    nodes = sorted(project.nodes, key=lambda n: n.id)
    ext_groups = defaultdict(list)
    label_groups = defaultdict(list)
    for n in nodes:
        if n.external_id:
            ext_groups[(n.type, n.external_id.strip())].append(n)
        canonical = _norm(n)
        if canonical:
            label_groups[(n.type, canonical)].append(n)
    seen = set()
    candidates = []

    def add(a, b, rule, strength, explanation):
        key = (min(a.id,b.id), max(a.id,b.id))
        if key in seen or len(candidates) >= MAX_PAIRS:
            return
        seen.add(key)
        candidates.append({'left': _preview(a), 'right': _preview(b),
                           'rule': rule, 'strength': strength, 'reviewStatus': 'candidate_only',
                           'explanation': explanation})

    for group in ext_groups.values():
        for i, a in enumerate(group[:16]):
            for b in group[i+1:16]:
                add(a,b,'shared_external_id','stable_identifier',
                    'Same type and exact external record ID. Confirm provider scope before treating them as one record; this does not identify a real-world operator.')
    for (typ, _), group in label_groups.items():
        for i, a in enumerate(group[:16]):
            for b in group[i+1:16]:
                strength = 'exact_value' if typ in {'Domain', 'IP Address', 'Phone', 'Email'} else 'name_only'
                add(a,b,'same_normalized_value',strength,
                    'Matching typed value or name. Even identical names/handles do not independently establish shared identity or ownership.')
    # Conservative organization name leads only; never pair persons by fuzzy name.
    orgs = [n for n in nodes if n.type == 'Organization' and len(n.label) >= 9][:150]
    for i, a in enumerate(orgs):
        for b in orgs[i+1:]:
            if len(candidates) >= MAX_PAIRS:
                break
            left, right = _norm(a), _norm(b)
            if not left or not right or left == right or abs(len(left)-len(right)) > 5:
                continue
            if SequenceMatcher(None, left, right).ratio() >= .94:
                add(a,b,'similar_organization_name','name_only',
                    'High textual similarity; verify official registration numbers and jurisdiction. Not a verified match.')
    order = {'stable_identifier':0,'exact_value':1,'name_only':2}
    candidates.sort(key=lambda c: (order[c['strength']], c['left']['id'], c['right']['id']))
    return {'projectId':project.id, 'version':project.version, 'candidates':candidates,
            'truncated':len(candidates)>=MAX_PAIRS,
            'notice':'Never automatically merge people, organizations or accounts. Candidate scores are not probabilities and require independent evidence.'}


def evidence_audit(project):
    rows = []
    counts = Counter()
    for e in sorted(project.edges, key=lambda e: e.id):
        reasons = []
        has_ref = bool((e.citation or '').strip() or (e.url or '').strip())
        if not has_ref: reasons.append('no_citation_or_url')
        if e.confidence == 'Documented' and not has_ref: reasons.append('documented_without_source')
        if not (e.observed_at or '').strip(): reasons.append('no_observation_timestamp')
        if not (e.provider or '').strip(): reasons.append('no_provider')
        if e.source == e.target: reasons.append('self_reference')
        for reason in reasons: counts[reason] += 1
        if reasons:
            rows.append({'id':e.id, 'label':e.label, 'source':e.source, 'target':e.target,
                         'confidence':e.confidence, 'reasons':reasons,
                         'citation':e.citation or '', 'url':e.url or ''})
    return {'projectId':project.id, 'version':project.version,
            'summary':{'relationships':len(project.edges), 'flaggedRelationships':len(rows),
                       'sourceBackedRelationships':sum(bool((e.citation or '').strip() or (e.url or '').strip()) for e in project.edges),
                       'counts':dict(counts)},
            'flags':rows[:100], 'truncated':len(rows)>100,
            'methodology':'Metadata completeness checks, NOT verification that cited claims are true. A Documented label without a source is flagged. Publication date and event date must be assessed separately.'}


def validate_batch(project, payload:BatchRequest):
    if payload.projectVersion != project.version:
        raise HTTPException(409, 'Investigation changed: reload before running bulk enrichment')
    lookup = {n.id: n for n in project.nodes}
    validated = []
    for item in payload.requests:
        n = lookup.get(item.entityId)
        if n is None:
            raise HTTPException(404, 'One selected entity no longer exists in this investigation')
        if n.type not in SUPPORTED_BATCH[item.provider]:
            raise HTTPException(422, f'{item.provider} is not compatible with {n.type}')
        if item.provider == 'ripestat' and n.type == 'Dataset' and not re.fullmatch(r'AS\d+', n.label, re.I):
            raise HTTPException(422, 'RIPEstat dataset enrichment requires an ASN identifier')
        # Validation occurs for EVERY request before any external service is contacted.
        value = intelligence_sources.checked_input(item.provider, n.label)
        validated.append((item, n, value))
    return validated


async def batch_preview(project, payload: BatchRequest):
    validated = validate_batch(project, payload)
    outcomes = []
    for item, node, value in validated:
        try:
            reply = await intelligence_sources.inspect(item.provider, value)
            outcomes.append({'entityId':node.id, 'entityLabel':node.label,
                             'provider':item.provider, 'status':reply.get('status', 'found'),
                             'findings':reply.get('findings', [])[:35],
                             'notice':reply.get('notice', ''), 'error':None})
        except HTTPException as err:
            outcomes.append({'entityId':node.id, 'entityLabel':node.label,
                             'provider':item.provider, 'status':'error', 'findings':[],
                             'notice':'No data imported.', 'error':str(err.detail)[:220]})
        except Exception:
            # Do not leak credentials/provider headers or query logs.
            outcomes.append({'entityId':node.id, 'entityLabel':node.label,
                             'provider':item.provider, 'status':'error', 'findings':[],
                             'notice':'No data imported.', 'error':'Public provider request failed'})
    return {'projectId':project.id, 'version':project.version, 'results':outcomes,
            'totalFindings':sum(len(r['findings']) for r in outcomes),
            'notice':'Read-only batch preview (maximum four lookups). Existing public providers only; no paid API requests. Review each source separately before graph import.'}
