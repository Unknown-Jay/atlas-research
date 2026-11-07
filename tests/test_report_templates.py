"""Atlas v0.32.1: immutable case template definitions and frozen executive editions."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import AuditEvent, CaseSource, Project
from app import intelligence_briefings as briefs, report_templates as templates


def now():
    return datetime.now(timezone.utc)


@pytest.fixture
def engine(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "templates.sqlite"}')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Project(id='project-one', title='Atlas example investigation', version=4, is_demo=False),
                    Project(id='project-two', title='Separate investigation', version=2, is_demo=False)])
        db.flush()
        db.add(CaseSource(id='source-one', project_id='project-one', title='Verified copy of record',
             url='https://example.org/source', citation='Public registry listing',
             notes='Source authenticity not certified', entity_ids=[],
             observed_at='2026-11-08', created_at=now()))
        db.commit()
    yield engine
    engine.dispose()


def custom_req(**changes):
    data = {'clientRequestId': 'immutable-template-001', 'confirmed': True,
            'name': 'Risk analysis update', 'description': 'For investigation reviewers',
            'sections': [
                {'key': 'judgments', 'title': 'Key judgments',
                 'prompt': 'Summarize analyst judgments', 'required': True},
                {'key': 'outlook', 'title': 'Future outlook',
                 'prompt': 'Only conditional scenarios', 'required': False}]}
    return templates.CreateTemplateRequest(**{**data, **changes})


def draft(template_id=None, sections=None, **changes):
    data = {'expectedProjectVersion': 4, 'title': 'Source-informed executive assessment',
            'executiveSummary': 'The source describes a documented change but attribution remains unconfirmed.',
            'analyticalLimitations': 'The source alone does not prove attribution, ownership or completeness.',
            'findings': [{'statement': 'The investigation contains a registry source with an unverified observation.',
                          'confidence': 'low', 'sourceRefs': ['source:source-one']}]}
    if template_id is not None:
        data['templateId'] = template_id
    if sections is not None:
        data['sections'] = sections
    return briefs.BriefingDraft(**{**data, **changes})


def issue(draft, digest):
    return briefs.IssueBriefingRequest(**{
        **draft.model_dump(), 'confirmed': True, 'previewSha256': digest,
        'clientRequestId': 'unique-briefing-key-0001'})


def expect(status, fn):
    with pytest.raises(HTTPException) as err:
        fn()
    assert err.value.status_code == status


def test_presets_are_immutable_and_case_scoped(engine):
    with Session(engine) as db:
        first = templates.list_templates(db, 'project-one')
        assert [item['id'] for item in first] == ['builtin:executive', 'builtin:investigation', 'builtin:monitoring']
        assert all(item['sha256'] and item['immutable'] for item in first)
        assert first == templates.list_templates(db, 'project-two')
        assert len([s for s in first[0]['sections'] if s['required']]) == 2
        expect(404, lambda: templates.list_templates(db, 'missing'))
        expect(422, lambda: templates.resolve(db, 'project-one', 'builtin:unknown'))
        expect(422, lambda: templates.resolve(db, 'project-one', ''))
        assert db.scalar(select(func.count()).select_from(templates.ReportTemplate)) == 0


def test_create_case_template_idempotent_audited_and_case_isolated(engine):
    with Session(engine) as db:
        item = templates.create(db, 'project-one', custom_req(), 'user-A')
        assert item['kind'] == 'case' and item['immutable']
        assert templates.create(db, 'project-one', custom_req(), 'user-A') == item
        assert templates.resolve(db, 'project-one', item['id']) == item
        assert any(t['id'] == item['id'] for t in templates.list_templates(db, 'project-one'))
        assert len(templates.list_templates(db, 'project-two')) == 3
        expect(422, lambda: templates.resolve(db, 'project-two', item['id']))
        assert db.scalar(select(func.count()).select_from(templates.ReportTemplate)) == 1
        assert db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.operation == 'briefing_report_template_created')) == 1


def test_template_creation_access_confirmation_and_idempotency_conflicts(engine):
    with Session(engine) as db:
        expect(403, lambda: templates.create(db, 'project-one', custom_req(), 'legacy'))
        expect(403, lambda: templates.create(db, 'project-one', custom_req(), ''))
        expect(422, lambda: templates.create(db, 'project-one', custom_req(confirmed=False), 'analyst'))
        expect(404, lambda: templates.create(db, 'missing', custom_req(), 'analyst'))
        created = templates.create(db, 'project-one', custom_req(), 'analyst')
        expect(409, lambda: templates.create(db, 'project-one', custom_req(), 'other-analyst'))
        expect(409, lambda: templates.create(db, 'project-one', custom_req(name='Updated risk template'), 'analyst'))
        assert created['id']


def test_template_definitions_refuse_invalid_or_duplicate_sections(engine):
    with Session(engine) as db:
        req = custom_req(sections=[{'key': 'judgments', 'title': 'First heading', 'required': True},
                                   {'key': 'judgments', 'title': 'Second heading', 'required': True}])
        expect(422, lambda: templates.create(db, 'project-one', req, 'analyst'))
        expect(422, lambda: templates.create(db, 'project-one', custom_req(name='    '), 'analyst'))
        with pytest.raises(ValidationError):
            custom_req(sections=[{'key': 'x', 'title': 'Too short'}])
        with pytest.raises(ValidationError):
            custom_req(sections=[{'key': 'danger', 'title': 'Unsafe'}] * 11)
        assert db.scalar(select(func.count()).select_from(templates.ReportTemplate)) == 0


def test_classic_briefing_preserves_v1_contract(engine):
    with Session(engine) as db:
        result = briefs.preview(db, 'project-one', draft())
        assert result['snapshot']['schema'] == 'atlas-intelligence-briefing/v1'
        assert 'template' not in result['snapshot']
        assert 'reportSections' not in result['snapshot']
        assert result['writePerformed'] is False
        expect(422, lambda: briefs.preview(db, 'project-one', draft(
            sections=[{'key': 'judgments', 'body': 'A detailed analyst interpretation exists.'}])))


def test_preset_preview_is_read_only_and_freezes_ordered_sections(engine):
    with Session(engine) as db:
        selected = templates.resolve(db, 'project-one', 'builtin:executive')
        report = draft('builtin:executive', [
            {'key': 'implications', 'body': 'The unresolved registry evidence warrants an additional collection step.'},
            {'key': 'key-judgments', 'body': 'Available registry metadata supports only a qualified observation.'},
            {'key': 'recommended-actions', 'body': 'A second analyst should check an unrelated primary source.'}])
        preview = briefs.preview(db, 'project-one', report)
        frozen = preview['snapshot']
        assert frozen['schema'] == 'atlas-intelligence-briefing/v2'
        assert frozen['template']['sha256'] == selected['sha256']
        assert [section['key'] for section in frozen['reportSections']] == [
            'key-judgments', 'implications', 'recommended-actions']
        assert preview['sha256'] == briefs._digest(frozen)
        assert preview['writePerformed'] is False
        assert db.scalar(select(func.count()).select_from(briefs.IntelligenceBriefing)) == 0


@pytest.mark.parametrize('sections', [
    [{'key': 'key-judgments', 'body': 'A sufficiently long observation is present here.'}],
    [{'key': 'key-judgments', 'body': '   '}, {'key': 'implications', 'body': 'An implication with adequate detail exists.'}],
    [{'key': 'key-judgments', 'body': 'Too short'}, {'key': 'implications', 'body': 'An implication with adequate detail exists.'}],
    [{'key': 'key-judgments', 'body': 'An adequately long observation exists.'},
     {'key': 'implications', 'body': 'An adequately long implication exists.'},
     {'key': 'key-judgments', 'body': 'Duplicate entry for this same section.'}],
    [{'key': 'key-judgments', 'body': 'An adequately long observation exists.'},
     {'key': 'implications', 'body': 'An adequately long implication exists.'},
     {'key': 'unknown', 'body': 'A heading that is not part of this template.'}],
])
def test_required_invalid_extra_duplicate_and_short_sections_rejected(engine, sections):
    with Session(engine) as db:
        expect(422, lambda: briefs.preview(db, 'project-one', draft('builtin:executive', sections)))


def test_foreign_template_cannot_be_used_for_other_investigation(engine):
    with Session(engine) as db:
        template = templates.create(db, 'project-two', custom_req(), 'reviewer')
        expect(422, lambda: briefs.preview(db, 'project-one', draft(template['id'], [
            {'key': 'judgments', 'body': 'Some sufficiently detailed but out of scope text.'}])))


def test_custom_template_integrity_change_blocks_preview_not_old_issued_edition(engine):
    with Session(engine) as db:
        template = templates.create(db, 'project-one', custom_req(), 'reviewer')
        report = draft(template['id'], [
            {'key': 'judgments', 'body': 'This is a carefully qualified analytical conclusion for review.'}])
        preview = briefs.preview(db, 'project-one', report)
        issued = briefs.issue(db, 'project-one', issue(report, preview['sha256']), 'reviewer')
        edition = briefs.get_edition(db, 'project-one', issued['id'])
        assert edition['templateName'] == template['name']
        assert edition['snapshot']['template']['sha256'] == template['sha256']
        assert briefs.issue(db, 'project-one', issue(report, preview['sha256']), 'reviewer') == issued
        saved = db.get(templates.ReportTemplate, template['id'])
        saved.sections = [{'key': 'edited', 'title': 'Altered later'}]
        db.commit()
        expect(409, lambda: briefs.preview(db, 'project-one', report))
        assert briefs.get_edition(db, 'project-one', issued['id'])['snapshot'] == edition['snapshot']
        markdown = briefs.export(db, 'project-one', issued['id'], 'markdown')
        assert '## Key judgments' in markdown['content']
        assert 'Future outlook' in markdown['content'] or 'Risk analysis update' in markdown['content']


def test_issue_refuses_template_or_section_changed_after_preview(engine):
    with Session(engine) as db:
        report = draft('builtin:executive', [
            {'key': 'key-judgments', 'body': 'A substantive observation is recorded in these documents.'},
            {'key': 'implications', 'body': 'This matter could affect the next research decision.'}])
        preview = briefs.preview(db, 'project-one', report)
        altered = draft('builtin:executive', [
            {'key': 'key-judgments', 'body': 'A changed substantive observation is in these documents.'},
            {'key': 'implications', 'body': 'This matter could affect the next research decision.'}])
        expect(409, lambda: briefs.issue(db, 'project-one', issue(altered, preview['sha256']), 'reviewer'))
        db.get(Project, 'project-one').version = 5
        db.commit()
        expect(409, lambda: briefs.issue(db, 'project-one', issue(report, preview['sha256']), 'reviewer'))


def test_print_ready_html_and_markdown_escape_analyst_markup(engine):
    with Session(engine) as db:
        report = draft('builtin:executive', [
            {'key': 'key-judgments', 'body': 'The claim <script>alert(1)</script> is unverified and unsupported.'},
            {'key': 'implications', 'body': 'The marker <img src=x onerror=alert(1)> is not a factual claim.'}])
        result = briefs.preview(db, 'project-one', report)
        issued = briefs.issue(db, 'project-one', issue(report, result['sha256']), 'reviewer')
        html = briefs.export(db, 'project-one', issued['id'], 'html')['content']
        assert '<script>' not in html and '<img src=x' not in html
        assert '&lt;script&gt;' in html and '&lt;img src=x' in html
        assert '@page{size:A4' in html
        assert 'Source and provenance register' in html
        assert 'Immutable edition SHA-256' in html
        md = briefs.export(db, 'project-one', issued['id'], 'markdown')['content']
        assert '## Key judgments' in md and '## Operational implications' in md
        assert '## Report framework' in md and issued['sha256'] in md
        assert briefs.export(db, 'project-one', issued['id'], 'html')['content'] == html


def test_template_row_content_tamper_is_detected_in_catalog(engine):
    with Session(engine) as db:
        item = templates.create(db, 'project-one', custom_req(), 'reviewer')
        row = db.get(templates.ReportTemplate, item['id'])
        row.description = 'Tampered from database console'
        db.commit()
        expect(409, lambda: templates.list_templates(db, 'project-one'))


def test_template_migration_is_additive_and_reversible_on_isolated_db(tmp_path):
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext
    from sqlalchemy import inspect
    migration = Path(__file__).resolve().parents[1] / 'alembic/versions/0024_briefing_report_templates.py'
    spec = importlib.util.spec_from_file_location('atlas_0024', migration)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == '0024' and mod.down_revision == '0023'
    engine = create_engine(f'sqlite:///{tmp_path / "migration.sqlite"}')
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY)')
        ctx = MigrationContext.configure(conn)
        orig = mod.op
        mod.op = Operations(ctx)
        try:
            mod.upgrade()
            assert 'briefing_report_templates' in inspect(conn).get_table_names()
            assert 'uq_briefing_template_request' in {c['name'] for c in
                    inspect(conn).get_unique_constraints('briefing_report_templates')}
            mod.downgrade()
            assert 'briefing_report_templates' not in inspect(conn).get_table_names()
        finally:
            mod.op = orig
    engine.dispose()


def test_api_and_access_control_contracts():
    from app.access_control import READ_ONLY_PROJECT_POST_SUFFIXES
    assert '/briefings/preview' in READ_ONLY_PROJECT_POST_SUFFIXES
    assert '/briefings/templates' not in READ_ONLY_PROJECT_POST_SUFFIXES
    assert '/briefings/issue' not in READ_ONLY_PROJECT_POST_SUFFIXES
    source = (Path(__file__).resolve().parents[1] / 'app/main.py').read_text()
    assert "@app.get('/api/projects/{project_id}/briefings/templates')" in source
    assert "@app.post('/api/projects/{project_id}/briefings/templates', status_code=201)" in source
