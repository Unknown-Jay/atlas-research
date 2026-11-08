"""v0.32.2: native PDF is a read-only projection of an integrity-checked edition."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import AuditEvent, CaseSource, Project
from app import briefing_pdf, intelligence_briefings as briefs


@pytest.fixture
def data(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "pdf-editions.sqlite"}')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            Project(id='case-one', title='PDF Example Case', version=3, is_demo=False),
            Project(id='case-two', title='Unrelated Case', version=1, is_demo=False),
        ])
        db.flush()
        db.add(CaseSource(id='source-one', project_id='case-one', title='Registry listing',
                          url='https://example.org/registry', citation='Fictional sample source',
                          notes='No independent authentication provided', entity_ids=[],
                          observed_at='2026-11-08', created_at=datetime.now(timezone.utc)))
        db.commit()
    yield engine
    engine.dispose()


def _issue(db, *, template=False, title='Executive PDF briefing'):
    fields = dict(expectedProjectVersion=3, title=title,
                  executiveSummary='A saved public registry reference exists, but the associated claim remains unverified.',
                  analyticalLimitations='This source alone cannot establish identity, authorship, or source reliability.',
                  findings=[{'statement':'A domain is mentioned by the saved public registry reference.',
                             'confidence':'low', 'sourceRefs':['source:source-one']}])
    if template:
        fields.update(templateId='builtin:executive', sections=[
            {'key':'key-judgments', 'body':'The recorded evidence supports only a bounded analyst observation.'},
            {'key':'implications', 'body':'An independent original source should be collected and reviewed.'}])
    draft = briefs.BriefingDraft(**fields)
    preview = briefs.preview(db, 'case-one', draft)
    req = briefs.IssueBriefingRequest(**{**draft.model_dump(), 'confirmed':True,
                             'previewSha256':preview['sha256'],
                             'clientRequestId':'pdf-request-'+('template' if template else 'classic')})
    return briefs.issue(db, 'case-one', req, 'analyst-one')


def test_pdf_export_is_multipage_and_does_not_write(data):
    with Session(data) as db:
        issued = _issue(db)
        audit_before = db.scalar(select(func.count()).select_from(AuditEvent))
        edition_before = db.scalar(select(func.count()).select_from(briefs.IntelligenceBriefing))
        edition, pdf = briefing_pdf.export_edition(db, 'case-one', issued['id'])
        assert pdf.startswith(b'%PDF-') and pdf.rstrip().endswith(b'%%EOF')
        assert len(pdf) > 3000
        assert pdf.count(b'/Type /Page') >= 3  # Cover, contents, narrative, appendices
        assert edition['sha256'] == issued['sha256']
        assert edition['snapshot']['sources'][0]['ref'] == 'source:source-one'
        assert briefing_pdf.export_edition(db, 'case-one', issued['id'])[1] == pdf
        assert db.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
        assert db.scalar(select(func.count()).select_from(briefs.IntelligenceBriefing)) == edition_before
        assert db.get(Project, 'case-one').version == 3


def test_templated_editions_and_classic_editions_both_render(data):
    with Session(data) as db:
        classic = _issue(db)
        templated = _issue(db, template=True, title='Templated analyst PDF briefing')
        for row in (classic, templated):
            result, raw = briefing_pdf.export_edition(db, 'case-one', row['id'])
            assert result['sha256'] == row['sha256']
            assert raw[:5] == b'%PDF-' and len(raw) > 3000
        assert briefing_pdf._safe('<img src=x onerror=alert(1)>') == '&lt;img src=x onerror=alert(1)&gt;'
        assert briefing_pdf._narrative('A\nB') == 'A<br/>B'


def test_cross_case_or_tampered_edition_is_not_exported(data):
    with Session(data) as db:
        issued = _issue(db)
        with pytest.raises(HTTPException) as err:
            briefing_pdf.export_edition(db, 'case-two', issued['id'])
        assert err.value.status_code == 404
        row = db.get(briefs.IntelligenceBriefing, issued['id'])
        row.snapshot = {**row.snapshot, 'executiveSummary':'An altered report'}
        db.commit()
        with pytest.raises(HTTPException) as err:
            briefing_pdf.export_edition(db, 'case-one', issued['id'])
        assert err.value.status_code == 409


def test_missing_source_and_invalid_snapshot_are_rejected(data):
    with Session(data) as db:
        issued = _issue(db)
        detail = briefs.get_edition(db, 'case-one', issued['id'])
        damaged = {**detail, 'snapshot':{**detail['snapshot'],
                     'findings':[{'sourceRefs':['source:missing'],
                                  'statement':'Referencing a missing source','confidence':'low'}]}}
        with pytest.raises(HTTPException) as err:
            briefing_pdf.render_edition(damaged)
        assert err.value.status_code == 409
        damaged = {**detail, 'snapshot':{**detail['snapshot'], 'schema':'unknown'}}
        with pytest.raises(HTTPException) as err:
            briefing_pdf.render_edition(damaged)
        assert err.value.status_code == 409


def test_references_are_stable_and_paragraph_escape_is_safe():
    snapshot = {'sources':[{'ref':'source:x','metadata':{},'integritySha256':'f'*64},
                          {'ref':'citation:y','metadata':{},'integritySha256':'e'*64}],
                'findings':[{'sourceRefs':['citation:y','source:x']}]}
    result = briefing_pdf._source_catalog(snapshot)
    assert result['source:x'][0] == 1 and result['citation:y'][0] == 2
    assert briefing_pdf._narrative('A & B <tag>') == 'A &amp; B &lt;tag&gt;'
    with pytest.raises(HTTPException):
        briefing_pdf._source_catalog({**snapshot, 'sources':snapshot['sources']*2})
