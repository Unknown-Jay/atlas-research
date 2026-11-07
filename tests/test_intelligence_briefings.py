"""v0.32.0 — frozen, source-checked intelligence briefing editions."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app import evidence_capture
from app.models import AuditEvent, CaseSource, EvidenceCapture, Node, Project
from app.monitor_evidence import MonitorEvidenceCitation
from app.monitor_verification import MonitorEvidenceVerification
from app import intelligence_briefings as reports


def now():
    return datetime.now(timezone.utc)


@pytest.fixture
def dbctx(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "briefings.db"}')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Project(id='case-A', title='Investigation A', version=3, is_demo=False),
                    Project(id='case-B', title='Investigation B', version=1, is_demo=False)])
        db.flush()
        db.add_all([
            CaseSource(id='source-A', project_id='case-A', title='Registry response',
                       url='https://example.org/record', citation='Registry entry', notes='Observed by analyst',
                       entity_ids=[], observed_at='2026-11-01', created_at=now()),
            CaseSource(id='source-B', project_id='case-B', title='Other investigation',
                       url='https://other.example/', citation='', notes='',
                       entity_ids=[], observed_at='', created_at=now()),
            Node(id='node-A', project_id='case-A', ordinal=0, type='Domain', label='example.org',
                 description='A domain node', citation='Registry entry', url='https://example.org/',
                 external_id='', x=0, y=0),
        ])
        observation = {'alertTitle': 'Registry change', 'sourceUrl': 'https://example.org/news',
                       'checkedAt': '2026-11-08T12:00:00+00:00', 'change': {'value': 'changed'}}
        digest = reports._digest(observation)
        db.add(MonitorEvidenceCitation(id='citation-A', project_id='case-A', notification_id='alert',
             monitor_id='monitor', check_id='check', review_event_id='review', review_revision=1,
             captured_by='analyst1', analyst_note='Unverified published change', snapshot=observation,
             snapshot_sha256=digest, created_at=now()))
        db.add(MonitorEvidenceVerification(id='verification-A', project_id='case-A',
             citation_id='citation-A', revision=1, assessment='corroborated',
             independent_source_url='https://independent.example/record',
             note='Separate analyst source supports this recorded change.', citation_sha256=digest,
             assessed_by='analyst2', created_at=now()))
        content = b'Captured source content\n'
        capture = EvidenceCapture(id='capture-A', project_id='case-A', source_id='source-A',
            entity_refs=[], title='Source capture', source_url='https://example.org/capture',
            citation='Case source', notes='Saved by analyst', observed_at='2026-11-08',
            actor_user_id='analyst1', collection_method='analyst_paste',
            original_filename='', media_type='text/plain', content=content, content_bytes=len(content),
            content_sha256=__import__('hashlib').sha256(content).hexdigest(), metadata_sha256='',
            created_at=now())
        capture.metadata_sha256 = evidence_capture.metadata_digest(capture)
        db.add(capture)
        db.commit()
    try:
        yield engine
    finally:
        engine.dispose()


def payload(**changes):
    base = {'expectedProjectVersion': 3, 'title': 'Assessment for case A',
            'executiveSummary': 'This assessment describes the saved source evidence and explicitly records uncertainty.',
            'analyticalLimitations': 'The source material has not been independently authenticated by Atlas.',
            'findings': [{'statement': 'The monitored registry reported a change in its recorded entry.',
                          'confidence': 'moderate',
                          'sourceRefs': ['citation:citation-A', 'source:source-A', 'capture:capture-A']}]}
    return reports.BriefingDraft(**{**base, **changes})


def issue_args(draft, sha, **changes):
    return reports.IssueBriefingRequest(**{**draft.model_dump(), 'confirmed': True,
                                            'previewSha256': sha,
                                            'clientRequestId': 'issue-once-0001', **changes})


def check_error(code, fn):
    with pytest.raises(HTTPException) as error:
        fn()
    assert error.value.status_code == code


def test_preview_freezes_verified_sources_without_writes(dbctx):
    with Session(dbctx) as db:
        first = reports.preview(db, 'case-A', payload())
        second = reports.preview(db, 'case-A', payload())
        assert first['writePerformed'] is False and first['sha256'] == second['sha256']
        assert first['sourceCount'] == 3
        assert db.scalar(select(func.count()).select_from(reports.IntelligenceBriefing)) == 0
        assert db.get(Project, 'case-A').version == 3
        sources = {s['ref']: s for s in first['snapshot']['sources']}
        assert sources['citation:citation-A']['assessment'] == 'corroborated'
        assert sources['capture:capture-A']['integritySha256'] == db.get(EvidenceCapture, 'capture-A').content_sha256
        assert 'independent proof' in first['snapshot']['disclaimer']


def test_issuance_is_immutable_audited_and_idempotent(dbctx):
    with Session(dbctx) as db:
        draft = payload(); preview = reports.preview(db, 'case-A', draft)
        req = issue_args(draft, preview['sha256'])
        issued = reports.issue(db, 'case-A', req, 'analyst-A')
        same = reports.issue(db, 'case-A', req, 'analyst-A')
        assert same['id'] == issued['id'] and issued['immutable']
        assert db.scalar(select(func.count()).select_from(reports.IntelligenceBriefing)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == 'intelligence_briefing_issued')) == 1
        assert db.get(Project, 'case-A').version == 3
        edition = reports.get_edition(db, 'case-A', issued['id'])
        assert edition['snapshot']['findings'][0]['sourceRefs'] == draft.findings[0].sourceRefs
        assert edition['sha256'] == reports._digest(edition['snapshot'])
        check_error(404, lambda: reports.get_edition(db, 'case-B', issued['id']))
        assert len(reports.list_editions(db, 'case-A')) == 1


def test_issuing_requires_actor_confirmation_and_current_preview(dbctx):
    with Session(dbctx) as db:
        draft=payload(); preview=reports.preview(db, 'case-A', draft)
        req=issue_args(draft, preview['sha256'])
        check_error(403, lambda: reports.issue(db, 'case-A', req, 'legacy'))
        check_error(422, lambda: reports.issue(db, 'case-A', issue_args(draft, preview['sha256'], confirmed=False), 'analyst'))
        check_error(409, lambda: reports.issue(db, 'case-A', issue_args(draft, '0'*64), 'analyst'))
        check_error(409, lambda: reports.preview(db, 'case-A', payload(expectedProjectVersion=2)))
        db.get(Project, 'case-A').version=4;db.commit()
        check_error(409, lambda: reports.issue(db, 'case-A', req, 'analyst'))
        assert db.scalar(select(func.count()).select_from(reports.IntelligenceBriefing)) == 0


def test_reuse_key_conflict_and_broken_saved_snapshot(dbctx):
    with Session(dbctx) as db:
        draft=payload(); preview=reports.preview(db, 'case-A', draft)
        req=issue_args(draft, preview['sha256']); issued=reports.issue(db, 'case-A', req, 'analyst-A')
        check_error(409, lambda: reports.issue(db, 'case-A', req, 'analyst-B'))
        new_draft = payload(title='Different analyst briefing')
        different=reports.preview(db, 'case-A', new_draft)
        check_error(409, lambda: reports.issue(db, 'case-A', issue_args(new_draft, different['sha256']), 'analyst-A'))
        row=db.get(reports.IntelligenceBriefing, issued['id'])
        row.snapshot={**row.snapshot, 'executiveSummary':'tampered'};db.commit()
        check_error(409, lambda: reports.get_edition(db, 'case-A', issued['id']))
        check_error(409, lambda: reports.list_editions(db, 'case-A'))


def test_cross_investigation_and_unknown_sources_refused(dbctx):
    with Session(dbctx) as db:
        for ref in ['source:source-B', 'capture:nope', 'citation:nope', 'node:nope',
                    'edge:nope', 'execution:nope', 'unknown:source-A']:
            draft=payload(findings=[{'statement':'The registry reports an unconfirmed change to its saved entry.',
                  'confidence':'low','sourceRefs':[ref]}])
            check_error(422, lambda: reports.preview(db, 'case-A', draft))
        check_error(404, lambda: reports.source_catalog(db, 'missing-project'))
        catalog=reports.source_catalog(db, 'case-A')
        assert 'source:source-B' not in {c['ref'] for c in catalog}
        assert {'citation:citation-A','source:source-A','capture:capture-A','node:node-A'} <= {c['ref'] for c in catalog}


def test_tampered_citation_and_capture_are_blocked(dbctx):
    with Session(dbctx) as db:
        c=db.get(MonitorEvidenceCitation,'citation-A')
        c.snapshot={**c.snapshot,'sourceUrl':'https://tampered.example/'};db.commit()
        check_error(409, lambda: reports.preview(db,'case-A',payload()))
        c.snapshot={**c.snapshot,'sourceUrl':'https://example.org/news'};db.commit()
        capture=db.get(EvidenceCapture,'capture-A')
        capture.content=b'changed bytes';db.commit()
        check_error(409, lambda: reports.preview(db,'case-A',payload()))


def test_latest_stale_verification_digest_is_rejected(dbctx):
    with Session(dbctx) as db:
        v=db.get(MonitorEvidenceVerification,'verification-A');v.citation_sha256='f'*64;db.commit()
        check_error(409, lambda: reports.preview(db,'case-A',payload()))


def test_html_escapes_user_supplied_markup_and_markdown_frozen(dbctx):
    with Session(dbctx) as db:
        draft=payload(title='An <script>unsafe</script> briefing',
           findings=[{'statement':'The source reports a change <script>alert(1)</script>, not verified.',
                      'confidence':'low','sourceRefs':['source:source-A']}])
        preview=reports.preview(db,'case-A',draft)
        issued=reports.issue(db,'case-A',issue_args(draft,preview['sha256']),'analyst')
        exported=reports.export(db,'case-A',issued['id'],'html')
        assert '<script>' not in exported['content']
        assert '&lt;script&gt;' in exported['content']
        assert '<meta charset="utf-8">' in exported['content']
        text=reports.export(db,'case-A',issued['id'],'markdown')
        assert '## Source and provenance register' in text['content']
        assert issued['sha256'] in text['content']
        check_error(422, lambda: reports.export(db,'case-A',issued['id'],'pdf'))


def test_source_changed_after_preview_requires_repreview(dbctx):
    with Session(dbctx) as db:
        draft=payload(); preview=reports.preview(db,'case-A',draft)
        source=db.get(CaseSource,'source-A');source.notes='New analyst detail';db.commit()
        check_error(409, lambda: reports.issue(db,'case-A',issue_args(draft,preview['sha256']),'analyst'))


def test_repeated_source_refs_are_rejected(dbctx):
    with Session(dbctx) as db:
        draft=payload(findings=[{'statement':'The registry contains an entry for this domain name.',
             'confidence':'low','sourceRefs':['source:source-A','source:source-A']}])
        check_error(422, lambda: reports.preview(db,'case-A',draft))


def test_authorization_allowlist_is_explicit():
    from app.access_control import READ_ONLY_PROJECT_POST_SUFFIXES
    assert '/briefings/preview' in READ_ONLY_PROJECT_POST_SUFFIXES
    assert '/briefings/issue' not in READ_ONLY_PROJECT_POST_SUFFIXES


def test_0023_migration_upgrade_and_downgrade(tmp_path):
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import inspect
    migration_path = Path(__file__).resolve().parents[1] / 'alembic/versions/0023_intelligence_briefings.py'
    spec=importlib.util.spec_from_file_location('migration_0023', migration_path)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    assert mod.revision=='0023' and mod.down_revision=='0022'
    engine=create_engine(f'sqlite:///{tmp_path/"migration.db"}')
    with engine.begin() as conn:
        # PostgreSQL's existing projects table exists before upgrading.
        conn.exec_driver_sql('CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY)')
        ctx=MigrationContext.configure(conn); operations=Operations(ctx)
        original=mod.op;mod.op=operations
        try:
            mod.upgrade()
            assert 'intelligence_briefings' in inspect(conn).get_table_names()
            assert 'uq_intel_briefing_request' in {
                c['name'] for c in inspect(conn).get_unique_constraints('intelligence_briefings')}
            mod.downgrade()
            assert 'intelligence_briefings' not in inspect(conn).get_table_names()
        finally:
            mod.op=original
    engine.dispose()
