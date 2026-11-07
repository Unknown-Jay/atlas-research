"""Analyst-assessed monitoring evidence and gated graph-promotion proposals.

No external fetches or automatic graph writes. A corroborated verification is a
record of an analyst decision, not an assertion that the source is true.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base
from app.models import AuditEvent
from app.monitor_evidence import MonitorEvidenceCitation


class MonitorEvidenceVerification(Base):
    """Append-only decisions tied to the exact evidence snapshot digest."""
    __tablename__ = 'monitor_evidence_verifications'
    __table_args__ = (
        UniqueConstraint('citation_id', 'revision', name='uq_monitor_evidence_verification_revision'),
        Index('ix_monitor_verifications_case_citation', 'project_id', 'citation_id', 'revision'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    citation_id: Mapped[str] = mapped_column(ForeignKey('monitor_evidence_citations.id', ondelete='CASCADE'), nullable=False)
    revision: Mapped[int] = mapped_column(Integer(), nullable=False)
    assessment: Mapped[str] = mapped_column(String(20), nullable=False)
    independent_source_url: Mapped[str] = mapped_column(String(1000), nullable=False, default='')
    note: Mapped[str] = mapped_column(String(1000), nullable=False)
    citation_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    assessed_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MonitorGraphPromotionProposal(Base):
    """A reviewable request. Approval NEVER executes a graph mutation."""
    __tablename__ = 'monitor_graph_promotion_proposals'
    __table_args__ = (
        UniqueConstraint('verification_id', name='uq_monitor_graph_proposal_verification'),
        Index('ix_monitor_graph_proposals_case_created', 'project_id', 'created_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    citation_id: Mapped[str] = mapped_column(ForeignKey('monitor_evidence_citations.id', ondelete='CASCADE'), nullable=False)
    verification_id: Mapped[str] = mapped_column(ForeignKey('monitor_evidence_verifications.id', ondelete='CASCADE'), nullable=False)
    target_entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    proposed_assertion: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(36), nullable=False)
    reviewed_by: Mapped[str] = mapped_column(String(36), nullable=False, default='')
    review_note: Mapped[str] = mapped_column(String(1000), nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AssessmentRequest(BaseModel):
    expectedRevision: int = Field(ge=0)
    assessment: str
    independentSourceUrl: str = Field(default='', max_length=1000)
    note: str = Field(min_length=20, max_length=1000)


class PromotionRequest(BaseModel):
    verificationId: str = Field(min_length=1, max_length=36)
    targetEntityId: str = Field(min_length=1, max_length=36)
    proposedAssertion: str = Field(min_length=20, max_length=1000)


class DecisionRequest(BaseModel):
    decision: str
    note: str = Field(min_length=20, max_length=1000)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _citation(db: Session, project_id: str, citation_id: str, *, lock: bool = False) -> MonitorEvidenceCitation:
    query = select(MonitorEvidenceCitation).where(
        MonitorEvidenceCitation.id == citation_id,
        MonitorEvidenceCitation.project_id == project_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, 'Evidence citation not found')
    return row


def _ensure_digest(row: MonitorEvidenceCitation) -> None:
    canonical = json.dumps(row.snapshot, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':'), default=str).encode('utf-8')
    if hashlib.sha256(canonical).hexdigest() != row.snapshot_sha256:
        raise HTTPException(409, 'Evidence snapshot integrity check failed')


def _hostname(url: str) -> str | None:
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() != 'https' or parsed.username or parsed.password:
            return None
        return (parsed.hostname or '').rstrip('.').lower() or None
    except ValueError:
        return None


def verification_dict(row: MonitorEvidenceVerification) -> dict:
    return {'id': row.id, 'citationId': row.citation_id, 'revision': row.revision,
            'assessment': row.assessment, 'independentSourceUrl': row.independent_source_url,
            'note': row.note, 'citationSha256': row.citation_sha256,
            'assessedBy': row.assessed_by, 'createdAt': row.created_at.isoformat()}


def proposal_dict(row: MonitorGraphPromotionProposal, *, support_current: bool = True) -> dict:
    return {'id': row.id, 'citationId': row.citation_id, 'verificationId': row.verification_id,
            'targetEntityId': row.target_entity_id, 'proposedAssertion': row.proposed_assertion,
            'status': row.status, 'requestedBy': row.requested_by,
            'reviewedBy': row.reviewed_by, 'reviewNote': row.review_note,
            'createdAt': row.created_at.isoformat(),
            'reviewedAt': row.reviewed_at.isoformat() if row.reviewed_at else None,
            'graphWritePerformed': False, 'supportCurrent': support_current}


def _latest(db: Session, citation_id: str) -> MonitorEvidenceVerification | None:
    return db.scalar(select(MonitorEvidenceVerification).where(
        MonitorEvidenceVerification.citation_id == citation_id)
        .order_by(MonitorEvidenceVerification.revision.desc()).limit(1))


def list_verifications(db: Session, project_id: str, citation_id: str, limit: int = 30) -> list[dict]:
    _citation(db, project_id, citation_id)
    events = db.scalars(select(MonitorEvidenceVerification).where(
        MonitorEvidenceVerification.project_id == project_id,
        MonitorEvidenceVerification.citation_id == citation_id)
        .order_by(MonitorEvidenceVerification.revision.desc()).limit(min(50, max(1, limit)))).all()
    return [verification_dict(event) for event in events]


def assess(db: Session, project_id: str, citation_id: str,
           data: AssessmentRequest, actor: str) -> dict:
    citation = _citation(db, project_id, citation_id, lock=True)
    _ensure_digest(citation)
    previous = _latest(db, citation_id)
    revision = previous.revision if previous else 0
    if data.expectedRevision != revision:
        raise HTTPException(409, 'Evidence assessment changed; reload before submitting')
    if data.assessment not in {'corroborated', 'disputed', 'inconclusive'}:
        raise HTTPException(422, 'Unsupported evidence assessment')
    note = data.note.strip()
    if len(note) < 20:
        raise HTTPException(422, 'Explain the assessment in at least 20 characters')
    url = data.independentSourceUrl.strip()
    if data.assessment == 'corroborated':
        primary = _hostname(citation.snapshot.get('sourceUrl', ''))
        secondary = _hostname(url)
        if primary is None or secondary is None or primary == secondary:
            raise HTTPException(422, 'Corroboration needs an independent HTTPS source hostname')
    elif url and not _hostname(url):
        raise HTTPException(422, 'Reference must use a valid HTTPS URL')
    row = MonitorEvidenceVerification(
        id=uuid.uuid4().hex, project_id=project_id, citation_id=citation.id,
        revision=revision+1, assessment=data.assessment, independent_source_url=url,
        note=note, citation_sha256=citation.snapshot_sha256, assessed_by=actor,
        created_at=_utcnow())
    db.add(row)
    db.add(AuditEvent(operation='monitor_evidence_assessed', project_id=project_id,
                      details=row.id))
    db.commit()
    return verification_dict(row)


def list_proposals(db: Session, project_id: str, limit: int = 30) -> list[dict]:
    rows = db.scalars(select(MonitorGraphPromotionProposal).where(
        MonitorGraphPromotionProposal.project_id == project_id)
        .order_by(MonitorGraphPromotionProposal.created_at.desc())
        .limit(min(50, max(1, limit)))).all()
    return [proposal_dict(row, support_current=(
        (latest := _latest(db, row.citation_id)) is not None and
        latest.id == row.verification_id and latest.assessment == 'corroborated'))
        for row in rows]


def propose(db: Session, project_id: str, citation_id: str,
            data: PromotionRequest, actor: str) -> dict:
    citation = _citation(db, project_id, citation_id, lock=True)
    _ensure_digest(citation)
    latest = _latest(db, citation_id)
    if latest is None or latest.assessment != 'corroborated' or latest.id != data.verificationId:
        raise HTTPException(409, 'A current corroborated assessment is required')
    assertion = data.proposedAssertion.strip()
    if len(assertion) < 20 or not data.targetEntityId.strip():
        raise HTTPException(422, 'Target entity and explicit assertion are required')
    if db.scalar(select(MonitorGraphPromotionProposal).where(
        MonitorGraphPromotionProposal.verification_id == latest.id)) is not None:
        raise HTTPException(409, 'A graph promotion proposal already exists for this assessment')
    row = MonitorGraphPromotionProposal(
        id=uuid.uuid4().hex, project_id=project_id, citation_id=citation.id,
        verification_id=latest.id, target_entity_id=data.targetEntityId.strip(),
        proposed_assertion=assertion, status='proposed', requested_by=actor,
        reviewed_by='', review_note='', created_at=_utcnow(), reviewed_at=None)
    db.add(row)
    db.add(AuditEvent(operation='monitor_graph_promotion_proposed', project_id=project_id,
                      details=row.id))
    db.commit()
    return proposal_dict(row)


def decide(db: Session, project_id: str, proposal_id: str,
           data: DecisionRequest, actor: str) -> dict:
    row = db.scalar(select(MonitorGraphPromotionProposal).where(
        MonitorGraphPromotionProposal.project_id == project_id,
        MonitorGraphPromotionProposal.id == proposal_id).with_for_update())
    if row is None:
        raise HTTPException(404, 'Graph promotion proposal not found')
    if row.status != 'proposed':
        raise HTTPException(409, 'This proposal has already been decided')
    if data.decision not in {'approved', 'rejected'}:
        raise HTTPException(422, 'Decision must be approved or rejected')
    if not actor or actor == 'legacy' or actor == row.requested_by:
        raise HTTPException(403, 'A different authenticated analyst must decide this proposal')
    citation = _citation(db, project_id, row.citation_id, lock=True)
    _ensure_digest(citation)
    latest = _latest(db, citation.id)
    if latest is None or latest.id != row.verification_id or latest.assessment != 'corroborated':
        raise HTTPException(409, 'The supporting corroboration is no longer current')
    note = data.note.strip()
    if len(note) < 20:
        raise HTTPException(422, 'Explain your decision in at least 20 characters')
    row.status = data.decision
    row.reviewed_by = actor
    row.review_note = note
    row.reviewed_at = _utcnow()
    db.add(AuditEvent(operation='monitor_graph_promotion_'+data.decision,
                      project_id=project_id, details=row.id))
    db.commit()
    return proposal_dict(row)
