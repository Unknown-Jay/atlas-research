"""PostgreSQL-backed, at-least-once jobs for v0.22.

The queue contains *references*, not provider responses or secrets. Claims use
row locking on PostgreSQL and compare-and-set on SQLite for isolated tests.
External calls can be repeated after a lease expires; they never import graph
changes. Only the explicit, version-checked review endpoint performs imports.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import uuid

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import BackgroundJob, ResearchMonitor, ServiceHeartbeat

LOG = logging.getLogger('atlas.jobs')
LEASE_SECONDS = 120
MAX_JOB_ATTEMPTS = 4
KINDS = {'workflow', 'monitor'}


def now():
    return datetime.now(timezone.utc)


def aware(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def external_mode():
    import os
    return os.getenv('ATLAS_BACKGROUND_MODE', 'embedded').lower() == 'external'


def as_dict(job):
    return {'id': job.id, 'kind': job.kind, 'status': job.status,
            'targetId': job.target_id, 'trigger': job.trigger, 'attempts': job.attempts,
            'createdAt': aware(job.created_at).isoformat() if job.created_at else None,
            'updatedAt': aware(job.updated_at).isoformat() if job.updated_at else None,
            'error': job.error}


def enqueue(db: Session, *, project_id: str, kind: str, target_id: str, trigger: str = 'manual') -> BackgroundJob:
    if kind not in KINDS or trigger not in ('manual', 'scheduled'):
        raise ValueError('Unknown background job kind/trigger')
    # Lock the parent row when possible to prevent two schedulers adding jobs
    # for the same monitor concurrently. PostgreSQL protects this transaction.
    if kind == 'monitor':
        q = select(ResearchMonitor).where(ResearchMonitor.id == target_id,
                ResearchMonitor.project_id == project_id)
        if db.bind.dialect.name == 'postgresql':
            q = q.with_for_update()
        if db.scalar(q) is None:
            raise ValueError('Monitor no longer exists')
    existing = db.scalars(select(BackgroundJob).where(
        BackgroundJob.project_id == project_id, BackgroundJob.kind == kind,
        BackgroundJob.target_id == target_id,
        BackgroundJob.status.in_(['queued', 'running']))
        .order_by(BackgroundJob.created_at.desc())).first()
    if existing:
        return existing
    row = BackgroundJob(id=str(uuid.uuid4()), project_id=project_id,
                        kind=kind, target_id=target_id, trigger=trigger, status='queued',
                        attempts=0, created_at=now(), updated_at=now(),
                        available_at=now(), error='')
    db.add(row)
    db.flush()
    return row


def due(db: Session):
    current = now()
    return or_(and_(BackgroundJob.status == 'queued', BackgroundJob.available_at <= current),
               and_(BackgroundJob.status == 'running', BackgroundJob.lease_until <= current))


def claim(db: Session, owner: str) -> dict | None:
    """Atomic leasing; returns a scalar snapshot detached from the session.

    SQLite is for a single local test worker only. Multi-worker deployments
    require PostgreSQL and SKIP LOCKED.
    """
    query = select(BackgroundJob.id).where(due(db)).order_by(BackgroundJob.created_at).limit(10)
    if db.bind.dialect.name == 'postgresql':
        query = query.with_for_update(skip_locked=True)
    ids = db.scalars(query).all()
    for job_id in ids:
        token = uuid.uuid4().hex
        ts = now()
        changed = db.execute(update(BackgroundJob).where(
            BackgroundJob.id == job_id, due(db),
            BackgroundJob.attempts < MAX_JOB_ATTEMPTS
        ).values(status='running', attempts=BackgroundJob.attempts + 1,
                 lease_owner=token, lease_until=ts + timedelta(seconds=LEASE_SECONDS),
                 updated_at=ts))
        if changed.rowcount:
            db.commit()
            job = db.get(BackgroundJob, job_id)
            return {'id': job.id, 'kind': job.kind, 'target_id': job.target_id,
                    'project_id': job.project_id, 'trigger': job.trigger, 'owner': owner, 'token': token,
                    'attempt': job.attempts}
    db.rollback()
    return None


def heartbeat(db: Session, job_id: str, token: str) -> bool:
    ts = now()
    changed = db.execute(update(BackgroundJob).where(
        BackgroundJob.id == job_id, BackgroundJob.status == 'running',
        BackgroundJob.lease_owner == token, BackgroundJob.lease_until > ts
    ).values(lease_until=ts + timedelta(seconds=LEASE_SECONDS), updated_at=ts))
    db.commit()
    return changed.rowcount == 1


def owned(db: Session, *, target_id: str, kind: str, token: str) -> bool:
    return db.scalar(select(BackgroundJob.id).where(
        BackgroundJob.target_id == target_id, BackgroundJob.kind == kind,
        BackgroundJob.lease_owner == token,
        BackgroundJob.status == 'running', BackgroundJob.lease_until > now()
    )) is not None


def finish(db: Session, job_id: str, token: str, *, status='completed', error='') -> bool:
    if status not in ('completed', 'cancelled', 'failed', 'queued'):
        raise ValueError('Invalid job status')
    ts = now()
    update_values = dict(status=status, error=error[:200], updated_at=ts,
                         lease_owner=None, lease_until=None)
    if status == 'queued':
        update_values['available_at'] = ts + timedelta(seconds=15)
    changed = db.execute(update(BackgroundJob).where(
        BackgroundJob.id == job_id, BackgroundJob.lease_owner == token,
        BackgroundJob.status == 'running', BackgroundJob.lease_until > ts
    ).values(**update_values))
    db.commit()
    return changed.rowcount == 1


def cancel_queued(db: Session, *, kind: str, target_id: str):
    db.execute(update(BackgroundJob).where(
        BackgroundJob.kind == kind, BackgroundJob.target_id == target_id,
        BackgroundJob.status == 'queued').values(status='cancelled', updated_at=now()))
    db.flush()


def maintenance(db: Session):
    """Terminalize exhausted jobs without reexecuting a provider indefinitely."""
    exhausted = db.scalars(select(BackgroundJob).where(
        due(db), BackgroundJob.attempts >= MAX_JOB_ATTEMPTS)).all()
    for job in exhausted:
        job.status = 'failed'; job.error = 'Retry budget exhausted after interruptions'
        job.lease_owner = None; job.lease_until = None; job.updated_at = now()
        if job.kind == 'workflow':
            from .models import WorkflowRun
            run = db.get(WorkflowRun, job.target_id)
            if run and run.status in ('queued', 'running'):
                run.status = 'interrupted'; run.updated_at = now()
    if exhausted:
        db.commit()
    return len(exhausted)


def service_heartbeat(db: Session, role: str, instance_id: str):
    if role not in ('worker', 'scheduler'):
        raise ValueError('Unknown service role')
    row = db.get(ServiceHeartbeat, role)
    if row is None:
        db.add(ServiceHeartbeat(role=role, instance_id=instance_id, updated_at=now()))
    else:
        row.instance_id = instance_id
        row.updated_at = now()
    db.commit()


def service_status(db: Session):
    current = now()
    rows = {r.role: r for r in db.scalars(select(ServiceHeartbeat)).all()}
    return {role: {'online': bool(rows.get(role) and
                    current - aware(rows[role].updated_at) < timedelta(seconds=135)),
                   'lastSeen': aware(rows[role].updated_at).isoformat() if rows.get(role) else None}
            for role in ('worker', 'scheduler')}
