"""v0.33.0 operational intelligence: bounded, scoped, read-only monitoring."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import BackgroundJob, MonitorCheck, MonitorNotification, Project, ResearchMonitor, ServiceHeartbeat
from app import monitor_operations as ops


AT = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "operations.db"}')
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        for pid in ('p1', 'p2'):
            db.add(Project(id=pid, title='Case ' + pid, version=1))
        db.commit()
        yield db
    engine.dispose()


def monitor(db, mid, pid='p1', **overrides):
    data = {'id': mid, 'project_id': pid, 'entity_id': 'node', 'subject_label': 'example.org',
            'kind': 'dns-a', 'interval_minutes': 60, 'enabled': True,
            'status': 'idle', 'last_checked_at': AT - timedelta(minutes=2),
            'next_due_at': AT + timedelta(hours=1)}
    data.update(overrides)
    row = ResearchMonitor(**data)
    db.add(row)
    db.flush()
    return row


def check(db, cid, mid, pid='p1', *, status='changed', change=None, age_hours=1):
    c = MonitorCheck(id=cid, project_id=pid, monitor_id=mid,
                     status=status, checked_at=AT-timedelta(hours=age_hours),
                     baseline=False, change=change or {}, source_url='https://example.org', error='')
    db.add(c)
    db.flush()
    return c


def alert(db, aid, mid, cid, pid='p1', *, read=False, priority='medium', age_hours=1):
    row = MonitorNotification(id=aid, project_id=pid, monitor_id=mid, check_id=cid,
                              title='Record difference', priority=priority, read=read,
                              created_at=AT-timedelta(hours=age_hours))
    db.add(row)
    db.flush()
    return row


def test_empty_case_and_no_writes(session):
    db = session
    before = db.scalar(select(func.count()).select_from(MonitorCheck))
    report = ops.overview(db, 'p1', scheduled_enabled=True, external_mode=True, moment=AT)
    assert report['monitorCount'] == 0
    assert report['monitors'] == report['alertGroups'] == []
    assert report['serviceHeartbeats']['worker']['status'] == 'unreported'
    assert len(report['dailyChecks']) == 7
    assert db.scalar(select(func.count()).select_from(MonitorCheck)) == before
    assert not db.new and not db.dirty


def test_health_reliability_recurring_changes_and_case_isolation(session):
    db = session
    monitor(db, 'm1')
    monitor(db, 'm2', status='error')
    monitor(db, 'm3', next_due_at=AT-timedelta(hours=1))
    monitor(db, 'm4', enabled=False)
    monitor(db, 'm5', last_checked_at=None)
    monitor(db, 'm6', status='running', running_since=AT-timedelta(minutes=10))
    monitor(db, 'outside', 'p2')
    signature = {'removed': ['192.0.2.1'], 'added': ['192.0.2.2'], 'modified': {}}
    check(db, 'c1', 'm1', change=signature, age_hours=1)
    check(db, 'c2', 'm1', change=dict(signature), age_hours=3)
    check(db, 'c3', 'm2', status='error', age_hours=1)
    check(db, 'c4', 'm2', status='error', age_hours=3)
    check(db, 'c5', 'm2', status='unchanged', age_hours=4)
    check(db, 'outside-check', 'outside', 'p2', change=signature)
    alert(db, 'a1', 'm1', 'c1', priority='high', age_hours=1)
    alert(db, 'a2', 'm1', 'c2', read=True, age_hours=3)
    alert(db, 'outside-alert', 'outside', 'outside-check', 'p2')
    db.add(ServiceHeartbeat(role='worker', instance_id='should-not-appear', updated_at=AT-timedelta(seconds=30)))
    db.add(ServiceHeartbeat(role='scheduler', instance_id='other-secret-id', updated_at=AT-timedelta(hours=1)))
    db.add(BackgroundJob(id='job', project_id='p1', kind='monitor', target_id='m1', status='queued'))
    db.commit()
    report = ops.overview(db, 'p1', scheduled_enabled=True, external_mode=True, moment=AT)
    assert report['monitorCount'] == 6
    assert report['monitorHealth'] == {'healthy':1, 'attention':1, 'overdue':1, 'stalled':1,
                                       'running':0, 'pending':1, 'paused':1}
    assert report['serviceHeartbeats']['worker']['status'] == 'current'
    assert report['serviceHeartbeats']['scheduler']['status'] == 'stale'
    assert report['backgroundJobs'] == {'queued': 1}
    assert 'should-not-appear' not in str(report) and 'other-secret-id' not in str(report)
    assert len(report['alertGroups']) == 1
    group=report['alertGroups'][0]
    assert group['totalOccurrences'] == 2 and group['unreviewedOccurrences'] == 1
    assert group['priority'] == 'high'
    assert group['latestNotificationId'] == 'a1'
    assert report['sampledAlerts'] == 2
    m2=next(x for x in report['monitors'] if x['id']=='m2')
    assert m2['consecutiveErrors'] == 2 and m2['errors24h'] == 2
    assert sum(day['changes'] for day in report['dailyChecks']) == 2
    assert sum(day['errors'] for day in report['dailyChecks']) == 2
    assert not db.new and not db.dirty
    other=ops.overview(db, 'p2', scheduled_enabled=True, external_mode=True, moment=AT)
    assert other['monitorCount'] == 1 and other['sampledAlerts'] == 1
    assert other['alertGroups'][0]['totalOccurrences'] == 1


def test_scheduling_disabled_is_not_overdue(session):
    monitor(session, 'm1', next_due_at=AT-timedelta(hours=4))
    session.commit()
    result = ops.overview(session, 'p1', scheduled_enabled=False, external_mode=False, moment=AT)
    assert result['monitors'][0]['state'] == 'healthy'
    assert result['serviceHeartbeats']['worker']['status'] == 'embedded'


def test_recurring_same_change_is_not_cross_monitor_or_different_change(session):
    monitor(session, 'a')
    monitor(session, 'b')
    for index,(mid,chg) in enumerate([('a',{'added':['one']}),('a',{'added':['two']}),('b',{'added':['one']})]):
        ident=str(index)
        check(session, 'check'+ident, mid, change=chg)
        alert(session, 'alert'+ident, mid, 'check'+ident)
    session.commit()
    report=ops.overview(session,'p1',scheduled_enabled=True,external_mode=False,moment=AT)
    assert len(report['alertGroups']) == 3


@pytest.mark.parametrize('interval,errors,expected',[
    (60,1,60),(60,2,120),(60,3,240),(60,6,480),
    (1440,3,5760),(10080,4,10080),
])
def test_backoff_is_bounded(interval,errors,expected):
    assert ops.failure_backoff_minutes(interval,errors) == expected


def test_backoff_rejects_invalid_values():
    for args in [(59,1), (10081,1), (60,0)]:
        with pytest.raises(ValueError):
            ops.failure_backoff_minutes(*args)
