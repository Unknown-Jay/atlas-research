"""Explicit, immutable monitoring-change citations; never promotes claims into the graph.

A citation captures what a vetted source returned at a particular checked time and
what an analyst recorded. It does not establish independent verification or a
chain-of-custody signature. Capture never performs external HTTP requests.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import Base
from app.models import AuditEvent, MonitorCheck, MonitorNotification, MonitorReviewEvent, ResearchMonitor


class MonitorEvidenceCitation(Base):
    """Frozen provenance snapshot; ID references are deliberately not FK-cascaded to monitors."""
    __tablename__ = 'monitor_evidence_citations'
    __table_args__ = (
        UniqueConstraint('project_id', 'notification_id', 'review_revision',
                         name='uq_monitor_evidence_review'),
        Index('ix_monitor_evidence_case_created', 'project_id', 'created_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    notification_id: Mapped[str] = mapped_column(String(36), nullable=False)
    monitor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    check_id: Mapped[str] = mapped_column(String(36), nullable=False)
    review_event_id: Mapped[str] = mapped_column(String(36), nullable=False)
    review_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    captured_by: Mapped[str] = mapped_column(String(36), nullable=False)
    analyst_note: Mapped[str] = mapped_column(String(500), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CaptureRequest(BaseModel):
    expectedRevision: int = Field(ge=1)
    analystNote: str = Field(min_length=10, max_length=500)


def citation_dict(row: MonitorEvidenceCitation) -> dict:
    return {'id': row.id, 'notificationId': row.notification_id,
            'reviewRevision': row.review_revision, 'reviewEventId': row.review_event_id,
            'capturedBy': row.captured_by, 'analystNote': row.analyst_note,
            'snapshot': row.snapshot, 'snapshotSha256': row.snapshot_sha256,
            'createdAt': row.created_at.isoformat()}


def list_citations(db: Session, project_id: str, *, limit: int = 30,
                   notification_id: str | None = None) -> list[dict]:
    size = min(50, max(1, limit))
    query = select(MonitorEvidenceCitation).where(MonitorEvidenceCitation.project_id == project_id)
    if notification_id is not None:
        query = query.where(MonitorEvidenceCitation.notification_id == notification_id)
    rows = db.scalars(query.order_by(MonitorEvidenceCitation.created_at.desc(),
                                     MonitorEvidenceCitation.id.desc()).limit(size)).all()
    return [citation_dict(row) for row in rows]


def capture(db: Session, project_id: str, notification_id: str, data: CaptureRequest,
            actor: str) -> dict:
    """Only explicit reviewed transitions may yield a citation; serialization locks the alert."""
    notice = db.scalar(select(MonitorNotification).where(
        MonitorNotification.id == notification_id,
        MonitorNotification.project_id == project_id).with_for_update())
    if notice is None:
        raise HTTPException(404, 'Monitoring notification not found')
    if data.expectedRevision != notice.review_revision:
        raise HTTPException(409, 'Alert revision changed; reload before capturing evidence')
    if not notice.read or not (notice.review_note or '').strip():
        raise HTTPException(422, 'Record an explicit analyst review note first')
    statement = data.analystNote.strip()
    if len(statement) < 10:
        raise HTTPException(422, 'Evidence limitations must be at least 10 characters')
    event = db.scalar(select(MonitorReviewEvent).where(
        MonitorReviewEvent.project_id == project_id,
        MonitorReviewEvent.notification_id == notification_id,
        MonitorReviewEvent.revision == notice.review_revision))
    if event is None or event.action != 'reviewed' or not event.to_reviewed:
        raise HTTPException(422, 'Only explicitly reviewed alerts can be cited as evidence')
    existing = db.scalar(select(MonitorEvidenceCitation).where(
        MonitorEvidenceCitation.project_id == project_id,
        MonitorEvidenceCitation.notification_id == notification_id,
        MonitorEvidenceCitation.review_revision == notice.review_revision))
    if existing is not None:
        raise HTTPException(409, 'This review revision already has an evidence citation')
    check = db.get(MonitorCheck, notice.check_id)
    monitor = db.get(ResearchMonitor, notice.monitor_id)
    if (check is None or monitor is None or check.project_id != project_id or
            monitor.project_id != project_id or check.monitor_id != monitor.id or
            check.status != 'changed' or check.baseline):
        raise HTTPException(422, 'A changed, non-baseline monitor check is required')
    source = (check.source_url or '').strip()
    if not source.startswith('https://') or len(source) > 1000:
        raise HTTPException(422, 'An HTTPS provenance source URL is required')
    # Freeze the *observation* plus the particular immutable analyst review event.
    snapshot = {'projectId': project_id, 'notificationId': notice.id,
                'monitorId': monitor.id, 'checkId': check.id,
                'monitorKind': monitor.kind, 'subjectLabel': monitor.subject_label,
                'alertTitle': notice.title, 'priority': notice.priority,
                'sourceUrl': source, 'checkedAt': check.checked_at.isoformat(),
                'change': check.change or {}, 'reviewRevision': notice.review_revision,
                'reviewEventId': event.id, 'reviewedAt': event.created_at.isoformat(),
                'reviewedBy': event.reviewer_id, 'reviewNote': event.note,
                'capturedBy': actor, 'analystNote': statement,
                'interpretation': 'Source-reported change; independent verification not implied.'}
    payload = json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), default=str).encode('utf-8')
    citation = MonitorEvidenceCitation(
        id=uuid.uuid4().hex, project_id=project_id, notification_id=notice.id,
        monitor_id=monitor.id, check_id=check.id, review_event_id=event.id,
        review_revision=notice.review_revision, captured_by=actor,
        analyst_note=statement, snapshot=snapshot,
        snapshot_sha256=hashlib.sha256(payload).hexdigest(),
        created_at=datetime.now(timezone.utc))
    db.add(citation)
    db.add(AuditEvent(operation='monitor_evidence_captured', project_id=project_id,
                      details=citation.id))
    db.commit()
    return citation_dict(citation)
