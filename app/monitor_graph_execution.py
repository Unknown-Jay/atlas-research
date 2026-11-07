"""Explicit, revision-safe execution of independently approved monitoring evidence.

An execution adds a source-linked Document node and a *reference* edge. It does
not infer an ownership, identity or other substantive relationship. Reversal is
conservative and only available while the exact generated artifacts and graph
revision are unchanged. No HTTP fetching and no automatic execution on approval.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, select, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base
from app.models import (AuditEvent, CaseCollection, CaseSource, Edge, Node,
                        Project, ResearchMonitor, TemporalObservation)
from app.monitor_evidence import MonitorEvidenceCitation
from app import monitor_verification as verification


class MonitorGraphExecution(Base):
    """One durable execution journal per approved proposal (including reversals)."""
    __tablename__ = 'monitor_graph_executions'
    __table_args__ = (
        UniqueConstraint('proposal_id', name='uq_monitor_graph_execution_proposal'),
        Index('ix_monitor_graph_exec_case_created', 'project_id', 'created_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    proposal_id: Mapped[str] = mapped_column(ForeignKey('monitor_graph_promotion_proposals.id', ondelete='CASCADE'), nullable=False)
    verification_id: Mapped[str] = mapped_column(String(36), nullable=False)
    citation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    target_entity_id: Mapped[str] = mapped_column(String(100), nullable=False)
    evidence_node_id: Mapped[str] = mapped_column(String(100), nullable=False)
    reference_edge_id: Mapped[str] = mapped_column(String(100), nullable=False)
    artifacts_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    graph_version_before: Mapped[int] = mapped_column(Integer, nullable=False)
    graph_version_after: Mapped[int] = mapped_column(Integer, nullable=False)
    executed_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    undone_by: Mapped[str] = mapped_column(String(36), nullable=False, default='')
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    undo_reason: Mapped[str] = mapped_column(String(1000), nullable=False, default='')
    undo_graph_version: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ExecuteRequest(BaseModel):
    expectedProjectVersion: int = Field(ge=1)
    confirmed: bool


class UndoRequest(BaseModel):
    expectedProjectVersion: int = Field(ge=1)
    confirmed: bool
    reason: str = Field(min_length=20, max_length=1000)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_actor(actor: str) -> None:
    if not actor or actor == 'legacy':
        raise HTTPException(403, 'Individual authenticated editor required for graph execution')


def _proposal(db: Session, project_id: str, proposal_id: str) -> verification.MonitorGraphPromotionProposal:
    proposal = db.scalar(select(verification.MonitorGraphPromotionProposal).where(
        verification.MonitorGraphPromotionProposal.project_id == project_id,
        verification.MonitorGraphPromotionProposal.id == proposal_id))
    if proposal is None:
        raise HTTPException(404, 'Promotion proposal not found')
    return proposal


def _execution(db: Session, proposal_id: str) -> MonitorGraphExecution | None:
    return db.scalar(select(MonitorGraphExecution).where(MonitorGraphExecution.proposal_id == proposal_id))


def _project(db: Session, project_id: str, *, lock: bool = False) -> Project:
    statement = select(Project).where(Project.id == project_id)
    project = db.scalar(statement.with_for_update() if lock else statement)
    if project is None:
        raise HTTPException(404, 'Investigation not found')
    return project


def _assert_current(db: Session, project_id: str, proposal: verification.MonitorGraphPromotionProposal) -> tuple[MonitorEvidenceCitation, verification.MonitorEvidenceVerification, Node]:
    if proposal.status != 'approved' or not proposal.reviewed_by or proposal.reviewed_by == proposal.requested_by:
        raise HTTPException(409, 'An independent approved proposal is required')
    citation = verification._citation(db, project_id, proposal.citation_id)
    verification._ensure_digest(citation)
    latest = verification._latest(db, citation.id)
    if (latest is None or latest.id != proposal.verification_id or
            latest.assessment != 'corroborated' or latest.citation_sha256 != citation.snapshot_sha256):
        raise HTTPException(409, 'Evidence verification has changed; promotion is stale')
    target = db.get(Node, (project_id, proposal.target_entity_id))
    if target is None:
        raise HTTPException(409, 'Approved target entity is no longer present in this investigation')
    return citation, latest, target


def _identifiers(proposal_id: str) -> tuple[str, str]:
    return 'evidence-' + proposal_id, 'evidence-link-' + proposal_id


def _artifacts(proposal: verification.MonitorGraphPromotionProposal,
               citation: MonitorEvidenceCitation,
               independent: verification.MonitorEvidenceVerification,
               target: Node) -> tuple[dict, dict]:
    node_id, edge_id = _identifiers(proposal.id)
    snapshot = citation.snapshot or {}
    source_url = str(snapshot.get('sourceUrl') or '')
    checked = str(snapshot.get('checkedAt') or '')[:40]
    heading = str(snapshot.get('alertTitle') or 'Monitored source change').replace('\n', ' ').strip()
    label = ('Evidence: ' + heading)[:130]
    citation_text = f'Atlas citation {citation.id}; verification {independent.id}; proposal {proposal.id}'
    description = ('Analyst-approved source reference; NOT an independently established graph fact.\n'
                   f'Proposed assertion: {proposal.proposed_assertion}\n'
                   f'Original citation: {citation.id}\n'
                   f'Citation SHA-256: {citation.snapshot_sha256}\n'
                   f'Independent assessment: {independent.independent_source_url}\n'
                   f'Assessment note: {independent.note}')
    node = {
        'project_id': proposal.project_id, 'id': node_id, 'type': 'Document',
        'label': label, 'x': max(-50000, min(50000, target.x + 140)),
        'y': max(-50000, min(50000, target.y + 90)),
        'description': description[:4000], 'citation': citation_text[:600],
        'url': source_url[:1000], 'external_id': '',
    }
    edge = {
        'project_id': proposal.project_id, 'id': edge_id, 'source': target.id,
        'target': node_id, 'label': 'Evidence reference', 'confidence': 'Unverified',
        'citation': citation_text[:600], 'url': source_url[:1000],
        'notes': ('Reference to independently assessed monitoring evidence. '
                  'This edge does not establish the proposed assertion as a fact. '
                  f'Proposal: {proposal.id}; snapshot SHA-256: {citation.snapshot_sha256}'),
        'provider': 'atlas-monitoring', 'observed_at': checked,
    }
    return node, edge


def _fingerprint(node: dict, edge: dict) -> str:
    payload = json.dumps([node, edge], sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), default=str)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _db_artifacts(node: Node, edge: Edge) -> tuple[dict, dict]:
    return (
        {key: getattr(node, key) for key in ('project_id', 'id', 'type', 'label', 'x', 'y',
                                              'description', 'citation', 'url', 'external_id')},
        {key: getattr(edge, key) for key in ('project_id', 'id', 'source', 'target', 'label',
                                              'confidence', 'citation', 'url', 'notes', 'provider', 'observed_at')},
    )


def execution_dict(event: MonitorGraphExecution) -> dict:
    return {'id': event.id, 'proposalId': event.proposal_id, 'status': event.status,
            'targetEntityId': event.target_entity_id,
            'evidenceNodeId': event.evidence_node_id, 'referenceEdgeId': event.reference_edge_id,
            'graphVersionBefore': event.graph_version_before,
            'graphVersionAfter': event.graph_version_after,
            'executedBy': event.executed_by, 'createdAt': event.created_at.isoformat(),
            'undoneAt': event.undone_at.isoformat() if event.undone_at else None,
            'undoneBy': event.undone_by,
            'undoGraphVersion': event.undo_graph_version}


def preview(db: Session, project_id: str, proposal_id: str) -> dict:
    proposal = _proposal(db, project_id, proposal_id)
    project = _project(db, project_id)
    event = _execution(db, proposal_id)
    if event is not None:
        return {'projectVersion': project.version, 'eligible': False,
                'reason': 'Execution previously recorded', 'execution': execution_dict(event)}
    citation, latest, target = _assert_current(db, project_id, proposal)
    node, edge = _artifacts(proposal, citation, latest, target)
    if db.get(Node, (project_id, node['id'])) or db.get(Edge, (project_id, edge['id'])):
        raise HTTPException(409, 'Generated graph identifiers are already in use')
    nodes = db.scalar(select(func.count()).select_from(Node).where(Node.project_id == project_id)) or 0
    edges = db.scalar(select(func.count()).select_from(Edge).where(Edge.project_id == project_id)) or 0
    if nodes >= 2000 or edges >= 8000:
        raise HTTPException(409, 'Investigation graph is at its entity or relationship limit')
    return {'projectVersion': project.version, 'eligible': True,
            'graphWritePerformed': False, 'targetEntityId': target.id,
            'evidenceNode': {'id': node['id'], 'type': node['type'], 'label': node['label'],
                             'description': node['description'], 'url': node['url']},
            'referenceEdge': {'id': edge['id'], 'source': edge['source'], 'target': edge['target'],
                              'label': edge['label'], 'confidence': edge['confidence']},
            'citationId': citation.id, 'verificationId': latest.id,
            'snapshotSha256': citation.snapshot_sha256,
            'notice': 'A Document reference and an Unverified evidence edge only; no factual assertion inferred.'}


def _claim_version(db: Session, project_id: str, expected: int) -> int:
    result = db.execute(update(Project).where(Project.id == project_id, Project.version == expected)
        .values(version=expected + 1, updated_at=_now()).execution_options(synchronize_session='fetch'))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Graph revision changed; reload before executing')
    return expected + 1


def execute(db: Session, project_id: str, proposal_id: str,
            data: ExecuteRequest, actor: str) -> dict:
    _require_actor(actor)
    if not data.confirmed:
        raise HTTPException(422, 'Explicit execution confirmation is required')
    project = _project(db, project_id, lock=True)
    proposal = _proposal(db, project_id, proposal_id)
    existing = _execution(db, proposal_id)
    if existing is not None:
        if existing.status == 'executed':
            return execution_dict(existing)  # idempotent retry; no second write
        raise HTTPException(409, 'This proposal was already executed and reversed')
    if project.version != data.expectedProjectVersion:
        raise HTTPException(409, 'Graph revision changed; refresh the preview')
    citation, latest, target = _assert_current(db, project_id, proposal)
    node, edge = _artifacts(proposal, citation, latest, target)
    if db.get(Node, (project_id, node['id'])) or db.get(Edge, (project_id, edge['id'])):
        raise HTTPException(409, 'Generated graph identifiers are already in use')
    node_count = db.scalar(select(func.count()).select_from(Node).where(Node.project_id == project_id)) or 0
    edge_count = db.scalar(select(func.count()).select_from(Edge).where(Edge.project_id == project_id)) or 0
    if node_count >= 2000 or edge_count >= 8000:
        raise HTTPException(409, 'Investigation graph is at its entity or relationship limit')
    last_node = db.scalar(select(func.max(Node.ordinal)).where(Node.project_id == project_id))
    last_edge = db.scalar(select(func.max(Edge.ordinal)).where(Edge.project_id == project_id))
    next_node = (last_node + 1) if last_node is not None else 0
    next_edge = (last_edge + 1) if last_edge is not None else 0
    fingerprint = _fingerprint(node, edge)
    next_version = _claim_version(db, project_id, data.expectedProjectVersion)
    db.add(Node(**node, ordinal=next_node))
    db.add(Edge(**edge, ordinal=next_edge))
    event = MonitorGraphExecution(
        id=uuid.uuid4().hex, project_id=project_id, proposal_id=proposal.id,
        verification_id=latest.id, citation_id=citation.id, target_entity_id=target.id,
        evidence_node_id=node['id'], reference_edge_id=edge['id'],
        artifacts_sha256=fingerprint, status='executed',
        graph_version_before=data.expectedProjectVersion, graph_version_after=next_version,
        executed_by=actor, created_at=_now(), undone_by='', undone_at=None,
        undo_reason='', undo_graph_version=None)
    db.add(event)
    db.add(AuditEvent(operation='monitor_graph_executed', project_id=project_id, details=event.id))
    db.commit()
    return execution_dict(event)


def undo(db: Session, project_id: str, proposal_id: str,
         data: UndoRequest, actor: str) -> dict:
    _require_actor(actor)
    if not data.confirmed:
        raise HTTPException(422, 'Explicit reversal confirmation is required')
    if len(data.reason.strip()) < 20:
        raise HTTPException(422, 'Provide a detailed reversal reason')
    project = _project(db, project_id, lock=True)
    _proposal(db, project_id, proposal_id)
    event = _execution(db, proposal_id)
    if event is None:
        raise HTTPException(404, 'No graph execution found for this proposal')
    if event.status != 'executed':
        raise HTTPException(409, 'Graph execution has already been reversed')
    if project.version != event.graph_version_after or project.version != data.expectedProjectVersion:
        raise HTTPException(409, 'Graph has changed since execution; automatic reversal is not safe')
    node = db.get(Node, (project_id, event.evidence_node_id))
    edge = db.get(Edge, (project_id, event.reference_edge_id))
    if node is None or edge is None or _fingerprint(*_db_artifacts(node, edge)) != event.artifacts_sha256:
        raise HTTPException(409, 'Generated graph evidence has changed; reversal is not safe')
    linked = db.scalar(select(func.count()).select_from(Edge).where(
        Edge.project_id == project_id, Edge.id != event.reference_edge_id,
        (Edge.source == event.evidence_node_id) | (Edge.target == event.evidence_node_id))) or 0
    if linked:
        raise HTTPException(409, 'Other graph relationships reference this evidence node')
    if db.scalar(select(ResearchMonitor.id).where(
        ResearchMonitor.project_id == project_id, ResearchMonitor.entity_id == event.evidence_node_id).limit(1)):
        raise HTTPException(409, 'A monitor references the promoted evidence node')
    for model in (CaseSource, CaseCollection, TemporalObservation):
        rows = db.scalars(select(model).where(model.project_id == project_id)).all()
        if any(event.evidence_node_id in (row.entity_ids or []) for row in rows):
            raise HTTPException(409, 'Another investigation record references this evidence node')
    new_version = _claim_version(db, project_id, data.expectedProjectVersion)
    db.delete(edge)
    db.delete(node)
    event.status = 'undone'
    event.undone_by = actor
    event.undone_at = _now()
    event.undo_reason = data.reason.strip()
    event.undo_graph_version = new_version
    db.add(AuditEvent(operation='monitor_graph_reversed', project_id=project_id, details=event.id))
    db.commit()
    return execution_dict(event)
