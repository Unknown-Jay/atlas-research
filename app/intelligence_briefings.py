"""Immutable, evidence-linked analyst briefing editions (v0.32.0).

A saved edition is a frozen *analyst interpretation*, not a verification certificate.
All source identifiers resolve within one investigation; digest checks authenticate
stored Atlas bytes/metadata only, not original publisher claims. No network or LLM.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from html import escape
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base
from .models import AuditEvent, CaseSource, Edge, EvidenceCapture, Node, Project
from . import evidence_capture, monitor_verification, report_templates
from .monitor_evidence import MonitorEvidenceCitation
from .monitor_graph_execution import MonitorGraphExecution

MAX_EDITION_COUNT = 200
SHA256 = re.compile(r'^[0-9a-f]{64}$')
REF_KINDS = {'source', 'capture', 'citation', 'node', 'edge', 'execution'}
DISCLAIMER = ('Analyst assessments and recorded references are not independent proof of '
              'attribution, ownership, identity, or source authenticity. Verification '
              'decisions are human judgments. SHA-256 detects changes to Atlas-stored '
              'material, not external truth or a certified timestamp.')


class IntelligenceBriefing(Base):
    """Append-only edition: no update or deletion endpoint exists."""
    __tablename__ = 'intelligence_briefings'
    __table_args__ = (
        UniqueConstraint('project_id', 'client_request_id', name='uq_intel_briefing_request'),
        Index('ix_intel_briefings_case_issued', 'project_id', 'issued_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    client_request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(140), nullable=False)
    project_version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_by: Mapped[str] = mapped_column(String(36), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FindingInput(BaseModel):
    statement: str = Field(min_length=20, max_length=1800)
    confidence: Literal['low', 'moderate', 'high']
    sourceRefs: list[str] = Field(min_length=1, max_length=8)


class ReportSectionInput(BaseModel):
    key: str = Field(min_length=3, max_length=40, pattern=r'^[a-z][a-z0-9_-]+$')
    body: str = Field(max_length=4000)


class BriefingDraft(BaseModel):
    templateId: str | None = Field(default=None, max_length=64)
    sections: list[ReportSectionInput] = Field(default_factory=list, max_length=10)
    expectedProjectVersion: int = Field(ge=1)
    title: str = Field(min_length=5, max_length=140)
    executiveSummary: str = Field(min_length=30, max_length=4000)
    analyticalLimitations: str = Field(min_length=20, max_length=3000)
    findings: list[FindingInput] = Field(min_length=1, max_length=25)


class IssueBriefingRequest(BriefingDraft):
    confirmed: bool
    previewSha256: str = Field(min_length=64, max_length=64)
    clientRequestId: str = Field(min_length=8, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(',', ':'), default=str).encode('utf-8')


def _digest(value: dict) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _time(value: datetime) -> str:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def _project(db: Session, pid: str, *, lock: bool = False) -> Project:
    stmt = select(Project).where(Project.id == pid)
    project = db.scalar(stmt.with_for_update() if lock else stmt)
    if project is None:
        raise HTTPException(404, 'Investigation not found')
    return project


def _parse_ref(ref: str) -> tuple[str, str]:
    if not isinstance(ref, str) or ':' not in ref or len(ref) > 120:
        raise HTTPException(422, 'Invalid briefing source reference')
    kind, identifier = ref.split(':', 1)
    if kind not in REF_KINDS or not identifier or len(identifier) > 100 or identifier.strip() != identifier:
        raise HTTPException(422, 'Invalid briefing source reference')
    return kind, identifier


def _source(db: Session, project_id: str, ref: str) -> dict:
    kind, identifier = _parse_ref(ref)
    row = None
    if kind == 'source':
        row = db.get(CaseSource, identifier)
        if row is not None and row.project_id == project_id:
            record = {'title': row.title, 'url': row.url, 'citation': row.citation,
                      'notes': row.notes, 'observedAt': row.observed_at,
                      'linkedEntityIds': row.entity_ids, 'createdAt': _time(row.created_at)}
            return {'ref': ref, 'kind': kind, 'label': row.title, 'integritySha256': _digest(record),
                    'assessment': 'case source, not independently verified', 'metadata': record}
    elif kind == 'capture':
        row = db.get(EvidenceCapture, identifier)
        if row is not None and row.project_id == project_id:
            if not evidence_capture.verify(row)['verified']:
                raise HTTPException(409, 'Preserved evidence capture failed integrity verification')
            record = {'title': row.title, 'sourceUrl': row.source_url, 'citation': row.citation,
                      'contentSha256': row.content_sha256, 'metadataSha256': row.metadata_sha256,
                      'mediaType': row.media_type, 'observedAt': row.observed_at,
                      'createdAt': _time(row.created_at)}
            return {'ref': ref, 'kind': kind, 'label': row.title, 'integritySha256': row.content_sha256,
                    'assessment': 'preserved Atlas bytes, external authenticity not certified',
                    'metadata': record}
    elif kind == 'citation':
        row = db.get(MonitorEvidenceCitation, identifier)
        if row is not None and row.project_id == project_id:
            monitor_verification._ensure_digest(row)
            latest = monitor_verification._latest(db, row.id)
            assessment = latest.assessment if latest else 'unassessed'
            if latest is not None and latest.citation_sha256 != row.snapshot_sha256:
                raise HTTPException(409, 'Monitoring evidence assessment references a stale digest')
            record = {'title': str(row.snapshot.get('alertTitle') or 'Monitoring change')[:200],
                      'sourceUrl': str(row.snapshot.get('sourceUrl') or ''),
                      'observedAt': str(row.snapshot.get('checkedAt') or ''),
                      'citationSha256': row.snapshot_sha256, 'analystNote': row.analyst_note,
                      'reviewEventId': row.review_event_id,
                      'verificationId': latest.id if latest else None,
                      'verificationRevision': latest.revision if latest else None,
                      'verificationNote': latest.note if latest else '',
                      'independentSourceUrl': latest.independent_source_url if latest else ''}
            return {'ref': ref, 'kind': kind, 'label': record['title'],
                    'integritySha256': row.snapshot_sha256, 'assessment': assessment, 'metadata': record}
    elif kind == 'node':
        row = db.get(Node, (project_id, identifier))
        if row is not None:
            record = {field: getattr(row, field) for field in
                      ('type', 'label', 'description', 'citation', 'url', 'external_id')}
            return {'ref': ref, 'kind': kind, 'label': row.label,
                    'integritySha256': _digest(record),
                    'assessment': 'graph entity is an analyst record, not independent proof',
                    'metadata': record}
    elif kind == 'edge':
        row = db.get(Edge, (project_id, identifier))
        if row is not None:
            record = {field: getattr(row, field) for field in
                      ('source', 'target', 'label', 'confidence', 'citation', 'url',
                       'notes', 'provider', 'observed_at')}
            return {'ref': ref, 'kind': kind, 'label': row.label,
                    'integritySha256': _digest(record),
                    'assessment': f'saved graph relationship; confidence {row.confidence}',
                    'metadata': record}
    elif kind == 'execution':
        row = db.get(MonitorGraphExecution, identifier)
        if row is not None and row.project_id == project_id:
            record = {'proposalId': row.proposal_id, 'citationId': row.citation_id,
                      'verificationId': row.verification_id, 'targetEntityId': row.target_entity_id,
                      'artifactsSha256': row.artifacts_sha256, 'status': row.status,
                      'graphVersionAfter': row.graph_version_after,
                      'executedAt': _time(row.created_at),
                      'undoneAt': _time(row.undone_at) if row.undone_at else None}
            return {'ref': ref, 'kind': kind, 'label': f'Promotion {identifier}',
                    'integritySha256': _digest(record),
                    'assessment': 'reference-only graph promotion; status ' + row.status,
                    'metadata': record}
    raise HTTPException(422, 'Selected source is not present in this investigation')


def source_catalog(db: Session, pid: str) -> list[dict]:
    _project(db, pid)
    output: list[dict] = []
    for kind, model, title in (
        ('source', CaseSource, 'title'), ('capture', EvidenceCapture, 'title'),
        ('citation', MonitorEvidenceCitation, None), ('node', Node, 'label'),
        ('edge', Edge, 'label'), ('execution', MonitorGraphExecution, None),
    ):
        statement = select(model).where(model.project_id == pid).limit(150)
        if hasattr(model, 'created_at'):
            statement = statement.order_by(model.created_at.desc(), model.id.desc())
        elif hasattr(model, 'ordinal'):
            statement = statement.order_by(model.ordinal, model.id)
        rows = db.scalars(statement).all()
        for row in rows:
            label = (getattr(row, title) if title else None) or (
                str(row.snapshot.get('alertTitle') or 'Monitoring citation') if kind == 'citation'
                else 'Approved graph promotion')
            output.append({'ref': f'{kind}:{row.id}', 'kind': kind, 'label': str(label)[:150]})
    return output


def _snapshot(db: Session, project: Project, draft: BriefingDraft) -> dict:
    if (len(draft.title.strip()) < 5 or len(draft.executiveSummary.strip()) < 30 or
            len(draft.analyticalLimitations.strip()) < 20 or
            any(len(item.statement.strip()) < 20 for item in draft.findings)):
        raise HTTPException(422, 'Briefing narrative must contain substantive, non-whitespace text')
    if project.version != draft.expectedProjectVersion:
        raise HTTPException(409, 'Investigation revision changed; preview briefing again')
    found: dict[str, dict] = {}
    finding_rows = []
    for index, finding in enumerate(draft.findings, start=1):
        refs = finding.sourceRefs
        if len(refs) != len(set(refs)):
            raise HTTPException(422, 'Repeated source in a briefing finding')
        for ref in refs:
            if ref not in found:
                if len(found) >= 100:
                    raise HTTPException(422, 'Too many briefing source references')
                found[ref] = _source(db, project.id, ref)
        finding_rows.append({'number': index, 'statement': finding.statement.strip(),
                             'confidence': finding.confidence, 'sourceRefs': refs})
    snapshot = {'schema': 'atlas-intelligence-briefing/v1',
                'projectId': project.id, 'projectTitle': project.title,
                'projectVersion': project.version, 'title': draft.title.strip(),
                'executiveSummary': draft.executiveSummary.strip(),
                'analyticalLimitations': draft.analyticalLimitations.strip(),
                'findings': finding_rows,
                'sources': [found[key] for key in sorted(found)], 'disclaimer': DISCLAIMER}
    if draft.templateId is not None:
        selected = report_templates.resolve(db, project.id, draft.templateId)
        definitions = {section['key']: section for section in selected['sections']}
        supplied = {}
        for section in draft.sections:
            if section.key not in definitions or section.key in supplied:
                raise HTTPException(422, 'Duplicate or unrecognized report section key')
            body = section.body.strip()
            if body and len(body) < 20:
                raise HTTPException(422, 'Report sections must contain substantive narrative')
            supplied[section.key] = body
        rendered = []
        for definition in selected['sections']:
            body = supplied.get(definition['key'], '')
            if definition['required'] and not body:
                raise HTTPException(422, 'Required report section missing: ' + definition['title'])
            if body:
                rendered.append({'key': definition['key'], 'title': definition['title'],
                                 'body': body})
        snapshot.update({'schema': 'atlas-intelligence-briefing/v2',
                         'template': selected, 'reportSections': rendered})
    elif draft.sections:
        raise HTTPException(422, 'Select a report template before adding structured sections')
    return snapshot


def preview(db: Session, pid: str, draft: BriefingDraft) -> dict:
    project = _project(db, pid)
    snapshot = _snapshot(db, project, draft)
    return {'snapshot': snapshot, 'sha256': _digest(snapshot),
            'sourceCount': len(snapshot['sources']), 'writePerformed': False}


def _verify_edition(row: IntelligenceBriefing) -> None:
    if _digest(row.snapshot) != row.snapshot_sha256 or row.snapshot.get('projectId') != row.project_id:
        raise HTTPException(409, 'Stored briefing integrity verification failed')


def _summary(row: IntelligenceBriefing) -> dict:
    return {'id': row.id, 'title': row.title, 'projectId': row.project_id,
            'projectVersion': row.project_version, 'sha256': row.snapshot_sha256,
            'findingCount': len(row.snapshot['findings']), 'sourceCount': len(row.snapshot['sources']),
            'issuedBy': row.issued_by, 'issuedAt': _time(row.issued_at), 'immutable': True,
            'templateName': (row.snapshot.get('template') or {}).get('name', 'Classic briefing'),
            'templateId': (row.snapshot.get('template') or {}).get('id')}


def issue(db: Session, pid: str, payload: IssueBriefingRequest, actor: str) -> dict:
    if not actor or actor == 'legacy':
        raise HTTPException(403, 'Individual authenticated investigation editor required to issue a briefing')
    if payload.clientRequestId.startswith('review-'):
        raise HTTPException(422, 'Reserved collaborative publication request key')
    if not payload.confirmed:
        raise HTTPException(422, 'Explicit briefing issue confirmation required')
    if not SHA256.fullmatch(payload.previewSha256):
        raise HTTPException(422, 'Invalid preview fingerprint')
    project = _project(db, pid, lock=True)
    existing = db.scalar(select(IntelligenceBriefing).where(
        IntelligenceBriefing.project_id == pid,
        IntelligenceBriefing.client_request_id == payload.clientRequestId))
    if existing is not None:
        _verify_edition(existing)
        if existing.issued_by != actor or existing.snapshot_sha256 != payload.previewSha256:
            raise HTTPException(409, 'Briefing issue key was previously used for different content')
        return _summary(existing)
    snapshot = _snapshot(db, project, payload)
    digest = _digest(snapshot)
    if digest != payload.previewSha256:
        raise HTTPException(409, 'Briefing or cited evidence changed after preview; review again')
    count = db.scalar(select(func.count()).select_from(IntelligenceBriefing).where(
        IntelligenceBriefing.project_id == pid)) or 0
    if count >= MAX_EDITION_COUNT:
        raise HTTPException(409, 'Maximum briefing editions for this investigation reached')
    row = IntelligenceBriefing(id=str(uuid.uuid4()), project_id=pid,
          client_request_id=payload.clientRequestId, title=snapshot['title'],
          project_version=project.version, snapshot=snapshot, snapshot_sha256=digest,
          issued_by=actor, issued_at=datetime.now(timezone.utc))
    db.add(row)
    db.add(AuditEvent(operation='intelligence_briefing_issued', project_id=pid,
                      details=f'edition={row.id} actor={actor}'))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Concurrent briefing issuance; reload editions') from exc
    return _summary(row)


def list_editions(db: Session, pid: str, limit: int = 50) -> list[dict]:
    _project(db, pid)
    rows = db.scalars(select(IntelligenceBriefing).where(IntelligenceBriefing.project_id == pid)
                      .order_by(IntelligenceBriefing.issued_at.desc(), IntelligenceBriefing.id.desc())
                      .limit(min(100, max(1, limit)))).all()
    for row in rows:
        _verify_edition(row)
    return [_summary(row) for row in rows]


def get_edition(db: Session, pid: str, edition_id: str) -> dict:
    row = db.get(IntelligenceBriefing, edition_id)
    if row is None or row.project_id != pid:
        raise HTTPException(404, 'Briefing edition not found')
    _verify_edition(row)
    return {**_summary(row), 'snapshot': row.snapshot}


def _safe_url(raw: str) -> str:
    try:
        u = urlsplit(raw)
        if u.scheme.lower() == 'https' and u.hostname and not u.username and not u.password:
            return raw
    except ValueError:
        pass
    return ''


def _markdown(snapshot: dict, header: dict) -> str:
    lines = [f"# {snapshot['title']}", '', 'Atlas Research / Intelligence briefing',
             f"Investigation: {snapshot['projectTitle']} ({snapshot['projectId']})",
             f"Graph revision: {snapshot['projectVersion']}",
             f"Issued by: {header['issuedBy']} · {header['issuedAt']}",
             f"Snapshot SHA-256: {header['sha256']}", '',
             '## Executive summary', '', snapshot['executiveSummary'], '',
             '## Analyst findings', '']
    for finding in snapshot['findings']:
        lines.extend([f"### Finding {finding['number']} — {finding['confidence'].upper()} confidence",
                      '', finding['statement'], '', 'References: ' + ', '.join(finding['sourceRefs']), ''])
    if snapshot.get('template'):
        lines.extend(['## Report framework', '',
                      snapshot['template']['name'] + ' — ' + snapshot['template']['description'], ''])
        for section in snapshot.get('reportSections', []):
            lines.extend(['## ' + section['title'], '', section['body'], ''])
    review = snapshot.get('publicationReview')
    if review:
        lines.extend(['## Publication review', '',
                      'Review protocol: ' + review['policy'],
                      'Review draft: ' + review['draftId'],
                      'Independent reviewer: ' + review['approvedBy'],
                      'Approved at: ' + review['approvedAt'],
                      'Approved source preview SHA-256: ' + review['originalPreviewSha256'], ''])
    lines.extend(['## Source and provenance register', ''])
    for item in snapshot['sources']:
        lines.extend([f"- {item['ref']} — {item['label']}",
                      f"  - Integrity SHA-256: {item['integritySha256']}",
                      f"  - Assessment: {item['assessment']}"])
        m = item['metadata']
        url = _safe_url(str(m.get('sourceUrl') or m.get('url') or ''))
        if url:
            lines.append(f'  - Source URL: {url}')
        for attr, name in (('citation', 'Original citation'), ('observedAt', 'Observed'),
                           ('verificationNote', 'Analyst verification note'),
                           ('contentSha256', 'Capture content SHA-256')):
            if m.get(attr):
                lines.append(f'  - {name}: {m[attr]}')
        independent = _safe_url(str(m.get('independentSourceUrl') or ''))
        if independent:
            lines.append(f'  - Independent reference: {independent}')
    lines.extend(['', '## Analytical limitations', '', snapshot['analyticalLimitations'], '',
                  '## Methodology and caution', '', snapshot['disclaimer'], '',
                  'This is an immutable Atlas edition; create a new edition for corrections.', ''])
    return '\n'.join(lines)


def _html(snapshot: dict, header: dict) -> str:
    """Print-first, offline-safe executive report. All analyst content is escaped."""
    h = lambda value: escape(str(value or ''), quote=True)
    template = snapshot.get('template') or {}
    framework = ''
    if template:
        framework = ('<section class="framework"><div class="eyebrow">REPORT FRAMEWORK</div>'
                     '<p><strong>' + h(template['name']) + '</strong> — ' +
                     h(template['description']) + '</p></section>')
    sections = ''.join('<section class="report-section"><h2>' + h(item['title']) +
                       '</h2><p class="narrative">' + h(item['body']) + '</p></section>'
                       for item in snapshot.get('reportSections', []))
    review = snapshot.get('publicationReview')
    review_html = ''
    if review:
        review_html = ('<section><h2>Independent publication review</h2><p>'
                       'Review protocol: ' + h(review['policy']) +
                       ' · Reviewer: ' + h(review['approvedBy']) +
                       ' · Approved: ' + h(review['approvedAt']) +
                       '</p><p class="digest">Frozen preview SHA-256: ' +
                       h(review['originalPreviewSha256']) + '</p></section>')
    findings = ''.join('<article class="finding"><div class="finding-head"><h3>Finding ' +
                       str(f['number']) + '</h3><span class="confidence">' +
                       h(f['confidence']).upper() + ' CONFIDENCE</span></div><p class="narrative">' +
                       h(f['statement']) + '</p><p class="reference">Evidence: ' +
                       ', '.join(h(ref) for ref in f['sourceRefs']) + '</p></article>'
                       for f in snapshot['findings'])
    sources = ''
    for item in snapshot['sources']:
        metadata = item['metadata']
        url = _safe_url(str(metadata.get('sourceUrl') or metadata.get('url') or ''))
        independent = _safe_url(str(metadata.get('independentSourceUrl') or ''))
        sources += ('<li><strong>' + h(item['ref']) + '</strong><div>' + h(item['label']) +
                    '</div><div>Assessment: ' + h(item['assessment']) + '</div><code>SHA-256: ' +
                    h(item['integritySha256']) + '</code>')
        if url:
            sources += '<div>Source URL: ' + h(url) + '</div>'
        if metadata.get('citation'):
            sources += '<div>Original citation: ' + h(metadata['citation']) + '</div>'
        if metadata.get('verificationNote'):
            sources += '<div>Analyst verification note: ' + h(metadata['verificationNote']) + '</div>'
        if independent:
            sources += '<div>Independent reference: ' + h(independent) + '</div>'
        sources += '</li>'
    css = (
        ':root{color-scheme:light}*{box-sizing:border-box}body{font:15px/1.65 system-ui,Arial,sans-serif;'
        'max-width:960px;margin:0 auto;padding:44px 52px;color:#213345;background:white}'
        '.eyebrow{letter-spacing:.15em;font-size:11px;font-weight:750;color:#395b69}'
        '.cover{padding:32px 0 26px;border-bottom:3px solid #1a5669;margin-bottom:28px}'
        'h1{font-size:34px;line-height:1.18;letter-spacing:-.02em;margin:16px 0}'
        'h2{color:#164b5f;font-size:21px;margin:30px 0 10px;border-bottom:1px solid #dce5e9;padding-bottom:7px}'
        'h3{font-size:16px;margin:0}.meta{color:#4e626b;font-size:13px}'
        '.digest{font:11px/1.6 ui-monospace,SFMono-Regular,monospace;overflow-wrap:anywhere}'
        '.narrative{white-space:pre-wrap;overflow-wrap:anywhere}'
        '.finding{border-left:3px solid #43788b;background:#f4f8fa;padding:14px 18px;margin:16px 0;break-inside:avoid}'
        '.finding-head{display:flex;gap:16px;justify-content:space-between;align-items:center;flex-wrap:wrap}'
        '.confidence{font-size:11px;letter-spacing:.05em;font-weight:700;color:#365a6a}'
        '.reference{font-size:12px;color:#4d5c65;overflow-wrap:anywhere}'
        '.framework{padding:12px 18px;background:#eef5f6;border:1px solid #d8e7e9;margin:16px 0}'
        '.source-list li{margin:12px 0;overflow-wrap:anywhere;break-inside:avoid}'
        'code{font:11px ui-monospace,SFMono-Regular,monospace;overflow-wrap:anywhere}'
        '.caution{border-left:4px solid #a36b21;padding:14px;background:#fcf6e9;white-space:pre-wrap}'
        'footer{margin-top:42px;border-top:1px solid #d5e0e5;padding-top:14px;font-size:11px;color:#586c76}'
        '@page{size:A4;margin:18mm}@media print{body{max-width:none;padding:0;margin:0}'
        '.cover{break-after:avoid}.finding{print-color-adjust:exact;-webkit-print-color-adjust:exact}'
        'section{break-inside:avoid}}'
    )
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + h(snapshot['title']) + ' — Atlas intelligence briefing</title>'
            '<style>' + css + '</style></head><body>'
            '<header class="cover"><div class="eyebrow">ATLAS RESEARCH / ANALYST INTELLIGENCE BRIEFING</div>'
            '<h1>' + h(snapshot['title']) + '</h1><div class="meta">Investigation: ' +
            h(snapshot['projectTitle']) + ' · Graph revision ' + h(snapshot['projectVersion']) +
            '<div>Issued ' + h(header['issuedAt']) + ' by ' + h(header['issuedBy']) + '</div></div>'
            '<p class="digest">Immutable edition SHA-256: ' + h(header['sha256']) + '</p></header>'
            '<main><section><h2>Executive summary</h2><p class="narrative">' +
            h(snapshot['executiveSummary']) + '</p></section>' + framework +
            '<section><h2>Evidence-linked analyst findings</h2>' + findings + '</section>' + sections + review_html +
            '<section><h2>Source and provenance register</h2><ol class="source-list">' +
            sources + '</ol></section><section><h2>Analytical limitations</h2><p class="narrative">' +
            h(snapshot['analyticalLimitations']) + '</p></section>'
            '<section><h2>Methodology and caution</h2><p class="caution">' +
            h(snapshot['disclaimer']) + '</p></section></main>'
            '<footer>This offline report is reproducible from a frozen Atlas edition. '
            'Corrections require a new edition; cited records are not independently certified.</footer>'
            '</body></html>')


def export(db: Session, pid: str, edition_id: str, fmt: str) -> dict:
    if fmt not in ('markdown', 'html'):
        raise HTTPException(422, 'Supported formats are markdown and html')
    header = get_edition(db, pid, edition_id)
    snapshot = header['snapshot']
    return {'filename': 'atlas-briefing-' + edition_id + ('.md' if fmt == 'markdown' else '.html'),
            'mimeType': 'text/markdown;charset=utf-8' if fmt == 'markdown' else 'text/html;charset=utf-8',
            'content': _markdown(snapshot, header) if fmt == 'markdown' else _html(snapshot, header),
            'sha256': header['sha256']}
