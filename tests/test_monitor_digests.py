"""v0.33.2: monitoring policy, frozen digest, source integrity and isolation."""
from datetime import datetime, timedelta, timezone
import copy

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import AuditEvent, MonitorCheck, MonitorNotification, Project, ResearchMonitor
from app import monitor_digests as d

MOMENT = datetime(2026, 11, 8, 15, 0, tzinfo=timezone.utc)


def frozen_utc(value=None):
    """Freeze the clock while interpreting naive SQLite timestamps as UTC."""
    if value is None:
        return MOMENT
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "digests.db"}')
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as session:
        session.add_all([Project(id='p1', title='One', version=1),
                         Project(id='p2', title='Two', version=1)])
        session.commit()
        yield session
    engine.dispose()


def add_alert(db, project_id='p1', *, prefix='a', priority='medium', reviewed=False,
              age_hours=1, change=None):
    mid, cid, nid = ('m'+prefix, 'c'+prefix, 'n'+prefix)
    db.add(ResearchMonitor(id=mid, project_id=project_id, entity_id='node',
        kind='dns-a', subject_label='example.net', interval_minutes=60,
        enabled=True, status='idle'))
    db.flush()
    db.add(MonitorCheck(id=cid, project_id=project_id, monitor_id=mid,
        status='changed', checked_at=MOMENT-timedelta(hours=age_hours),
        change=change or {'added': ['192.0.2.1']}, source_url='https://dns.google/resolve',
        baseline=False, error=''))
    db.flush()
    db.add(MonitorNotification(id=nid, project_id=project_id, monitor_id=mid,
        check_id=cid, title='DNS record changed', read=reviewed,
        priority=priority, created_at=MOMENT-timedelta(hours=age_hours)))
    db.commit()
    return nid


def update(db, revision=0, minimum='high', reviewed=False, lookback=7, max_items=50):
    return d.change_policy(db, 'p1', d.PolicyUpdate(expectedRevision=revision,
        minimumPriority=minimum, includeReviewed=reviewed, lookbackDays=lookback,
        maxItems=max_items), actor='analyst-one')


def test_sqlite_naive_utc_timestamp_is_not_reinterpreted_as_local_time():
    naive_utc = datetime(2026, 11, 8, 15, 0)
    assert d.iso(naive_utc) == '2026-11-08T15:00:00Z'


def test_default_policy_and_empty_preview_are_read_only(db):
    policy = d.current_policy(db, 'p1')
    assert policy == {'revision': 0, 'minimumPriority': 'medium', 'includeReviewed': False,
                      'lookbackDays': 7, 'maxItems': 50, 'updatedAt': None}
    result = d.build_preview(db, 'p1', moment=MOMENT)
    assert result['snapshot']['items'] == []
    assert result['snapshot']['matchedTotal'] == 0
    assert result['snapshotSha256'] == d.digest_sha(result['snapshot'])
    assert not db.new and not db.dirty


def test_policy_filters_priority_reviewed_and_case(db):
    add_alert(db, prefix='a', priority='low')
    add_alert(db, prefix='b', priority='high')
    add_alert(db, prefix='c', priority='high', reviewed=True)
    add_alert(db, 'p2', prefix='outside', priority='high')
    current = d.build_preview(db, 'p1', moment=MOMENT)['snapshot']
    assert [i['notificationId'] for i in current['items']] == ['nb']
    result = update(db)
    assert result['revision'] == 1
    assert d.build_preview(db, 'p1', moment=MOMENT)['snapshot']['selectedCount'] == 1
    update(db, revision=1, reviewed=True)
    assert sorted(i['notificationId'] for i in d.build_preview(db, 'p1', moment=MOMENT)['snapshot']['items']) == ['nb', 'nc']
    assert d.build_preview(db, 'p2', moment=MOMENT)['snapshot']['selectedCount'] == 1


def test_policy_rejects_stale_revision(db):
    update(db)
    with pytest.raises(HTTPException) as error:
        update(db, revision=0)
    assert error.value.status_code == 409
    assert d.current_policy(db, 'p1')['revision'] == 1


def test_policy_input_validation(db):
    for fields in ({'minimumPriority':'critical'}, {'lookbackDays':99}, {'maxItems':9999}):
        with pytest.raises(Exception):
            d.PolicyUpdate.model_validate({'expectedRevision':0,'minimumPriority':'high',
                'includeReviewed':False,'lookbackDays':7,'maxItems':50,**fields})


def test_lookback_excludes_old_alerts(db):
    add_alert(db, prefix='old', age_hours=10*24, priority='high')
    add_alert(db, prefix='new', age_hours=1, priority='high')
    assert d.build_preview(db, 'p1', moment=MOMENT)['snapshot']['matchedTotal'] == 1
    update(db, minimum='low', lookback=14)
    assert d.build_preview(db, 'p1', moment=MOMENT)['snapshot']['matchedTotal'] == 2


def test_issue_requires_fresh_policy_and_digest(db, monkeypatch):
    add_alert(db, priority='high')
    preview = d.build_preview(db, 'p1', moment=MOMENT)
    # At the test moment's UTC day, issue() evaluates against the real day; freeze it.
    monkeypatch.setattr(d, 'utc', frozen_utc)
    try:
        with pytest.raises(HTTPException) as error:
            d.issue(db,'p1',d.DigestIssue(expectedPolicyRevision=0,
                expectedDigestSha256='f'*64,idempotencyKey='sample-key-123456789'), 'analyst-one')
        assert error.value.status_code == 409
        update(db)
        with pytest.raises(HTTPException) as error:
            d.issue(db,'p1',d.DigestIssue(expectedPolicyRevision=0,
                expectedDigestSha256=preview['snapshotSha256'],idempotencyKey='sample-key-123456789'), 'analyst-one')
        assert error.value.status_code == 409
    finally:
        pass


def test_issue_idempotence_audit_and_frozen_source(db, monkeypatch):
    monkeypatch.setattr(d, 'utc', frozen_utc)
    add_alert(db, priority='high')
    preview = d.build_preview(db, 'p1')
    req = d.DigestIssue(expectedPolicyRevision=0,
        expectedDigestSha256=preview['snapshotSha256'], idempotencyKey='unique-digest-key-001')
    first = d.issue(db,'p1',req,'analyst-one')
    second = d.issue(db,'p1',req,'analyst-one')
    third = d.issue(db,'p1',d.DigestIssue(expectedPolicyRevision=0,
        expectedDigestSha256=preview['snapshotSha256'], idempotencyKey='unique-digest-key-002'),'analyst-two')
    assert first == second == third
    assert db.scalar(select(func.count()).select_from(d.MonitoringDigestEdition)) == 1
    assert db.scalar(select(func.count()).select_from(AuditEvent).where(
        AuditEvent.operation=='monitor_digest_issued')) == 1
    row = d.get_edition(db,'p1',first['id'])
    assert row.snapshot['items'][0]['sourceUrl']=='https://dns.google/resolve'
    assert row.snapshot['items'][0]['notificationId']=='na'
    assert len(row.snapshot['items'][0]['changeSha256']) == 64
    original = copy.deepcopy(row.snapshot)
    db.query(MonitorNotification).filter_by(project_id='p1').delete()
    db.query(MonitorCheck).filter_by(project_id='p1').delete()
    db.commit()
    assert d.get_edition(db,'p1',first['id']).snapshot == original


def test_issue_rejects_reused_key_for_different_digest(db, monkeypatch):
    monkeypatch.setattr(d, 'utc', frozen_utc)
    add_alert(db,priority='high')
    old = d.build_preview(db,'p1')
    key='unique-digest-key-003'
    d.issue(db,'p1',d.DigestIssue(expectedPolicyRevision=0,
        expectedDigestSha256=old['snapshotSha256'], idempotencyKey=key),'analyst-one')
    update(db)
    new=d.build_preview(db,'p1')
    with pytest.raises(HTTPException) as error:
        d.issue(db,'p1',d.DigestIssue(expectedPolicyRevision=1,
            expectedDigestSha256=new['snapshotSha256'], idempotencyKey=key),'analyst-one')
    assert error.value.status_code==409


def test_issued_digest_integrity_and_cross_case_scoping(db, monkeypatch):
    monkeypatch.setattr(d, 'utc', frozen_utc)
    add_alert(db,priority='high')
    pre=d.build_preview(db,'p1')
    issued=d.issue(db,'p1',d.DigestIssue(expectedPolicyRevision=0,
       expectedDigestSha256=pre['snapshotSha256'],idempotencyKey='unique-digest-key-004'),'analyst-one')
    with pytest.raises(HTTPException) as error:
        d.get_edition(db,'p2',issued['id'])
    assert error.value.status_code == 404
    row=d.get_edition(db,'p1',issued['id'])
    damaged=dict(row.snapshot);damaged['dateUtc']='2010-01-01'
    row.snapshot=damaged;db.commit()
    with pytest.raises(HTTPException) as error:
        d.get_edition(db,'p1',issued['id'])
    assert error.value.status_code == 409


def test_digest_changes_with_alert_review_revision(db):
    add_alert(db,priority='high')
    before=d.build_preview(db,'p1',moment=MOMENT)
    note=db.get(MonitorNotification,'na')
    note.review_revision=1
    db.commit()
    after=d.build_preview(db,'p1',moment=MOMENT)
    assert after['snapshotSha256']!=before['snapshotSha256']


def test_bounded_items_flagged_in_snapshot(db):
    for index in range(12):
        add_alert(db,prefix=str(index),priority='high')
    update(db,max_items=10)
    result=d.build_preview(db,'p1',moment=MOMENT)['snapshot']
    assert result['selectedCount']==10
    assert result['matchedTotal']==12
    assert result['truncated'] is True
    assert len(result['recurringGroups'])<=10


def test_markdown_has_provenance_and_safe_text(db):
    add_alert(db,priority='high')
    snap=d.build_preview(db,'p1',moment=MOMENT)['snapshot']
    snap['items'][0]['title']='Fake \n# injection [link](javascript:bad)'
    sha=d.digest_sha(snap)
    output=d.markdown(snap,sha)
    assert sha in output and 'Source URL (as recorded)' in output
    assert '\n# injection' not in output and '\\# injection' in output
    assert 'not independent source verification' in output


def test_recurrence_groups_same_monitor_and_change(db):
    add_alert(db,prefix='a',priority='high')
    # Reuse the same monitor with a new check and alert.
    db.add(MonitorCheck(id='c2',project_id='p1',monitor_id='ma',status='changed',
        checked_at=MOMENT-timedelta(hours=2),change={'added':['192.0.2.1']},source_url='https://dns.google'))
    db.flush()
    db.add(MonitorNotification(id='n2',project_id='p1',monitor_id='ma',check_id='c2',
        title='DNS record changed',priority='high',created_at=MOMENT-timedelta(hours=2)))
    db.commit()
    snapshot=d.build_preview(db,'p1',moment=MOMENT)['snapshot']
    assert snapshot['selectedCount']==2
    assert len(snapshot['recurringGroups'])==1
    assert snapshot['recurringGroups'][0]['occurrences']==2
