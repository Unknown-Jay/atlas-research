"""v0.33.2: versioned monitoring policy and immutable, locally issued digests.

No provider calls, automatic notifications, alert writes, graph writes or AI inference.
Every row and source is scoped to the requested investigation; only source metadata
is copied into an issued snapshot. The SHA-256 checks local snapshot integrity.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import uuid

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, UniqueConstraint, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column
from typing import Literal

from .database import Base
from .models import AuditEvent, MonitorCheck, MonitorNotification, ResearchMonitor


PRIORITY_LEVELS = ('low', 'medium', 'high')
KEY_FORMAT = re.compile(r'^[a-zA-Z0-9_-]{16,80}$')


class MonitoringDigestPolicy(Base):
    """One explicit policy per case; no policy row means conservative defaults."""
    __tablename__ = 'monitor_digest_policies'
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    minimum_priority: Mapped[str] = mapped_column(String(12), nullable=False)
    include_reviewed: Mapped[bool] = mapped_column(nullable=False)
    lookback_days: Mapped[int] = mapped_column(Integer, nullable=False)
    max_items: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(36), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MonitoringDigestEdition(Base):
    """Frozen local summary; original alert/evidence/review records are untouched."""
    __tablename__ = 'monitor_digest_editions'
    __table_args__ = (
        UniqueConstraint('project_id', 'idempotency_key', name='uq_monitor_digest_request'),
        UniqueConstraint('project_id', 'snapshot_sha256', name='uq_monitor_digest_snapshot'),
        Index('ix_monitor_digest_edition_case_created', 'project_id', 'created_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    policy_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PolicyUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expectedRevision: int = Field(ge=0)
    minimumPriority: Literal['low', 'medium', 'high']
    includeReviewed: bool
    lookbackDays: Literal[1, 3, 7, 14, 30]
    maxItems: Literal[10, 25, 50, 100]


class DigestIssue(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expectedPolicyRevision: int = Field(ge=0)
    expectedDigestSha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    idempotencyKey: str = Field(min_length=16, max_length=80)


def utc(value: datetime | None = None) -> datetime:
    value = value or datetime.now(timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def iso(value: datetime) -> str:
    return utc(value).isoformat().replace('+00:00', 'Z')


def digest_sha(snapshot: dict) -> str:
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(',', ':'),
                                      ensure_ascii=False).encode('utf-8')).hexdigest()


def _defaults() -> dict:
    return {'revision': 0, 'minimumPriority': 'medium', 'includeReviewed': False,
            'lookbackDays': 7, 'maxItems': 50, 'updatedAt': None}


def current_policy(db: Session, project_id: str) -> dict:
    row = db.get(MonitoringDigestPolicy, project_id)
    if row is None:
        return _defaults()
    return {'revision': row.revision, 'minimumPriority': row.minimum_priority,
            'includeReviewed': row.include_reviewed, 'lookbackDays': row.lookback_days,
            'maxItems': row.max_items, 'updatedAt': iso(row.updated_at)}


def change_policy(db: Session, project_id: str, data: PolicyUpdate, actor: str) -> dict:
    existing = db.get(MonitoringDigestPolicy, project_id)
    current = existing.revision if existing is not None else 0
    if current != data.expectedRevision:
        raise HTTPException(409, 'Monitoring policy changed. Refresh before saving')
    moment = utc()
    if existing is None:
        db.add(MonitoringDigestPolicy(project_id=project_id, revision=1,
            minimum_priority=data.minimumPriority, include_reviewed=data.includeReviewed,
            lookback_days=data.lookbackDays, max_items=data.maxItems,
            updated_by=actor, updated_at=moment))
    else:
        changed = db.execute(update(MonitoringDigestPolicy).where(
            MonitoringDigestPolicy.project_id == project_id,
            MonitoringDigestPolicy.revision == data.expectedRevision).values(
            revision=data.expectedRevision + 1, minimum_priority=data.minimumPriority,
            include_reviewed=data.includeReviewed, lookback_days=data.lookbackDays,
            max_items=data.maxItems, updated_by=actor, updated_at=moment))
        if changed.rowcount != 1:
            db.rollback()
            raise HTTPException(409, 'Monitoring policy changed. Refresh before saving')
    db.add(AuditEvent(operation='monitor_digest_policy', project_id=project_id,
                      details=f'revision={data.expectedRevision + 1};actor={actor[:36]}'))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Monitoring policy changed. Refresh before saving') from exc
    return current_policy(db, project_id)


def build_preview(db: Session, project_id: str, *, moment: datetime | None = None) -> dict:
    """Read-only, date-bucketed and bounded. Stable until source/policy/day changes."""
    now = utc(moment)
    policy = current_policy(db, project_id)
    end = datetime(now.year, now.month, now.day, tzinfo=timezone.utc) + timedelta(days=1)
    start = end - timedelta(days=policy['lookbackDays'])
    priorities = PRIORITY_LEVELS[PRIORITY_LEVELS.index(policy['minimumPriority']):]
    predicates = (MonitorNotification.project_id == project_id,
                  MonitorCheck.project_id == project_id,
                  ResearchMonitor.project_id == project_id,
                  MonitorNotification.created_at >= start,
                  MonitorNotification.created_at < end,
                  MonitorNotification.priority.in_(priorities))
    if not policy['includeReviewed']:
        predicates += (MonitorNotification.read.is_(False),)
    query = (select(MonitorNotification, MonitorCheck, ResearchMonitor)
             .join(MonitorCheck, MonitorCheck.id == MonitorNotification.check_id)
             .join(ResearchMonitor, ResearchMonitor.id == MonitorNotification.monitor_id)
             .where(*predicates))
    total = db.scalar(select(func.count()).select_from(
        MonitorNotification.__table__.join(MonitorCheck.__table__,
           MonitorCheck.id == MonitorNotification.check_id).join(
           ResearchMonitor.__table__, ResearchMonitor.id == MonitorNotification.monitor_id)
        ).where(*predicates)) or 0
    rows = db.execute(query.order_by(MonitorNotification.created_at.desc(),
                                    MonitorNotification.id.desc()).limit(policy['maxItems'])).all()
    items = []
    groups: dict[str, dict] = {}
    for notice, check, monitor in rows:
        change_digest = hashlib.sha256(json.dumps(check.change or {}, sort_keys=True,
                                  separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()
        group_key = hashlib.sha256((monitor.id + '\0' + change_digest).encode('utf-8')).hexdigest()
        item = {'notificationId': notice.id, 'monitorId': monitor.id,
                'monitorKind': monitor.kind, 'subjectLabel': monitor.subject_label,
                'checkId': check.id, 'title': notice.title,
                'priority': notice.priority, 'reviewed': bool(notice.read),
                'reviewRevision': notice.review_revision or 0,
                'observedAt': iso(check.checked_at), 'alertAt': iso(notice.created_at),
                'sourceUrl': check.source_url, 'changeSha256': change_digest,
                'recurrenceKey': group_key}
        items.append(item)
        if group_key not in groups:
            groups[group_key] = {'fingerprint': group_key, 'title': notice.title,
                                 'subjectLabel': monitor.subject_label,
                                 'priority': notice.priority, 'occurrences': 0,
                                 'latestNotificationId': notice.id}
        groups[group_key]['occurrences'] += 1
    snapshot = {
        'schemaVersion': 1, 'projectId': project_id,
        'dateUtc': now.date().isoformat(),
        'windowStart': iso(start), 'windowEndExclusive': iso(end),
        'policy': {k: policy[k] for k in ('revision', 'minimumPriority',
                                         'includeReviewed', 'lookbackDays', 'maxItems')},
        'matchedTotal': int(total), 'selectedCount': len(items),
        'truncated': int(total) > len(items),
        'items': items, 'recurringGroups': sorted(groups.values(), key=lambda g: (
            -g['occurrences'], g['fingerprint'])),
        'methodology': ('Saved, case-scoped public-record monitoring observations only. '
                        'No independent verification, attribution or threat inference. '
                        'Recurrence reflects repeated recorded differences, not independent corroboration.'),
    }
    return {'snapshot': snapshot, 'snapshotSha256': digest_sha(snapshot),
            'policyRevision': policy['revision']}


def _edition_response(row: MonitoringDigestEdition) -> dict:
    return {'id': row.id, 'createdAt': iso(row.created_at), 'issuedBy': row.issued_by,
            'policyRevision': row.policy_revision,
            'snapshotSha256': row.snapshot_sha256,
            'selectedCount': row.snapshot.get('selectedCount', 0),
            'matchedTotal': row.snapshot.get('matchedTotal', 0),
            'dateUtc': row.snapshot.get('dateUtc', '')}


def issue(db: Session, project_id: str, data: DigestIssue, actor: str) -> dict:
    if not KEY_FORMAT.fullmatch(data.idempotencyKey):
        raise HTTPException(422, 'Invalid idempotency key')
    existing = db.scalar(select(MonitoringDigestEdition).where(
        MonitoringDigestEdition.project_id == project_id,
        MonitoringDigestEdition.idempotency_key == data.idempotencyKey))
    if existing is not None:
        if existing.snapshot_sha256 != data.expectedDigestSha256:
            raise HTTPException(409, 'Idempotency key already used for a different digest')
        _ensure_integrity(existing)
        return _edition_response(existing)
    preview = build_preview(db, project_id)
    if (preview['policyRevision'] != data.expectedPolicyRevision or
            preview['snapshotSha256'] != data.expectedDigestSha256):
        raise HTTPException(409, 'Monitoring digest preview changed. Refresh before issuing')
    same = db.scalar(select(MonitoringDigestEdition).where(
        MonitoringDigestEdition.project_id == project_id,
        MonitoringDigestEdition.snapshot_sha256 == data.expectedDigestSha256))
    if same is not None:
        _ensure_integrity(same)
        return _edition_response(same)
    row = MonitoringDigestEdition(id=str(uuid.uuid4()), project_id=project_id,
        idempotency_key=data.idempotencyKey, policy_revision=data.expectedPolicyRevision,
        snapshot=preview['snapshot'], snapshot_sha256=preview['snapshotSha256'],
        issued_by=actor, created_at=utc())
    db.add(row)
    db.add(AuditEvent(operation='monitor_digest_issued', project_id=project_id,
                      details=f'edition={row.id};actor={actor[:36]}'))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        same = db.scalar(select(MonitoringDigestEdition).where(
            MonitoringDigestEdition.project_id == project_id,
            MonitoringDigestEdition.snapshot_sha256 == data.expectedDigestSha256))
        if same is not None:
            _ensure_integrity(same)
            return _edition_response(same)
        raise HTTPException(409, 'Digest issue conflicted. Refresh and retry') from exc
    return _edition_response(row)


def list_editions(db: Session, project_id: str, limit: int = 20) -> list[dict]:
    rows = db.scalars(select(MonitoringDigestEdition).where(
        MonitoringDigestEdition.project_id == project_id).order_by(
        MonitoringDigestEdition.created_at.desc(), MonitoringDigestEdition.id.desc())
        .limit(min(max(limit, 1), 50))).all()
    for row in rows:
        _ensure_integrity(row)
    return [_edition_response(row) for row in rows]


def _ensure_integrity(row: MonitoringDigestEdition) -> None:
    if digest_sha(row.snapshot) != row.snapshot_sha256:
        raise HTTPException(409, 'Issued monitoring digest integrity check failed')


def get_edition(db: Session, project_id: str, edition_id: str) -> MonitoringDigestEdition:
    row = db.get(MonitoringDigestEdition, edition_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(404, 'Monitoring digest edition not found')
    _ensure_integrity(row)
    return row


def clean(value: object) -> str:
    """Render user-controlled text without adding Markdown structure."""
    text = str(value or '')[:1100]
    text = ' '.join(text.split())
    return (text.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')
            .replace('*', '\\*').replace('`', '\\`').replace('|', '\\|')
            .replace('#', '\\#').replace('<', '&lt;').replace('>', '&gt;'))


def markdown(snapshot: dict, sha: str) -> str:
    lines = ['# Atlas Research — Monitoring Intelligence Digest', '',
             f"**Investigation:** `{clean(snapshot['projectId'])}`",
             f"**UTC date:** {clean(snapshot['dateUtc'])}",
             f"**Monitoring window:** {snapshot['windowStart']} to {snapshot['windowEndExclusive']} (exclusive)",
             f"**Policy revision:** {snapshot['policy']['revision']}",
             f"**Priority threshold:** {snapshot['policy']['minimumPriority']}",
             f"**Includes reviewed alerts:** {'yes' if snapshot['policy']['includeReviewed'] else 'no'}",
             f"**Matching alerts:** {snapshot['matchedTotal']} · **Included:** {snapshot['selectedCount']}",
             f"**Truncated:** {'yes; review Atlas for additional alerts' if snapshot['truncated'] else 'no'}",
             f'**Atlas snapshot SHA-256:** `{sha}`', '',
             '## Recurring recorded differences', '']
    groups = snapshot.get('recurringGroups', [])
    if not groups:
        lines.append('No recurring or individual differences in the selected set.')
    for group in groups:
        lines.append(f"- {clean(group['subjectLabel'])} — {clean(group['title'])}: "
                     f"{group['occurrences']} occurrence(s), {clean(group['priority'])} priority")
    lines.extend(['', '## Source-linked alert register', ''])
    if not snapshot['items']:
        lines.append('No alerts matched the configured policy during this interval.')
    for index, item in enumerate(snapshot['items'], 1):
        lines.extend([f"### {index}. {clean(item['title'])}",
                      f"- Subject: {clean(item['subjectLabel'])} ({clean(item['monitorKind'])})",
                      f"- Priority: {clean(item['priority'])} · Reviewed: {'yes' if item['reviewed'] else 'no'}",
                      f"- Observed: {item['observedAt']} · Alert recorded: {item['alertAt']}",
                      f"- Source URL (as recorded): {clean(item['sourceUrl'])}",
                      f"- Alert ID: `{clean(item['notificationId'])}` · Check ID: `{clean(item['checkId'])}`",
                      f"- Change SHA-256: `{item['changeSha256']}`", ''])
    lines.extend(['## Methodology & limitations', '', clean(snapshot['methodology']), '',
                  'This SHA-256 is a local content-integrity fingerprint, not independent source verification, '
                  'a digital signature or an attestation of external truth.', ''])
    return '\n'.join(lines)
