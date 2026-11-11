"""Atlas v0.35.5: evidence-bound conflict systems and alternative-scenario preview.

No provider calls, writes, automated prediction, invented probabilities, or assumption
promotion. Scenarios are analyst-supplied; only saved, project-scoped graph edges may
be cited as observations. Preview JSON can be exported; it is not a signed edition.
"""
from __future__ import annotations

from datetime import date
import hashlib
from ipaddress import ip_address
import json
import re
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import get_db
from .models import Project, Edge, Node

router = APIRouter(tags=['Conflict scenarios'])
MAX_EDGE_CHOICES = 250
MAX_REFERENCED_EDGES = 100
MAX_NODES = 2500
_ID = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,39}$')


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Driver(StrictModel):
    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=4, max_length=140)
    mechanism: str = Field(min_length=10, max_length=800)
    direction: Literal['increases', 'decreases', 'mixed', 'uncertain'] = 'uncertain'
    evidenceEdgeIds: list[str] = Field(default_factory=list, max_length=16)


class Indicator(StrictModel):
    title: str = Field(min_length=5, max_length=140)
    observableSignal: str = Field(min_length=8, max_length=350)
    expectedDirection: Literal['increase', 'decrease', 'change', 'unknown'] = 'unknown'
    evidenceEdgeIds: list[str] = Field(default_factory=list, max_length=12)


class Alternative(StrictModel):
    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=4, max_length=140)
    mechanism: str = Field(min_length=12, max_length=1000)
    supportingEdgeIds: list[str] = Field(default_factory=list, max_length=24)
    challengingEdgeIds: list[str] = Field(default_factory=list, max_length=24)
    indicators: list[Indicator] = Field(min_length=1, max_length=6)


class CausalLink(StrictModel):
    fromDriverId: str
    toDriverId: str
    direction: Literal['reinforces', 'counteracts', 'uncertain'] = 'uncertain'
    rationale: str = Field(min_length=10, max_length=500)
    evidenceEdgeIds: list[str] = Field(default_factory=list, max_length=12)


DOMAIN_LABELS = {
    'corporate': 'Corporate',
    'financial': 'Financial',
    'conflict': 'Conflict',
    'humanitarian': 'Humanitarian',
    'geopolitical': 'Geopolitical',
    'infrastructure': 'Infrastructure',
}


class EvidenceDomain(StrictModel):
    edgeId: str = Field(min_length=1, max_length=100)
    domain: Literal['corporate', 'financial', 'conflict', 'humanitarian', 'geopolitical', 'infrastructure']
    rationale: str = Field(min_length=10, max_length=500)
    effectiveFrom: date | None = None
    effectiveTo: date | None = None

    @model_validator(mode='after')
    def validate_dates(self):
        if self.effectiveFrom and self.effectiveTo and self.effectiveTo < self.effectiveFrom:
            raise ValueError('Effective end date precedes the start date')
        return self


class EvidenceLink(StrictModel):
    alternativeId: str = Field(min_length=1, max_length=40)
    fromEdgeId: str = Field(min_length=1, max_length=100)
    toEdgeId: str = Field(min_length=1, max_length=100)
    relationship: Literal['context', 'possible_influence', 'tension'] = 'context'
    rationale: str = Field(min_length=12, max_length=800)


class PreviewRequest(StrictModel):
    title: str = Field(min_length=5, max_length=140)
    scope: str = Field(min_length=5, max_length=400)
    horizon: str = Field(min_length=3, max_length=120)
    expectedProjectVersion: int = Field(ge=1)
    drivers: list[Driver] = Field(min_length=1, max_length=8)
    causalLinks: list[CausalLink] = Field(default_factory=list, max_length=16)
    alternatives: list[Alternative] = Field(min_length=2, max_length=5)

    evidenceDomains: list[EvidenceDomain] = Field(default_factory=list, max_length=100)
    evidenceLinks: list[EvidenceLink] = Field(default_factory=list, max_length=24)

    @model_validator(mode='after')
    def validate_structure(self):
        drivers = [d.id for d in self.drivers]
        alternatives = [a.id for a in self.alternatives]
        if any(not _ID.fullmatch(i) for i in drivers + alternatives):
            raise ValueError('Driver and alternative IDs must be simple identifiers')
        if len(set(drivers)) != len(drivers) or len(set(alternatives)) != len(alternatives):
            raise ValueError('Driver and alternative IDs must be distinct within their groups')
        for link in self.causalLinks:
            if link.fromDriverId not in drivers or link.toDriverId not in drivers:
                raise ValueError('Every causal link must reference a named driver')
            if link.fromDriverId == link.toDriverId:
                raise ValueError('Self-referential causal links are not supported; use two drivers')
        for alt in self.alternatives:
            if set(alt.supportingEdgeIds) & set(alt.challengingEdgeIds):
                raise ValueError('A saved edge cannot be both supporting and challenging the same alternative')
        domains = {item.edgeId: item.domain for item in self.evidenceDomains}
        if len(domains) != len(self.evidenceDomains):
            raise ValueError('Assign each saved assertion to one research domain')
        seen = set()
        for link in self.evidenceLinks:
            if link.alternativeId not in alternatives:
                raise ValueError('Evidence links must refer to a named alternative')
            if (link.fromEdgeId == link.toEdgeId or link.fromEdgeId not in domains
                    or link.toEdgeId not in domains or domains[link.fromEdgeId] == domains[link.toEdgeId]):
                raise ValueError('Evidence links require two distinct assertions assigned to different domains')
            key = (link.alternativeId, link.fromEdgeId, link.toEdgeId, link.relationship)
            if key in seen:
                raise ValueError('Duplicate evidence link')
            seen.add(key)
        references = referenced_ids(self)
        if len(references) > MAX_REFERENCED_EDGES:
            raise ValueError('Too many saved evidence references in one preview')
        return self


def referenced_ids(plan: PreviewRequest) -> set[str]:
    values = {item.edgeId for item in plan.evidenceDomains}
    for link in plan.evidenceLinks:
        values.update((link.fromEdgeId, link.toEdgeId))
    for driver in plan.drivers:
        values.update(driver.evidenceEdgeIds)
    for link in plan.causalLinks:
        values.update(link.evidenceEdgeIds)
    for alt in plan.alternatives:
        values.update(alt.supportingEdgeIds)
        values.update(alt.challengingEdgeIds)
        for indicator in alt.indicators:
            values.update(indicator.evidenceEdgeIds)
    if any(not isinstance(i, str) or not i or len(i) > 100 for i in values):
        raise ValueError('Invalid saved graph evidence ID')
    return values


def safe_source_url(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 1000 or any(ord(ch) < 32 for ch in value):
        return ''
    try:
        u = urlsplit(value)
        if u.scheme.lower() != 'https' or not u.hostname or u.username or u.password:
            return ''
        host = u.hostname.lower()
        if '.' not in host or host in {'localhost', 'localdomain'} or host.endswith(('.local', '.internal', '.localhost')):
            return ''
        try:
            addr = ip_address(host)
            if not addr.is_global or addr.is_multicast:
                return ''
        except ValueError:
            pass
        return urlunsplit(('https', u.netloc, u.path or '/', u.query, ''))[:1000]
    except ValueError:
        return ''


def _clean(value: object, limit: int) -> str:
    return ' '.join(str(value or '').split())[:limit]


def evidence_view(edge: Edge, nodes: dict) -> dict:
    source = nodes.get(edge.source)
    target = nodes.get(edge.target)
    return {
        'edgeId': edge.id,
        'relationship': _clean(edge.label, 130),
        'sourceNode': {'id': edge.source, 'label': _clean(source.label, 130) if source else ''},
        'targetNode': {'id': edge.target, 'label': _clean(target.label, 130) if target else ''},
        'provider': _clean(edge.provider, 60),
        'citation': _clean(edge.citation, 500),
        'sourceUrl': safe_source_url(edge.url),
        'observedAt': _clean(edge.observed_at, 40),
        'confidence': _clean(edge.confidence, 20),
        'hasReference': bool(safe_source_url(edge.url) or _clean(edge.citation, 500)),
    }


def evaluate(project_id: str, project_version: int, plan: PreviewRequest, edges: dict, nodes: dict) -> dict:
    """Pure deterministic preview; each inferred relationship remains analyst-authored."""
    if plan.expectedProjectVersion != project_version:
        raise HTTPException(409, 'Investigation revision changed; refresh scenario evidence')
    ids = referenced_ids(plan)
    missing = sorted(ids - set(edges))
    if missing:
        raise HTTPException(422, 'Scenario references unavailable graph evidence; refresh the investigation')
    sources = {edge_id: evidence_view(edges[edge_id], nodes) for edge_id in sorted(ids)}
    domains = {item.edgeId: item for item in plan.evidenceDomains}
    for edge_id, assignment in domains.items():
        sources[edge_id]['analystDomain'] = assignment.model_dump(mode='json', exclude={'edgeId'})
    evidence_links = [
        {'alternativeId': link.alternativeId, 'relationship': link.relationship,
         'rationale': link.rationale, 'assessment': 'analyst_hypothesis',
         'fromEvidence': sources[link.fromEdgeId], 'toEvidence': sources[link.toEdgeId]}
        for link in plan.evidenceLinks
    ]
    notices = []
    if evidence_links:
        notices.append('Cross-domain links are analyst hypotheses. Source counts and domain coverage do not establish independence or confidence.')
        undated = sum(not item.effectiveFrom and not item.effectiveTo for item in plan.evidenceDomains)
        if undated:
            notices.append(f'{undated} domain assignment(s) have no analyst-specified effective dates; observation time is separate.')
    if not ids:
        notices.append('No saved graph assertions cited; all alternatives are unsupported analyst hypotheses')
    no_source = [i for i, row in sources.items() if not row['hasReference']]
    if no_source:
        notices.append(f'{len(no_source)} cited saved assertion(s) lack a usable source URL or citation')
    uncertain = [i for i, row in sources.items() if row['confidence'].casefold() in ('unverified','', 'unknown')]
    if uncertain:
        notices.append(f'{len(uncertain)} cited assertion(s) have unverified or unstated confidence')
    for alt in plan.alternatives:
        if not alt.supportingEdgeIds:
            notices.append(f'{alt.title}: no supporting saved evidence assigned')
        if not alt.challengingEdgeIds:
            notices.append(f'{alt.title}: no challenging saved evidence assigned')
    used_as_support = set(i for alt in plan.alternatives for i in alt.supportingEdgeIds)
    used_as_challenge = set(i for alt in plan.alternatives for i in alt.challengingEdgeIds)
    if used_as_support & used_as_challenge:
        notices.append('Some assertions support one alternative and challenge another; review context and dates')
    alternatives = []
    for alt in plan.alternatives:
        supporting = [sources[i] for i in alt.supportingEdgeIds]
        challenging = [sources[i] for i in alt.challengingEdgeIds]
        alternatives.append({
            'id': alt.id, 'title': alt.title, 'mechanism': alt.mechanism,
            'supportingEvidence': supporting,
            'challengingEvidence': challenging,
            'indicators': [
                {'title': i.title, 'observableSignal': i.observableSignal,
                 'expectedDirection': i.expectedDirection,
                 'evidence': [sources[eid] for eid in i.evidenceEdgeIds],
                 'status': 'not_evaluated'} for i in alt.indicators
            ],
            'assessment': 'analyst_review_required',
            'crossDomainLinks': [link for link in evidence_links if link['alternativeId'] == alt.id],
            'domainCoverage': {
                name: {
                    'supporting': len(set(alt.supportingEdgeIds) & {eid for eid, item in domains.items() if item.domain == name}),
                    'challenging': len(set(alt.challengingEdgeIds) & {eid for eid, item in domains.items() if item.domain == name}),
                } for name in DOMAIN_LABELS
            },
            'coverage': {'supporting': len(supporting), 'challenging': len(challenging),
                         'citedWithSource': sum(e['hasReference'] for e in supporting + challenging)},
        })
    plan_dict = plan.model_dump(mode='json')
    canonical = {'projectId': project_id, 'projectVersion': project_version,
                 'plan': plan_dict, 'evidence': sources}
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(',', ':'),
                                       ensure_ascii=False).encode('utf-8')).hexdigest()
    return {
        'version': 1, 'projectId': project_id, 'projectVersion': project_version,
        'title': plan.title, 'scope': plan.scope, 'horizon': plan.horizon,
        'drivers': [dict(id=d.id, title=d.title, mechanism=d.mechanism,
                         direction=d.direction, evidence=[sources[i] for i in d.evidenceEdgeIds])
                    for d in plan.drivers],
        'causalLinks': [dict(fromDriverId=c.fromDriverId, toDriverId=c.toDriverId,
                            direction=c.direction, rationale=c.rationale,
                            evidence=[sources[i] for i in c.evidenceEdgeIds])
                        for c in plan.causalLinks],
        'alternatives': alternatives, 'evidence': sources, 'crossDomainLinks': evidence_links,
        'summary': {'alternativeCount': len(plan.alternatives), 'driverCount': len(plan.drivers),
                    'indicatorCount': sum(len(a.indicators) for a in plan.alternatives),
                    'distinctSavedAssertions': len(ids), 'missingSources': len(no_source),
                    'unverifiedAssertions': len(uncertain),
                    'assignedDomains': len({item.domain for item in domains.values()}),
                    'crossDomainLinks': len(evidence_links)},
        'notices': notices,
        'previewSha256': digest,
        'export': {'plan': plan_dict},
        'methodology': (
            'Analyst-authored, read-only scenario planning based on explicitly selected SAVED '
            'graph relationship assertions. Links, mechanisms, drivers and signposts are '
            'hypotheses, not established causal findings. Provider reports may share upstream '
            'sources; citation counts are not confidence scores. Indicators are NOT monitored '
            'or automatically evaluated. No predictions, probabilities, provider calls, '
            'graph writes, persistent scenario editions or verified conclusions occur. '
            'The SHA-256 identifies preview content, not approval or authenticity.'
        ),
    }


@router.get('/api/projects/{project_id}/scenarios/evidence')
def scenario_evidence(project_id: str, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, 'Investigation not found')
    edges = db.scalars(select(Edge).where(Edge.project_id == project_id)
                       .order_by(Edge.ordinal, Edge.id).limit(MAX_EDGE_CHOICES + 1)).all()
    nodes = db.scalars(select(Node).where(Node.project_id == project_id)
                       .order_by(Node.ordinal, Node.id).limit(MAX_NODES)).all()
    dictionary = {node.id: node for node in nodes}
    return {'projectId': project.id, 'projectVersion': project.version,
            'edges': [evidence_view(edge, dictionary) for edge in edges[:MAX_EDGE_CHOICES]],
            'truncated': len(edges) > MAX_EDGE_CHOICES, 'researchDomains': DOMAIN_LABELS,
            'notice': 'Read-only saved investigation assertions. Select specific edge IDs for competing hypotheses.'}


@router.post('/api/projects/{project_id}/scenarios/preview')
def scenario_preview(project_id: str, plan: PreviewRequest, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, 'Investigation not found')
    if project.version != plan.expectedProjectVersion:
        raise HTTPException(409, 'Investigation revision changed; refresh scenario evidence')
    ids = referenced_ids(plan)
    rows = db.scalars(select(Edge).where(Edge.project_id == project_id, Edge.id.in_(sorted(ids)))).all() if ids else []
    relevant = {e.id: e for e in rows}
    if len(relevant) != len(ids):
        raise HTTPException(422, 'Scenario references unavailable graph evidence; refresh the investigation')
    node_ids = {id for edge in rows for id in (edge.source, edge.target)}
    nodes = db.scalars(select(Node).where(Node.project_id == project_id, Node.id.in_(sorted(node_ids)))).all() if node_ids else []
    # The revision must be stable across reads. This cannot protect against an
    # update committed immediately after the response, hence the revision stamp.
    final_version = db.get(Project, project_id).version
    db.expire(project, ['version'])
    if db.get(Project, project_id).version != plan.expectedProjectVersion:
        raise HTTPException(409, 'Investigation revision changed; rerun preview')
    return evaluate(project_id, final_version, plan, relevant, {n.id: n for n in nodes})
