"""v0.32.1 — reviewed, reusable report structures for an investigation.

Built-in presets are code-defined. Custom templates are immutable, case-scoped
records. Each issued briefing freezes the resolved template, never a live link.
Templates arrange analyst writing; they cannot certify claims or evidence.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, UniqueConstraint, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base
from .models import AuditEvent, Project

MAX_CASE_TEMPLATES = 40


class ReportTemplate(Base):
    """Append-only case-specific template definition."""
    __tablename__ = 'briefing_report_templates'
    __table_args__ = (
        UniqueConstraint('project_id', 'client_request_id', name='uq_briefing_template_request'),
        Index('ix_briefing_templates_project_created', 'project_id', 'created_at'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    client_request_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    sections: Mapped[list] = mapped_column(JSON, nullable=False)
    definition_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class TemplateSection(BaseModel):
    key: str = Field(min_length=3, max_length=40, pattern=r'^[a-z][a-z0-9_-]+$')
    title: str = Field(min_length=3, max_length=100)
    prompt: str = Field(default='', max_length=240)
    required: bool = True


class CreateTemplateRequest(BaseModel):
    clientRequestId: str = Field(min_length=8, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')
    confirmed: bool
    name: str = Field(min_length=4, max_length=100)
    description: str = Field(default='', max_length=500)
    sections: list[TemplateSection] = Field(min_length=1, max_length=10)


def _sha(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                  separators=(',', ':')).encode('utf-8')).hexdigest()


def _section(key: str, title: str, prompt: str, required: bool = True) -> dict:
    return {'key': key, 'title': title, 'prompt': prompt, 'required': required}


BUILTINS = (
    {'id': 'builtin:executive', 'name': 'Executive decision brief',
     'description': 'Decision-ready key judgments, implications, and action priorities.',
     'sections': [
         _section('key-judgments', 'Key judgments', 'State the most decision-relevant assessments and caveats.'),
         _section('implications', 'Operational implications', 'Explain why these findings matter to the decision maker.'),
         _section('recommended-actions', 'Recommended next steps', 'Separate proposed actions from verified facts.', False),
         _section('collection-gaps', 'Priority intelligence gaps', 'List critical unknowns and collection needs.', False),
     ]},
    {'id': 'builtin:investigation', 'name': 'Investigation assessment',
     'description': 'Analytical scope, methods, competing explanations, and collection gaps.',
     'sections': [
         _section('scope', 'Scope and objectives', 'Define the investigative question and temporal bounds.'),
         _section('method', 'Analytical method', 'Explain source selection and analytical reasoning.'),
         _section('alternatives', 'Alternative explanations', 'Consider plausible competing interpretations.'),
         _section('next-collection', 'Further collection priorities', 'Identify work needed to reduce uncertainty.', False),
     ]},
    {'id': 'builtin:monitoring', 'name': 'Monitoring situation update',
     'description': 'Timestamped change assessment with impact, outlook, and follow-up.',
     'sections': [
         _section('situation', 'Current situation', 'Summarize the state of the monitored subject.'),
         _section('changes', 'Changes since last update', 'Describe observed changes and uncertainty.'),
         _section('near-term', 'Near-term outlook', 'State conditional scenarios, not predictions of fact.', False),
         _section('follow-up', 'Monitoring and follow-up', 'Describe analyst follow-up and verification needs.', False),
     ]},
)


def _normalize(name: str, description: str, sections: list[TemplateSection]) -> dict:
    name, description = name.strip(), description.strip()
    if len(name) < 4:
        raise HTTPException(422, 'Template name must contain substantive text')
    seen = set()
    output = []
    for item in sections:
        key, title, prompt = item.key, item.title.strip(), item.prompt.strip()
        if key in seen or len(title) < 3:
            raise HTTPException(422, 'Template section keys must be unique and titles substantive')
        seen.add(key)
        output.append({'key': key, 'title': title, 'prompt': prompt, 'required': item.required})
    return {'name': name, 'description': description, 'sections': output}


def _spec(project_id: str, content: dict) -> dict:
    return {'projectId': project_id, 'name': content['name'],
            'description': content['description'], 'sections': content['sections']}


def _from_row(row: ReportTemplate) -> dict:
    spec = _spec(row.project_id, {'name': row.name, 'description': row.description,
                                 'sections': row.sections})
    if _sha(spec) != row.definition_sha256:
        raise HTTPException(409, 'Saved report template failed integrity verification')
    # Validate the stored JSON as well as its hash, including after upgrades.
    try:
        validated = [TemplateSection.model_validate(section) for section in row.sections]
        normalized = _normalize(row.name, row.description, validated)
    except (ValueError, TypeError) as exc:
        raise HTTPException(409, 'Saved report template has invalid sections') from exc
    if normalized != {'name': row.name, 'description': row.description, 'sections': row.sections}:
        raise HTTPException(409, 'Saved report template is not canonical')
    return {'id': row.id, 'kind': 'case', **normalized, 'sha256': row.definition_sha256,
            'createdBy': row.created_by, 'createdAt': row.created_at.isoformat(), 'immutable': True}


def _builtin(raw: dict) -> dict:
    content = {key: raw[key] for key in ('name', 'description', 'sections')}
    return {'id': raw['id'], 'kind': 'built-in', **content,
            'sha256': _sha({'id': raw['id'], **content}), 'immutable': True}


def resolve(db: Session, project_id: str, template_id: str) -> dict:
    if not template_id or len(template_id) > 64:
        raise HTTPException(422, 'Invalid report template selection')
    for raw in BUILTINS:
        if template_id == raw['id']:
            return _builtin(raw)
    row = db.get(ReportTemplate, template_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(422, 'Report template is not available in this investigation')
    return _from_row(row)


def list_templates(db: Session, project_id: str) -> list[dict]:
    if db.get(Project, project_id) is None:
        raise HTTPException(404, 'Investigation not found')
    rows = db.scalars(select(ReportTemplate).where(ReportTemplate.project_id == project_id)
                      .order_by(ReportTemplate.created_at.desc(), ReportTemplate.id.desc())
                      .limit(MAX_CASE_TEMPLATES)).all()
    return [_builtin(item) for item in BUILTINS] + [_from_row(row) for row in rows]


def create(db: Session, project_id: str, payload: CreateTemplateRequest, actor: str) -> dict:
    if not actor or actor == 'legacy':
        raise HTTPException(403, 'Individual authenticated investigation editor required to save a template')
    if not payload.confirmed:
        raise HTTPException(422, 'Explicit report template save confirmation required')
    content = _normalize(payload.name, payload.description, payload.sections)
    project = db.scalar(select(Project).where(Project.id == project_id).with_for_update())
    if project is None:
        raise HTTPException(404, 'Investigation not found')
    digest = _sha(_spec(project_id, content))
    existing = db.scalar(select(ReportTemplate).where(ReportTemplate.project_id == project_id,
                ReportTemplate.client_request_id == payload.clientRequestId))
    if existing is not None:
        result = _from_row(existing)
        if existing.created_by != actor or result['sha256'] != digest:
            raise HTTPException(409, 'Report template save key already used for different content')
        return result
    count = db.scalar(select(func.count()).select_from(ReportTemplate)
                      .where(ReportTemplate.project_id == project_id)) or 0
    if count >= MAX_CASE_TEMPLATES:
        raise HTTPException(409, 'Maximum report templates for investigation reached')
    row = ReportTemplate(id=str(uuid.uuid4()), project_id=project_id,
          client_request_id=payload.clientRequestId, **content, definition_sha256=digest,
          created_by=actor, created_at=datetime.now(timezone.utc))
    db.add(row)
    db.add(AuditEvent(operation='briefing_report_template_created', project_id=project_id,
                      details=f'template={row.id} actor={actor}'))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Concurrent template creation; reload saved templates') from exc
    return _from_row(row)
