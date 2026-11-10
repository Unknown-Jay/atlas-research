"""Atlas v0.20: bounded, opt-in, passive public-record monitoring.

The graph is NEVER mutated. Exact provider API endpoints only; no arbitrary URLs,
account enumeration, background login, or inference of shared identities.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from datetime import datetime, timezone, timedelta
from contextvars import ContextVar
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session

from . import providers, social_intel, infrastructure_monitoring, provider_usage, financial_monitoring
from .database import SessionLocal
from .models import ResearchMonitor, MonitorCheck, MonitorNotification, AuditEvent, Node
from . import job_queue, job_authorization
from .monitor_operations import failure_backoff_minutes

WORKER_LEASE = ContextVar("atlas_monitor_lease", default=None)

KINDS = {
    'dns-a': ('Domain', 'DNS A records'),
    'dns-aaaa': ('Domain', 'DNS AAAA IPv6 records'),
    'ct-issuance': ('Domain', 'CT certificate issuance observations'),
    'rpki-origin': ('IP Address', 'RIPEstat RPKI route-origin state'),
    'dns-mx': ('Domain', 'DNS MX records'),
    'dns-ns': ('Domain', 'DNS NS records'),
    'github-profile': ('Username', 'GitHub public profile'),
    'gitlab-profile': ('Username', 'GitLab public profile'),
    financial_monitoring.BITCOIN: ('Dataset', 'Bitcoin confirmed address state'),
    financial_monitoring.GLEIF: ('Organization', 'GLEIF reported parent observations'),
    financial_monitoring.SANCTIONS: ('Dataset', 'OpenSanctions candidate designations'),
}
MAX_MONITORS = 20


class MonitorCreate(BaseModel):
    entityId: str = Field(min_length=1, max_length=100)
    kind: Literal['dns-a', 'dns-aaaa', 'dns-mx', 'dns-ns', 'ct-issuance', 'rpki-origin', 'github-profile', 'gitlab-profile',
                  'bitcoin-confirmed-address', 'gleif-parent-observations', 'opensanctions-designations']
    intervalMinutes: int = Field(default=1440, ge=60, le=10080)
    projectVersion: int = Field(ge=1)
    allowRecurringPaid: bool = False


class MonitorState(BaseModel):
    enabled: bool


class MonitorReview(BaseModel):
    reviewed: bool
    expectedReviewed: bool
    expectedRevision: int | None = Field(default=None, ge=0)
    note: str = Field(default='', max_length=500)



def now():
    return datetime.now(timezone.utc)


def aware(value):
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def iso(value):
    v = aware(value)
    return v.isoformat().replace('+00:00', 'Z') if v else None


def normalize_dns(result: object, record: str) -> dict:
    if not isinstance(result, dict):
        raise ValueError('DNS provider returned an unexpected result')
    status = result.get('Status')
    if status != 0:
        # NXDOMAIN and provider errors should not be classified as record deletion.
        raise ValueError(f'DNS response status {status!r}; records not established')
    allowed = {'A': 1, 'AAAA': 28, 'MX': 15, 'NS': 2}[record]
    answers = result.get('Answer') or []
    if not isinstance(answers, list):
        raise ValueError('Unexpected DNS answer format')
    values = []
    for row in answers[:100]:
        if not isinstance(row, dict) or row.get('type') != allowed:
            continue
        val = str(row.get('data', '')).strip().rstrip('.').lower()
        if len(val) > 240 or not val:
            continue
        values.append(val)
    return {'records': sorted(set(values))[:50]}


def normalize_social(result: object, platform: str) -> dict:
    if not isinstance(result, dict) or result.get('status') not in ('found', 'not_found'):
        raise ValueError('Unexpected public profile result')
    # Do not interpret provider restrictions or missing profiles as verified deletions.
    if result['status'] == 'not_found':
        raise ValueError('No public result returned. Account status unknown; no change inferred')
    meta = result.get('metadata') or {}
    account_id = str(meta.get('accountId') or '')
    if not account_id.isdecimal():
        raise ValueError('Provider returned no stable public account ID')
    return {'platform': platform, 'accountId': account_id,
            'username': str(meta.get('username') or '')[:70],
            'displayName': str(meta.get('publicDisplayName') or '')[:130],
            'profileUrl': str(meta.get('profileUrl') or '')[:300]}


def alert_priority(kind: str, change: dict) -> str:
    """Triage importance of a *record change*, never a threat or identity score."""
    if kind.startswith('dns-'):
        return 'high' if change.get('removed') else 'medium'
    modified = change.get('modified') or {}
    if 'accountId' in modified:
        return 'high'  # Stable public identifier changed; requires human verification.
    return 'medium'


def dashboard(db: Session, project_id: str, *, scheduled_enabled: bool) -> dict:
    """Bounded read-only case overview; no provider requests or graph mutation."""
    monitors = db.scalars(select(ResearchMonitor).where(ResearchMonitor.project_id == project_id)
                          .order_by(ResearchMonitor.created_at.desc()).limit(MAX_MONITORS)).all()
    notices = db.scalars(select(MonitorNotification).where(MonitorNotification.project_id == project_id)
                         .order_by(MonitorNotification.created_at.desc()).limit(100)).all()
    checks = db.scalars(select(MonitorCheck).where(MonitorCheck.project_id == project_id)
                        .order_by(MonitorCheck.checked_at.desc()).limit(100)).all()
    check_map = {check.id: check for check in checks}
    monitor_map = {monitor.id: monitor for monitor in monitors}
    health = {'healthy': 0, 'attention': 0, 'paused': 0, 'pending': 0}
    moment = now()
    for monitor in monitors:
        due = aware(monitor.next_due_at)
        if not monitor.enabled:
            category = 'paused'
        elif monitor.status == 'error' or (scheduled_enabled and due is not None and due + timedelta(minutes=15) < moment):
            category = 'attention'
        elif monitor.last_checked_at is None:
            category = 'pending'
        else:
            category = 'healthy'
        health[category] += 1
    # Exact totals are not clipped by the bounded recent-notification list.
    total_unreviewed = db.scalar(select(func.count()).select_from(MonitorNotification).where(
        MonitorNotification.project_id == project_id, MonitorNotification.read.is_(False))) or 0
    grouped = db.execute(select(MonitorNotification.priority, func.count()).where(
        MonitorNotification.project_id == project_id, MonitorNotification.read.is_(False))
        .group_by(MonitorNotification.priority)).all()
    priorities = {'high': 0, 'medium': 0, 'low': 0}
    for priority, count in grouped:
        priorities[priority if priority in priorities else 'medium'] += count
    recent = []
    for notice in notices[:20]:
        check = check_map.get(notice.check_id)
        monitor = monitor_map.get(notice.monitor_id)
        recent.append({**notice_dict(notice), 'kind': monitor.kind if monitor else None,
                       'subjectLabel': monitor.subject_label if monitor else None,
                       'change': check.change if check else None,
                       'checkedAt': iso(check.checked_at) if check else None,
                       'sourceUrl': check.source_url if check else None})
    return {'monitorCount': len(monitors), 'monitorHealth': health,
            'unreviewedCount': total_unreviewed, 'unreviewedPriority': priorities,
            'recentAlerts': recent, 'recentChecks': [check_dict(c) for c in checks[:20]],
            'scheduledEnabled': scheduled_enabled,
            'recentAlertsTruncated': len(notices) > 20,
            'notice': 'Priority reflects record-change review urgency, not threat, ownership, or identity attribution.'}


def snapshot_digest(data: dict):
    raw = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def compute_delta(before: dict | None, after: dict) -> dict:
    if before is None:
        return {'added': [], 'removed': [], 'modified': {}}
    if 'records' in after:
        old, new = set(before.get('records', [])), set(after['records'])
        return {'added': sorted(new - old), 'removed': sorted(old - new), 'modified': {}}
    modified = {key: {'previous': before.get(key), 'current': after.get(key)}
                for key in sorted(set(before) | set(after)) if before.get(key) != after.get(key)}
    return {'added': [], 'removed': [], 'modified': modified}


def cooldown_seconds(kind: str) -> int:
    return financial_monitoring.MIN_INTERVAL * 60 if kind in financial_monitoring.ADAPTERS else 60


def catalog_providers() -> list[dict]:
    items = []
    for kind, (entity_type, label) in KINDS.items():
        item = {'id': kind, 'entityType': entity_type, 'label': label}
        if kind in financial_monitoring.ADAPTERS:
            item.update(minIntervalMinutes=financial_monitoring.MIN_INTERVAL,
                        recurringPaid=kind == financial_monitoring.SANCTIONS,
                        inputHint=financial_monitoring.TARGET_HINTS[kind],
                        unavailableReason=financial_monitoring.unavailable_reason(kind))
        items.append(item)
    return items


async def check_public_record(kind: str, label: str) -> tuple[dict, str]:
    if kind not in KINDS:
        raise ValueError('Unknown monitor kind')
    if kind in financial_monitoring.ADAPTERS:
        return await financial_monitoring.lookup(kind, label)
    if kind in {'ct-issuance', 'rpki-origin'}:
        return await infrastructure_monitoring.lookup(kind, label)
    if kind.startswith('dns-'):
        domain = providers.domain_name(label)
        record = kind.split('-')[1].upper()
        raw = await providers.dns_lookup(domain, record)
        return normalize_dns(raw, record), f'https://dns.google/resolve?name={domain}&type={record}'
    platform = kind.split('-')[0]
    username = social_intel.valid_username(label, platform)
    result = await social_intel.inspect_username(username, platform)
    normalized = normalize_social(result, platform)
    return normalized, normalized['profileUrl']


def monitor_dict(row: ResearchMonitor):
    return {'id': row.id, 'entityId': row.entity_id, 'subjectLabel': row.subject_label, 'kind': row.kind, 'intervalMinutes': row.interval_minutes,
            'enabled': row.enabled, 'status': row.status, 'lastCheckedAt': iso(row.last_checked_at),
            'nextDueAt': iso(row.next_due_at), 'lastError': row.last_error,
            'lastSnapshot': row.last_snapshot, 'createdAt': iso(row.created_at)}


def check_dict(row: MonitorCheck):
    return {'id': row.id, 'monitorId': row.monitor_id, 'status': row.status,
            'checkedAt': iso(row.checked_at), 'baseline': row.baseline,
            'change': row.change, 'sourceUrl': row.source_url, 'error': row.error}


def notice_dict(row: MonitorNotification):
    return {'id': row.id, 'monitorId': row.monitor_id, 'checkId': row.check_id,
            'title': row.title, 'read': row.read, 'createdAt': iso(row.created_at),
            'priority': row.priority or 'medium', 'reviewNote': row.review_note or '',
            'reviewedAt': iso(row.reviewed_at), 'reviewedBy': row.reviewed_by or '',
            'reviewRevision': row.review_revision or 0}


def review_event_dict(row):
    """Read-only, bounded history entry; never infer past reviews."""
    return {'id': row.id, 'notificationId': row.notification_id,
            'revision': row.revision, 'action': row.action,
            'note': row.note or '', 'reviewerId': row.reviewer_id,
            'fromReviewed': row.from_reviewed, 'toReviewed': row.to_reviewed,
            'createdAt': iso(row.created_at)}


def get_monitor(db: Session, project_id: str, monitor_id: str) -> ResearchMonitor:
    m = db.get(ResearchMonitor, monitor_id)
    if not m or m.project_id != project_id:
        raise HTTPException(404, 'Monitor not found in investigation')
    return m


def register(db: Session, project, data: MonitorCreate, *, actor_user_id: str | None = None) -> ResearchMonitor:
    if project.version != data.projectVersion:
        raise HTTPException(409, 'Project changed. Reload before creating a monitor')
    node = next((n for n in project.nodes if n.id == data.entityId), None)
    if not node or node.type != KINDS[data.kind][0]:
        raise HTTPException(422, f'{data.kind} requires a saved {KINDS[data.kind][0]} entity')
    # Validate exact input at registration; never accept arbitrary external URLs.
    if data.kind in financial_monitoring.ADAPTERS:
        financial_monitoring.validate_target(data.kind, node.label)
        if data.intervalMinutes < financial_monitoring.MIN_INTERVAL:
            raise HTTPException(422, 'Financial monitors require at least 24 hours between checks')
        if data.kind == financial_monitoring.SANCTIONS and not data.allowRecurringPaid:
            raise HTTPException(422, 'Explicit consent is required for recurring credit-using lookups')
        reason = financial_monitoring.unavailable_reason(data.kind)
        if reason:
            raise HTTPException(503, reason)
    elif data.kind in {'ct-issuance', 'rpki-origin'}:
        infrastructure_monitoring.valid_target(data.kind, node.label)
        if data.intervalMinutes < 360:
            raise HTTPException(422, 'Infrastructure index checks require at least 6 hours between runs')
    elif data.kind.startswith('dns-'):
        providers.domain_name(node.label)
    else:
        social_intel.valid_username(node.label, data.kind.split('-')[0])
    count = db.scalar(select(func.count()).select_from(ResearchMonitor)
                      .where(ResearchMonitor.project_id == project.id)) or 0
    if count >= MAX_MONITORS:
        raise HTTPException(422, f'Maximum {MAX_MONITORS} monitors per investigation')
    existing = db.scalars(select(ResearchMonitor).where(ResearchMonitor.project_id == project.id,
                        ResearchMonitor.entity_id == node.id, ResearchMonitor.kind == data.kind)).first()
    if existing:
        raise HTTPException(409, 'This entity/provider is already monitored')
    row = ResearchMonitor(id=__import__('uuid').uuid4().hex, project_id=project.id,
                          entity_id=node.id, subject_label=node.label, kind=data.kind,
                          actor_user_id=actor_user_id, interval_minutes=data.intervalMinutes,
                          enabled=True, status='idle', next_due_at=now())
    db.add(row)
    db.add(AuditEvent(operation='monitor_created', project_id=project.id, details=data.kind))
    db.commit()
    return row


def _authorized_monitor(db: Session, m: ResearchMonitor) -> bool:
    if job_authorization.editor_permitted(db, m.project_id, m.actor_user_id):
        return True
    m.enabled = False
    m.status = 'error'
    m.running_since = None
    m.last_error = 'Monitor paused: initiator no longer has editor access'
    job_authorization.audit_stopped(db, m.project_id, 'monitor')
    db.commit()
    return False


def claim(db: Session, monitor_id: str, *, scheduled: bool) -> tuple[str, str] | None:
    m = db.get(ResearchMonitor, monitor_id)
    if not m or (scheduled and not m.enabled):
        return None
    financial = m.kind in financial_monitoring.ADAPTERS
    if financial and (not m.enabled or (m.last_checked_at and
            now() - aware(m.last_checked_at) < timedelta(seconds=cooldown_seconds(m.kind)))):
        return None
    if not _authorized_monitor(db, m):
        return None
    if m.status == 'running':
        # A terminated manual check must not leave a permanent lock. The public
        # provider timeout is <15 s; five minutes is a conservative recovery lease.
        if m.running_since is None or now() - aware(m.running_since) < timedelta(minutes=5):
            return None
        m.status = 'error'
        m.last_error = 'Interrupted check recovered after timeout'
        m.running_since = None
        db.flush()
    if scheduled and (m.next_due_at is None or aware(m.next_due_at) > now()):
        return None
    node = db.get(Node, (m.project_id, m.entity_id))
    if not node or node.type != KINDS[m.kind][0] or node.label != m.subject_label:
        m.enabled = False
        m.status = 'error'
        m.last_error = 'Referenced entity was removed, renamed or changed type; monitor paused'
        db.commit()
        return None
    # Atomic claim for the single-worker embedded scheduler and manual runs.
    statement = update(ResearchMonitor).where(ResearchMonitor.id == m.id, ResearchMonitor.status != 'running')
    if financial:
        statement = statement.where(ResearchMonitor.enabled.is_(True),
                                    ResearchMonitor.last_checked_at == m.last_checked_at)
    res = db.execute(statement.values(status='running', running_since=now(), last_error=''))
    if res.rowcount != 1:
        db.rollback()
        return None
    db.commit()
    return m.kind, node.label


async def run_check(monitor_id: str, *, scheduled: bool = False) -> dict | None:
    with SessionLocal() as db:
        claimed = claim(db, monitor_id, scheduled=scheduled)
    if claimed is None:
        return None
    kind, label = claimed
    result, source_url, error = None, '', ''
    try:
        # Operation budgets are deployment-wide and atomically reserved before
        # network calls. A blocked or failed run never erases its old baseline.
        if kind in financial_monitoring.ADAPTERS:
            error = financial_monitoring.unavailable_reason(kind)
            if not error:
                provider_usage.reserve(financial_monitoring.provider_for(kind))
                result, source_url = await check_public_record(kind, label)
        else:
            usage_provider = ('crtsh' if kind == 'ct-issuance' else
                              'ripestat' if kind == 'rpki-origin' else
                              'dns' if kind.startswith('dns-') else kind.split('-')[0])
            provider_usage.reserve(usage_provider)
            result, source_url = await check_public_record(kind, label)
    except Exception as exc:
        # Do not leak queried identifiers or third-party response bodies into errors.
        error = f'{type(exc).__name__}: public provider check unsuccessful'[:200]
    with SessionLocal() as db:
        m = db.get(ResearchMonitor, monitor_id)
        if m is None:
            return None
        if not _authorized_monitor(db, m):
            return None  # A revoked user cannot publish a post-revocation result.
        lease = WORKER_LEASE.get()
        if lease is not None and not job_queue.owned(db, target_id=monitor_id, kind='monitor', token=lease):
            # A worker whose lease expired must not publish an obsolete result.
            return None
        previous = m.last_snapshot
        if result is not None and kind == 'ct-issuance':
            # A capped public CT search can omit older certificates. Preserve
            # earlier observations to avoid false "certificate removed" alerts.
            try:
                result = infrastructure_monitoring.merge_ct(previous, result)
            except ValueError:
                result = None
                error = 'CT cumulative history limit or snapshot validation; manual review required'
        if result is not None and kind == financial_monitoring.SANCTIONS:
            try:
                result = financial_monitoring.merge_designations(previous, result)
            except ValueError:
                result = None
                error = 'Designation observation limit reached; manual review required'
        # Optional bounded backoff on consecutive provider failures; inspect only
        # prior immutable checks, before inserting this run's new history row.
        consecutive_failures = 1
        if result is None and os.getenv('ATLAS_MONITOR_RETRY_BACKOFF', '0') == '1':
            previous_states = db.scalars(select(MonitorCheck.status).where(
                MonitorCheck.project_id == m.project_id,
                MonitorCheck.monitor_id == m.id).order_by(
                MonitorCheck.checked_at.desc(), MonitorCheck.id.desc()).limit(8)).all()
            for previous_status in previous_states:
                if previous_status != 'error':
                    break
                consecutive_failures += 1
        baseline = previous is None
        change = compute_delta(previous, result) if result is not None else {'added':[], 'removed':[], 'modified':{}}
        changed = result is not None and not baseline and snapshot_digest(result) != m.last_hash
        status = 'error' if result is None else ('baseline' if baseline else ('changed' if changed else 'unchanged'))
        c = MonitorCheck(id=__import__('uuid').uuid4().hex, monitor_id=m.id,
                         project_id=m.project_id, status=status, checked_at=now(), baseline=baseline,
                         change=change, source_url=source_url, error=error)
        db.add(c)
        m.status = 'idle' if result is not None else 'error'
        m.running_since = None
        m.last_checked_at = now()
        m.last_error = error
        # Successful reads refresh the baseline; transient errors never erase it.
        if result is not None:
            m.last_snapshot = result
            m.last_hash = snapshot_digest(result)
        retry_minutes = m.interval_minutes
        if result is None:
            retry_minutes = (failure_backoff_minutes(m.interval_minutes, consecutive_failures)
                             if os.getenv('ATLAS_MONITOR_RETRY_BACKOFF', '0') == '1'
                             else max(60, m.interval_minutes))
        m.next_due_at = now() + timedelta(minutes=retry_minutes)
        if changed:
            db.add(MonitorNotification(id=__import__('uuid').uuid4().hex,
                    project_id=m.project_id, monitor_id=m.id, check_id=c.id,
                    title=f'Public {KINDS[m.kind][1]} changed · {m.subject_label}'[:200],
                    priority=alert_priority(m.kind, change), read=False, created_at=now()))
        db.add(AuditEvent(operation='monitor_check', project_id=m.project_id, details=status))
        db.commit()
        return {'monitorId': m.id, 'status': status, 'check': check_dict(c), 'changed': bool(changed)}


async def scheduler(stop: asyncio.Event):
    """Embedded, opt-in scheduler. One Uvicorn worker only; no distributed claims."""
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                due = db.scalars(select(ResearchMonitor.id).where(
                    ResearchMonitor.enabled.is_(True), ResearchMonitor.status != 'running',
                    ResearchMonitor.next_due_at <= now()).order_by(ResearchMonitor.next_due_at).limit(3)).all()
            for ident in due:
                if stop.is_set():
                    break
                await run_check(ident, scheduled=True)
        except Exception:
            # A DB outage must not kill the scheduler; errors appear in logs.
            import logging
            logging.getLogger('atlas.monitoring').exception('Monitoring poll failed')
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            pass


def recover_interrupted(db: Session):
    rows = db.scalars(select(ResearchMonitor).where(ResearchMonitor.status == 'running')).all()
    for row in rows:
        row.status = 'error';row.last_error = 'Server restarted during prior check';row.running_since = None;row.next_due_at = now() + timedelta(minutes=60)
    if rows:
        db.commit()
