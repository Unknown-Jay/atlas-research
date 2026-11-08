"""v0.33.0 read-only monitoring operations and recurring-change analysis.

All queries are investigation-scoped. Recurrence grouping is presentation-only:
original alerts, reviews, citations, and graph approvals remain distinct.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import BackgroundJob, MonitorCheck, MonitorNotification, ResearchMonitor, ServiceHeartbeat

MAX_MONITORS = 20
MAX_ALERT_SAMPLE = 300
HEARTBEAT_STALE_SECONDS = 180


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _iso(value: datetime | None) -> str | None:
    actual = _aware(value)
    return actual.isoformat().replace('+00:00', 'Z') if actual is not None else None


def _state(monitor: ResearchMonitor, *, now: datetime, scheduled_enabled: bool) -> str:
    if not monitor.enabled:
        return 'paused'
    if monitor.status == 'running':
        since = _aware(monitor.running_since)
        return 'stalled' if since is None or since + timedelta(minutes=5) < now else 'running'
    if monitor.status == 'error':
        return 'attention'
    due = _aware(monitor.next_due_at)
    if scheduled_enabled and due is not None and due + timedelta(minutes=15) < now:
        return 'overdue'
    if monitor.last_checked_at is None:
        return 'pending'
    return 'healthy'


def failure_backoff_minutes(interval_minutes: int, consecutive_errors: int) -> int:
    """Bounded schedule for failures; no additional provider attempts are made here."""
    if not 60 <= interval_minutes <= 10080:
        raise ValueError('Monitor interval is outside permitted bounds')
    if consecutive_errors < 1:
        raise ValueError('A failure streak must be positive')
    return min(10080, interval_minutes * 2 ** min(consecutive_errors - 1, 3))


def overview(db: Session, project_id: str, *, scheduled_enabled: bool,
             external_mode: bool, moment: datetime | None = None) -> dict:
    """A bounded, read-only operational report for one authorized investigation."""
    current = _aware(moment) if moment is not None else datetime.now(timezone.utc)
    start24 = current - timedelta(hours=24)
    start7 = current - timedelta(days=7)
    monitors = db.scalars(select(ResearchMonitor).where(
        ResearchMonitor.project_id == project_id).order_by(
        ResearchMonitor.created_at.desc(), ResearchMonitor.id).limit(MAX_MONITORS + 1)).all()
    monitor_truncated = len(monitors) > MAX_MONITORS
    monitors = monitors[:MAX_MONITORS]

    daily = { (current.date() - timedelta(days=6 - index)).isoformat():
              {'date': (current.date() - timedelta(days=6 - index)).isoformat(),
               'checks': 0, 'errors': 0, 'changes': 0} for index in range(7) }
    # Aggregation is performed by the database, not by loading unbounded history.
    counts24 = {}
    for mid, status, count in db.execute(select(
            MonitorCheck.monitor_id, MonitorCheck.status, func.count()).where(
            MonitorCheck.project_id == project_id, MonitorCheck.checked_at >= start24)
            .group_by(MonitorCheck.monitor_id, MonitorCheck.status)):
        counts24.setdefault(mid, {})[status] = count

    for date_value, status, count in db.execute(select(
            func.date(MonitorCheck.checked_at), MonitorCheck.status, func.count()).where(
            MonitorCheck.project_id == project_id, MonitorCheck.checked_at >= start7)
            .group_by(func.date(MonitorCheck.checked_at), MonitorCheck.status)):
        # SQL backends may return date objects or strings.
        day = str(date_value)[:10]
        if day in daily:
            daily[day]['checks'] += count
            if status == 'error':
                daily[day]['errors'] += count
            if status == 'changed':
                daily[day]['changes'] += count

    statuses = {'healthy': 0, 'attention': 0, 'overdue': 0, 'stalled': 0,
                'running': 0, 'pending': 0, 'paused': 0}
    per_monitor = []
    for m in monitors:
        status = _state(m, now=current, scheduled_enabled=scheduled_enabled)
        statuses[status] += 1
        recent = db.scalars(select(MonitorCheck.status).where(
            MonitorCheck.project_id == project_id, MonitorCheck.monitor_id == m.id)
            .order_by(MonitorCheck.checked_at.desc(), MonitorCheck.id.desc()).limit(8)).all()
        failures = 0
        for state in recent:
            if state != 'error':
                break
            failures += 1
        counts = counts24.get(m.id, {})
        per_monitor.append({
            'id': m.id, 'kind': m.kind, 'subjectLabel': m.subject_label,
            'enabled': bool(m.enabled), 'state': status,
            'lastCheckedAt': _iso(m.last_checked_at), 'nextDueAt': _iso(m.next_due_at),
            'checks24h': sum(counts.values()), 'errors24h': counts.get('error', 0),
            'changes24h': counts.get('changed', 0),
            'consecutiveErrors': failures, 'errorStreakTruncated': failures == 8,
        })

    # Group *observations*, not alert records: reviews and citations remain separate.
    notice_rows = db.execute(select(MonitorNotification, MonitorCheck).join(
        MonitorCheck, MonitorCheck.id == MonitorNotification.check_id).where(
        MonitorNotification.project_id == project_id, MonitorCheck.project_id == project_id,
        MonitorNotification.created_at >= start7)
        .order_by(MonitorNotification.created_at.desc(), MonitorNotification.id.desc())
        .limit(MAX_ALERT_SAMPLE + 1)).all()
    alerts_truncated = len(notice_rows) > MAX_ALERT_SAMPLE
    groups = {}
    for notice, check in notice_rows[:MAX_ALERT_SAMPLE]:
        canonical = json.dumps(check.change or {}, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
        digest = hashlib.sha256((notice.monitor_id + '\0' + canonical).encode('utf-8')).hexdigest()
        if digest not in groups:
            groups[digest] = {'fingerprint': digest, 'monitorId': notice.monitor_id,
                              'latestNotificationId': notice.id,
                              'title': notice.title, 'priority': notice.priority or 'medium',
                              'totalOccurrences': 0, 'unreviewedOccurrences': 0,
                              'firstSeenAt': _iso(notice.created_at), 'lastSeenAt': _iso(notice.created_at)}
        group = groups[digest]
        group['totalOccurrences'] += 1
        if not notice.read:
            group['unreviewedOccurrences'] += 1
        # Latest-first query: the first row is the last occurrence.
        group['firstSeenAt'] = _iso(notice.created_at)
        if (notice.priority or 'medium') == 'high':
            group['priority'] = 'high'
    ordered_groups = sorted(groups.values(), key=lambda x: (
        -int(x['unreviewedOccurrences'] > 0),
        -{'high': 3, 'medium': 2, 'low': 1}.get(x['priority'], 2),
        -x['totalOccurrences'], x['fingerprint']))

    jobs = {key: count for key, count in db.execute(select(
        BackgroundJob.status, func.count()).where(
        BackgroundJob.project_id == project_id, BackgroundJob.kind == 'monitor')
        .group_by(BackgroundJob.status))}
    # Recovery diagnostics are strictly read-only and scoped to this case.
    # An expired lease is a warning, not proof that a job failed or was retried.
    # Never automatically reclaim or replay a job from the dashboard.
    due = BackgroundJob.available_at <= current
    overdue = BackgroundJob.available_at < current - timedelta(minutes=5)
    stale_lease = BackgroundJob.lease_until < current
    scope = (BackgroundJob.project_id == project_id, BackgroundJob.kind == 'monitor')
    def _count(*filters) -> int:
        return int(db.scalar(select(func.count()).select_from(BackgroundJob).where(
            *scope, *filters)) or 0)
    queue_recovery = {
        'readyQueued': _count(BackgroundJob.status == 'queued', due),
        'overdueQueued': _count(BackgroundJob.status == 'queued', overdue),
        'delayedRetries': _count(BackgroundJob.status == 'queued',
                                 BackgroundJob.attempts > 0,
                                 BackgroundJob.available_at > current),
        'expiredLeases': _count(BackgroundJob.status.in_(('running', 'leased')),
                                 BackgroundJob.lease_owner.is_not(None),
                                 BackgroundJob.lease_until.is_not(None), stale_lease),
        'activeLeases': _count(BackgroundJob.status.in_(('running', 'leased')),
                                BackgroundJob.lease_owner.is_not(None),
                                BackgroundJob.lease_until >= current),
    }
    heartbeats = {}
    if not external_mode:
        heartbeats = {role: {'status': 'embedded', 'lastSeenAt': None}
                      for role in ('worker', 'scheduler')}
    else:
        found = {h.role: h for h in db.scalars(select(ServiceHeartbeat).where(
            ServiceHeartbeat.role.in_(['worker', 'scheduler'])))}
        for role in ('worker', 'scheduler'):
            row = found.get(role)
            last = _aware(row.updated_at) if row is not None else None
            state = ('unreported' if last is None else
                     'current' if last >= current - timedelta(seconds=HEARTBEAT_STALE_SECONDS) else 'stale')
            heartbeats[role] = {'status': state, 'lastSeenAt': _iso(last)}

    return {
        'periodHours': 24, 'recurrenceDays': 7, 'asOf': _iso(current),
        'monitorHealth': statuses, 'monitorCount': len(monitors),
        'monitorListTruncated': monitor_truncated, 'monitors': per_monitor,
        'dailyChecks': list(daily.values()), 'backgroundJobs': jobs,
        'queueRecovery': queue_recovery,
        'serviceHeartbeats': heartbeats,
        'alertGroups': ordered_groups[:30], 'alertGroupsTruncated': alerts_truncated or len(groups) > 30,
        'sampledAlerts': min(len(notice_rows), MAX_ALERT_SAMPLE),
        'scheduledEnabled': scheduled_enabled,
        'notice': ('Operational indicators and repeated public-record differences only. '
                   'No threat, identity or ownership inference. Each alert and its independent '
                   'review/evidence history remain intact; recurrence grouping is read-only.'),
    }
