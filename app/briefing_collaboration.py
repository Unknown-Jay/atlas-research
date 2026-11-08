"""v0.32.3 — investigation-scoped collaborative briefing reviews.

The review draft is mutable only through revision-checked operations. Its event
history is append-only. Publication creates a separate, immutable briefing
edition in the SAME transaction as the workflow status transition. Direct issue
(v0.32.0) remains available as a separate, explicitly unreviewed workflow.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base
from .models import AuditEvent, Project
from . import intelligence_briefings as briefings

MAX_DRAFTS = 100
MAX_EVENTS = 400


class BriefingReviewDraft(Base):
    __tablename__ = 'briefing_review_drafts'
    __table_args__ = (
        UniqueConstraint('project_id', 'client_request_id', name='uq_briefing_review_create_key'),
        Index('ix_briefing_review_project', 'project_id', 'updated_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    client_request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    preview_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[str | None] = mapped_column(String(36))
    edition_id: Mapped[str | None] = mapped_column(String(36), ForeignKey('intelligence_briefings.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BriefingReviewEvent(Base):
    __tablename__ = 'briefing_review_events'
    __table_args__ = (Index('ix_briefing_review_event_timeline', 'draft_id', 'revision'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    draft_id: Mapped[str] = mapped_column(ForeignKey('briefing_review_drafts.id', ondelete='CASCADE'), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    note: Mapped[str] = mapped_column(String(1500), nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CreateReviewDraft(BaseModel):
    draft: briefings.BriefingDraft
    previewSha256: str = Field(min_length=64, max_length=64)
    clientRequestId: str = Field(min_length=8, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')


class UpdateReviewDraft(BaseModel):
    expectedRevision: int = Field(ge=1)
    draft: briefings.BriefingDraft
    previewSha256: str = Field(min_length=64, max_length=64)


class RevisionAction(BaseModel):
    expectedRevision: int = Field(ge=1)


class ReviewComment(RevisionAction):
    note: str = Field(min_length=5, max_length=1500)


class ReviewDecision(ReviewComment):
    decision: Literal['approve', 'request_changes']


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _actor(actor: str) -> None:
    if not actor or actor == 'legacy':
        raise HTTPException(403, 'Individually authenticated investigation editor required')


def _draft(db: Session, pid: str, draft_id: str, *, lock: bool = False) -> BriefingReviewDraft:
    stmt = select(BriefingReviewDraft).where(BriefingReviewDraft.id == draft_id,
                                            BriefingReviewDraft.project_id == pid)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise HTTPException(404, 'Collaborative briefing draft not found')
    if row.payload_sha256 != briefings._digest(row.payload):
        raise HTTPException(409, 'Collaborative briefing draft failed integrity verification')
    return row


def _revision(row: BriefingReviewDraft, expected: int) -> None:
    if row.revision != expected:
        raise HTTPException(409, 'Review revision changed; reload the draft')


def _prepare(db: Session, pid: str, draft: briefings.BriefingDraft, sha: str) -> tuple[dict, str]:
    if not briefings.SHA256.fullmatch(sha):
        raise HTTPException(422, 'Invalid preview SHA-256')
    snapshot = briefings._snapshot(db, briefings._project(db, pid), draft)
    if briefings._digest(snapshot) != sha:
        raise HTTPException(409, 'Evidence or draft changed since preview; preview again')
    data = draft.model_dump(mode='json')
    return data, briefings._digest(data)


def _validated_snapshot(db: Session, row: BriefingReviewDraft) -> dict:
    try:
        draft = briefings.BriefingDraft.model_validate(row.payload)
    except ValueError as exc:
        raise HTTPException(409, 'Stored collaborative draft is invalid') from exc
    snapshot = briefings._snapshot(db, briefings._project(db, row.project_id), draft)
    if briefings._digest(snapshot) != row.preview_sha256:
        raise HTTPException(409, 'Referenced evidence or template changed; revise and preview again')
    return snapshot


def _summary(row: BriefingReviewDraft) -> dict:
    return {'id': row.id, 'projectId': row.project_id, 'title': row.payload.get('title', ''),
            'ownerId': row.owner_id, 'revision': row.revision, 'status': row.status,
            'previewSha256': row.preview_sha256, 'approvedBy': row.approved_by,
            'approvedAt': briefings._time(row.approved_at) if row.approved_at else None,
            'publishedBy': row.published_by, 'editionId': row.edition_id,
            'createdAt': briefings._time(row.created_at),
            'updatedAt': briefings._time(row.updated_at)}


def _event(db: Session, row: BriefingReviewDraft, action: str, actor: str, note: str = '') -> None:
    if (db.scalar(select(func.count()).select_from(BriefingReviewEvent).where(
            BriefingReviewEvent.draft_id == row.id)) or 0) >= MAX_EVENTS:
        raise HTTPException(409, 'Maximum review history reached')
    db.add(BriefingReviewEvent(id=str(uuid.uuid4()), draft_id=row.id,
        project_id=row.project_id, revision=row.revision, action=action,
        actor_id=actor, note=note, created_at=_now()))
    db.add(AuditEvent(operation='briefing_review_' + action, project_id=row.project_id,
                      details=f'draft={row.id} actor={actor}'[:200]))


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Concurrent briefing review update; reload the draft') from exc


def create(db: Session, pid: str, payload: CreateReviewDraft, actor: str) -> dict:
    _actor(actor)
    existing = db.scalar(select(BriefingReviewDraft).where(
        BriefingReviewDraft.project_id == pid,
        BriefingReviewDraft.client_request_id == payload.clientRequestId))
    # Idempotent retry succeeds even if the evidence was modified AFTER a
    # successful creation; it can no longer bypass submit/publish validation.
    digest = briefings._digest(payload.draft.model_dump(mode='json'))
    if existing:
        _draft(db, pid, existing.id)
        if (existing.owner_id != actor or existing.payload_sha256 != digest or
                existing.preview_sha256 != payload.previewSha256):
            raise HTTPException(409, 'Review creation key already belongs to another draft')
        return _summary(existing)
    data, digest = _prepare(db, pid, payload.draft, payload.previewSha256)
    if (db.scalar(select(func.count()).select_from(BriefingReviewDraft).where(
            BriefingReviewDraft.project_id == pid)) or 0) >= MAX_DRAFTS:
        raise HTTPException(409, 'Maximum collaborative drafts reached for this investigation')
    now = _now()
    row = BriefingReviewDraft(id=str(uuid.uuid4()), project_id=pid,
        client_request_id=payload.clientRequestId, owner_id=actor, revision=1,
        status='draft', payload=data, payload_sha256=digest,
        preview_sha256=payload.previewSha256, approved_by=None, approved_at=None,
        published_by=None, edition_id=None, created_at=now, updated_at=now)
    db.add(row)
    _event(db, row, 'created', actor)
    _commit(db)
    return _summary(row)


def update(db: Session, pid: str, draft_id: str, payload: UpdateReviewDraft, actor: str) -> dict:
    _actor(actor)
    row = _draft(db, pid, draft_id, lock=True)
    _revision(row, payload.expectedRevision)
    if row.owner_id != actor:
        raise HTTPException(403, 'Only the draft owner can revise it')
    if row.status not in {'draft', 'changes_requested'}:
        raise HTTPException(409, 'This review state cannot be edited')
    data, digest = _prepare(db, pid, payload.draft, payload.previewSha256)
    row.payload = data
    row.payload_sha256 = digest
    row.preview_sha256 = payload.previewSha256
    row.approved_by = None
    row.approved_at = None
    row.status = 'draft'
    row.revision += 1
    row.updated_at = _now()
    _event(db, row, 'revised', actor)
    _commit(db)
    return _summary(row)


def submit(db: Session, pid: str, draft_id: str, expected: int, actor: str) -> dict:
    _actor(actor)
    row = _draft(db, pid, draft_id, lock=True)
    _revision(row, expected)
    if row.owner_id != actor:
        raise HTTPException(403, 'Only the draft owner can submit review')
    if row.status not in {'draft', 'changes_requested'}:
        raise HTTPException(409, 'Draft is not ready for submission')
    _validated_snapshot(db, row)
    row.status = 'submitted'
    row.revision += 1
    row.updated_at = _now()
    _event(db, row, 'submitted', actor)
    _commit(db)
    return _summary(row)


def comment(db: Session, pid: str, draft_id: str, payload: ReviewComment, actor: str) -> dict:
    _actor(actor)
    row = _draft(db, pid, draft_id, lock=True)
    _revision(row, payload.expectedRevision)
    if row.status not in {'draft', 'submitted', 'changes_requested'}:
        raise HTTPException(409, 'Comments on this review are closed')
    if len(payload.note.strip()) < 5:
        raise HTTPException(422, 'Comment must contain substantive text')
    row.revision += 1
    row.updated_at = _now()
    _event(db, row, 'commented', actor, payload.note.strip())
    _commit(db)
    return _summary(row)


def decide(db: Session, pid: str, draft_id: str, payload: ReviewDecision, actor: str) -> dict:
    _actor(actor)
    row = _draft(db, pid, draft_id, lock=True)
    _revision(row, payload.expectedRevision)
    if row.status != 'submitted':
        raise HTTPException(409, 'Draft must be submitted before review')
    if actor == row.owner_id:
        raise HTTPException(403, 'Independent reviewer must be different from the author')
    if len(payload.note.strip()) < 5:
        raise HTTPException(422, 'Review decision requires a substantive note')
    _validated_snapshot(db, row)
    row.status = 'approved' if payload.decision == 'approve' else 'changes_requested'
    row.approved_by = actor if payload.decision == 'approve' else None
    row.approved_at = _now() if payload.decision == 'approve' else None
    row.revision += 1
    row.updated_at = _now()
    _event(db, row, 'approved' if payload.decision == 'approve' else 'changes_requested',
           actor, payload.note.strip())
    _commit(db)
    return _summary(row)


def publish(db: Session, pid: str, draft_id: str, expected: int, actor: str) -> dict:
    """Atomically issue an independently approved frozen edition and close review."""
    _actor(actor)
    project = briefings._project(db, pid, lock=True)
    row = _draft(db, pid, draft_id, lock=True)
    if row.status == 'published' and row.published_by == actor and row.edition_id:
        # Keep retry response shape identical to the original publication.
        briefings.get_edition(db, pid, row.edition_id)  # verifies frozen edition digest
        return {**briefings._summary(db.get(briefings.IntelligenceBriefing, row.edition_id)),
                'reviewDraftId': row.id}
    _revision(row, expected)
    if row.status != 'approved' or not row.approved_by or not row.approved_at:
        raise HTTPException(409, 'Independent review approval required before publication')
    if row.approved_by == row.owner_id:
        raise HTTPException(409, 'Review approval is not independent')
    # A version change, template modification, or evidence replacement invalidates
    # approval. The draft must be revised, resubmitted, and independently approved.
    snapshot = _validated_snapshot(db, row)
    if (db.scalar(select(func.count()).select_from(briefings.IntelligenceBriefing).where(
            briefings.IntelligenceBriefing.project_id == pid)) or 0) >= briefings.MAX_EDITION_COUNT:
        raise HTTPException(409, 'Maximum briefing editions reached')
    digest_before_review = briefings._digest(snapshot)
    snapshot['publicationReview'] = {
        'draftId': row.id, 'reviewRevision': row.revision,
        'approvedBy': row.approved_by, 'approvedAt': briefings._time(row.approved_at),
        'originalPreviewSha256': digest_before_review,
        'policy': 'independent-analyst-approval/v1',
    }
    digest = briefings._digest(snapshot)
    now = _now()
    edition = briefings.IntelligenceBriefing(id=str(uuid.uuid4()), project_id=pid,
        client_request_id='review-' + row.id, title=snapshot['title'],
        project_version=project.version, snapshot=snapshot, snapshot_sha256=digest,
        issued_by=actor, issued_at=now)
    db.add(edition)
    row.status = 'published'
    row.published_by = actor
    row.edition_id = edition.id
    row.revision += 1
    row.updated_at = now
    _event(db, row, 'published', actor)
    db.add(AuditEvent(operation='intelligence_briefing_issued', project_id=pid,
                      details=f'edition={edition.id} actor={actor}'[:200]))
    _commit(db)
    return {**briefings._summary(edition), 'reviewDraftId': row.id}


def list_drafts(db: Session, pid: str, limit: int = 50) -> list[dict]:
    briefings._project(db, pid)
    rows = db.scalars(select(BriefingReviewDraft).where(BriefingReviewDraft.project_id == pid)
        .order_by(BriefingReviewDraft.updated_at.desc(), BriefingReviewDraft.id.desc())
        .limit(min(100, max(1, limit)))).all()
    for row in rows:
        _draft(db, pid, row.id)
    return [_summary(row) for row in rows]


def get_draft(db: Session, pid: str, draft_id: str) -> dict:
    row = _draft(db, pid, draft_id)
    events = db.scalars(select(BriefingReviewEvent).where(
        BriefingReviewEvent.project_id == pid,
        BriefingReviewEvent.draft_id == draft_id)
        .order_by(BriefingReviewEvent.created_at.asc(), BriefingReviewEvent.id.asc())
        .limit(MAX_EVENTS + 10)).all()
    return {**_summary(row), 'draft': row.payload, 'events': [
        {'id': event.id, 'revision': event.revision, 'action': event.action,
         'actorId': event.actor_id, 'note': event.note,
         'createdAt': briefings._time(event.created_at)} for event in events]}
