"""v0.32.3 review workflow: frozen citations, separation of duties, immutable edition."""
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import AuditEvent, CaseSource, Project
from app import intelligence_briefings as reports
from app import briefing_collaboration as collab


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "collab.db"}')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            Project(id='case-A', title='Case A', version=3, is_demo=False),
            Project(id='case-B', title='Case B', version=2, is_demo=False),
            CaseSource(id='src-A', project_id='case-A', title='Public record',
                       url='https://example.org', citation='A record', notes='',
                       entity_ids=[], observed_at='2026-11-08',
                       created_at=datetime.now(timezone.utc)),
            CaseSource(id='src-B', project_id='case-B', title='Private record',
                       url='https://example.org', citation='Another record', notes='',
                       entity_ids=[], observed_at='2026-11-08',
                       created_at=datetime.now(timezone.utc))])
        db.commit()
    yield engine
    engine.dispose()


def draft(**changes):
    data = {'expectedProjectVersion': 3, 'title': 'Reviewed assessment of case A',
            'executiveSummary': 'The record is preserved, while its meaning remains subject to analyst verification.',
            'analyticalLimitations': 'A second independent source has not yet confirmed the underlying attribution.',
            'findings': [{'statement': 'An analyst observed the recorded entry and its unverified description.',
                          'confidence': 'low', 'sourceRefs': ['source:src-A']}]}
    return reports.BriefingDraft(**{**data, **changes})


def create(db, key='collaborative-once-001', draft_data=None, actor='alice'):
    value = draft_data or draft()
    digest = reports.preview(db, 'case-A', value)['sha256']
    return collab.create(db, 'case-A', collab.CreateReviewDraft(
        draft=value, previewSha256=digest, clientRequestId=key), actor)


def error(code, action):
    with pytest.raises(HTTPException) as exc:
        action()
    assert exc.value.status_code == code, exc.value.detail


def action(revision):
    return collab.RevisionAction(expectedRevision=revision)


def review(revision, decision='approve', note='I independently checked this evidence and its limitations.'):
    return collab.ReviewDecision(expectedRevision=revision, decision=decision, note=note)


def test_create_read_idempotency_and_scoped_history(engine):
    with Session(engine) as db:
        original = create(db)
        assert original['status'] == 'draft' and original['revision'] == 1
        assert create(db) == original
        assert len(collab.list_drafts(db, 'case-A')) == 1
        assert collab.list_drafts(db, 'case-B') == []
        detail = collab.get_draft(db, 'case-A', original['id'])
        assert detail['draft']['title'] == draft().title
        assert [(event['action'], event['revision']) for event in detail['events']] == [('created', 1)]
        assert db.scalar(select(func.count()).select_from(reports.IntelligenceBriefing)) == 0
        error(404, lambda: collab.get_draft(db, 'case-B', original['id']))
        error(409, lambda: create(db, actor='bob'))
        error(403, lambda: create(db, key='legacy-request-0001', actor='legacy'))


def test_review_is_independent_and_publication_atomic_and_idempotent(engine):
    with Session(engine) as db:
        created = create(db)
        sid = created['id']
        error(409, lambda: collab.publish(db, 'case-A', sid, 1, 'alice'))
        submitted = collab.submit(db, 'case-A', sid, 1, 'alice')
        error(403, lambda: collab.decide(db, 'case-A', sid, review(2), 'alice'))
        error(409, lambda: collab.decide(db, 'case-A', sid, review(1), 'bob'))
        commented = collab.comment(db, 'case-A', sid, collab.ReviewComment(
            expectedRevision=2, note='The attached evidence has an unresolved provenance limitation.'), 'bob')
        assert commented['revision'] == 3
        approved = collab.decide(db, 'case-A', sid, review(3), 'bob')
        assert approved['status'] == 'approved' and approved['approvedBy'] == 'bob'
        error(409, lambda: collab.update(db, 'case-A', sid, collab.UpdateReviewDraft(
            expectedRevision=4, draft=draft(), previewSha256=created['previewSha256']), 'alice'))
        published = collab.publish(db, 'case-A', sid, approved['revision'], 'alice')
        assert published['reviewDraftId'] == sid and published['immutable']
        assert collab.publish(db, 'case-A', sid, 4, 'alice')['id'] == published['id']
        error(409, lambda: collab.publish(db, 'case-A', sid, 4, 'bob'))
        edition = reports.get_edition(db, 'case-A', published['id'])
        stamp = edition['snapshot']['publicationReview']
        assert stamp['approvedBy'] == 'bob'
        assert stamp['originalPreviewSha256'] == created['previewSha256']
        assert edition['sha256'] != created['previewSha256']
        assert db.scalar(select(func.count()).select_from(reports.IntelligenceBriefing)) == 1
        markdown = reports.export(db, 'case-A', published['id'], 'markdown')['content']
        html = reports.export(db, 'case-A', published['id'], 'html')['content']
        assert '## Publication review' in markdown
        assert 'Independent reviewer: bob' in markdown
        assert 'Independent publication review' in html
        from app import briefing_pdf
        _, pdf = briefing_pdf.export_edition(db, 'case-A', published['id'])
        assert pdf.startswith(b'%PDF-')
        assert [e['action'] for e in collab.get_draft(db, 'case-A', sid)['events']] == [
            'created', 'submitted', 'commented', 'approved', 'published']
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == 'intelligence_briefing_issued')) == 1
        error(409, lambda: collab.comment(db, 'case-A', sid, collab.ReviewComment(
            expectedRevision=5, note='This edition is closed.'), 'alice'))


def test_changes_requested_requires_author_revision_and_fresh_approval(engine):
    with Session(engine) as db:
        created = create(db)
        sid = created['id']
        submitted = collab.submit(db, 'case-A', sid, 1, 'alice')
        changes = collab.decide(db, 'case-A', sid, review(2, decision='request_changes'), 'bob')
        assert changes['status'] == 'changes_requested'
        error(403, lambda: collab.update(db, 'case-A', sid, collab.UpdateReviewDraft(
            expectedRevision=3, draft=draft(), previewSha256=created['previewSha256']), 'bob'))
        error(409, lambda: collab.update(db, 'case-A', sid, collab.UpdateReviewDraft(
            expectedRevision=2, draft=draft(), previewSha256=created['previewSha256']), 'alice'))
        changed = draft(title='Revised source assessment for case A')
        new_preview = reports.preview(db, 'case-A', changed)
        revised = collab.update(db, 'case-A', sid, collab.UpdateReviewDraft(
            expectedRevision=3, draft=changed, previewSha256=new_preview['sha256']), 'alice')
        assert revised['status'] == 'draft' and revised['approvedBy'] is None
        error(409, lambda: collab.publish(db, 'case-A', sid, 4, 'alice'))
        new_submit = collab.submit(db, 'case-A', sid, 4, 'alice')
        approval = collab.decide(db, 'case-A', sid, review(5), 'charlie')
        result = collab.publish(db, 'case-A', sid, approval['revision'], 'alice')
        assert result['id']
        assert reports.get_edition(db, 'case-A', result['id'])['snapshot']['title'] == changed.title


def test_stale_graph_or_source_blocks_submit_and_publish(engine):
    with Session(engine) as db:
        first = create(db)
        db.get(Project, 'case-A').version = 4
        db.commit()
        error(409, lambda: collab.submit(db, 'case-A', first['id'], 1, 'alice'))
    with Session(engine) as db:
        db.get(Project, 'case-A').version = 3
        db.commit()
        created = create(db, 'collab-second-key-2')
        submitted = collab.submit(db, 'case-A', created['id'], 1, 'alice')
        approved = collab.decide(db, 'case-A', created['id'], review(2), 'bob')
        db.get(CaseSource, 'src-A').title = 'Altered after approval'
        db.commit()
        error(409, lambda: collab.publish(db, 'case-A', created['id'], 3, 'alice'))
        assert db.scalar(select(func.count()).select_from(reports.IntelligenceBriefing)) == 0
        assert collab.get_draft(db, 'case-A', created['id'])['status'] == 'approved'


def test_mutated_draft_digest_and_cross_case_rejected(engine):
    with Session(engine) as db:
        created = create(db)
        sid = created['id']
        error(404, lambda: collab.submit(db, 'case-B', sid, 1, 'alice'))
        error(404, lambda: collab.get_draft(db, 'case-B', sid))
        error(403, lambda: collab.submit(db, 'case-A', sid, 1, 'bob'))
        row = db.get(collab.BriefingReviewDraft, sid)
        row.payload = {**row.payload, 'title': 'Tampered data in stored draft'}
        db.commit()
        error(409, lambda: collab.get_draft(db, 'case-A', sid))
        error(409, lambda: collab.submit(db, 'case-A', sid, 1, 'alice'))


def test_invalid_claims_and_nonexistent_refs_block_draft(engine):
    with Session(engine) as db:
        forged = draft(findings=[{'statement':'The source appears valid but belongs to a different investigation.',
                                  'confidence':'low', 'sourceRefs':['source:src-B']}])
        error(422, lambda: create(db, key='crosscase-source-key', draft_data=forged))
        current = draft()
        error(409, lambda: collab.create(db, 'case-A', collab.CreateReviewDraft(
            draft=current, previewSha256='0'*64, clientRequestId='bad-preview-hash-key'), 'alice'))
        assert collab.list_drafts(db, 'case-A') == []
