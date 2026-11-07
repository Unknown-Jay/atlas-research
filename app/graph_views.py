"""v0.31.2: bounded SQL graph searches and reusable project-scoped filter views.

A view is a *query definition*, never a copy of evidence or a graph mutation.
No external requests or raw user-generated SQL are executed.
"""
from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, or_, select, update, delete, func
from sqlalchemy.orm import Session, aliased
from typing import Literal

from .models import Node, Edge, Project, SavedGraphView, AuditEvent

ENTITY_TYPES = frozenset({'Phone','Domain','Website','IP Address','Organization','Person','Email',
                          'Username','Place','Document','Event','Dataset'})
MAX_VIEWS = 40


class Filters(BaseModel):
    model_config = ConfigDict(extra='forbid')
    entityText: str = Field(default='', max_length=130)
    relationshipText: str = Field(default='', max_length=130)
    entityTypes: list[str] = Field(default_factory=list, max_length=12)
    evidence: Literal['all', 'source-backed', 'documented'] = 'all'
    maxNodes: int = Field(default=100, ge=1, le=200)
    maxEdges: int = Field(default=150, ge=1, le=300)

    @field_validator('entityTypes')
    @classmethod
    def known_unique_types(cls, value):
        if len(value) != len(set(value)) or set(value) - ENTITY_TYPES:
            raise ValueError('Entity types must be distinct and recognized by Atlas')
        return sorted(value)

    @field_validator('entityText', 'relationshipText')
    @classmethod
    def trim_text(cls, value):
        return value.strip()


class QueryInput(Filters):
    projectVersion: int = Field(ge=1)


class ViewInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=100)
    filters: Filters
    expectedVersion: int | None = Field(default=None, ge=1)

    @field_validator('name')
    @classmethod
    def trimmed_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError('View name must not be blank')
        return value


def _like(value: str):
    # Escape SQL wildcard characters; input is literal substring text.
    value = value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{value}%'


def _node_text(alias, term: str):
    needle = _like(term)
    return or_(alias.label.ilike(needle, escape='\\'),
               alias.description.ilike(needle, escape='\\'),
               alias.citation.ilike(needle, escape='\\'),
               alias.external_id.ilike(needle, escape='\\'),
               alias.url.ilike(needle, escape='\\'))


def _edge_filters(model, filters: Filters):
    terms = []
    if filters.evidence in {'source-backed', 'documented'}:
        terms.append(or_(model.citation != '', model.url != ''))
    if filters.evidence == 'documented':
        terms.append(model.confidence == 'Documented')
    if filters.relationshipText:
        needle = _like(filters.relationshipText)
        terms.append(or_(model.label.ilike(needle, escape='\\'),
                         model.citation.ilike(needle, escape='\\'),
                         model.notes.ilike(needle, escape='\\'),
                         model.provider.ilike(needle, escape='\\')))
    return terms


def _node_dict(n):
    return {'id': n.id, 'label': n.label, 'type': n.type, 'x': n.x, 'y': n.y,
            'citation': n.citation, 'url': n.url, 'externalId': n.external_id}


def _edge_dict(e):
    return {'id': e.id, 'source': e.source, 'target': e.target, 'label': e.label,
            'confidence': e.confidence, 'citation': e.citation, 'url': e.url,
            'provider': e.provider}


def search(db: Session, project_id: str, filters: Filters, *, project_version: int) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, 'Project not found')
    if project.version != project_version:
        raise HTTPException(409, 'Graph revision changed; refresh the investigation before searching')

    node_filter = [Node.project_id == project_id]
    if filters.entityTypes:
        node_filter.append(Node.type.in_(filters.entityTypes))
    if filters.entityText:
        node_filter.append(_node_text(Node, filters.entityText))
    edge_filter = [Edge.project_id == project_id, *_edge_filters(Edge, filters)]

    if filters.relationshipText:
        # Edge-first query means a rare relationship is found even on a large graph
        # whose first 200 nodes do not match that relationship.
        src, dst = aliased(Node), aliased(Node)
        statement = (select(Edge)
            .join(src, and_(src.project_id == Edge.project_id, src.id == Edge.source))
            .join(dst, and_(dst.project_id == Edge.project_id, dst.id == Edge.target))
            .where(*edge_filter))
        if filters.entityTypes:
            statement = statement.where(src.type.in_(filters.entityTypes), dst.type.in_(filters.entityTypes))
        if filters.entityText:
            statement = statement.where(or_(_node_text(src, filters.entityText),
                                             _node_text(dst, filters.entityText)))
        candidates = db.scalars(statement.order_by(Edge.ordinal, Edge.id)
                                .limit(filters.maxEdges + 1)).all()
        truncated = len(candidates) > filters.maxEdges
        accepted = []
        identifiers = set()
        for edge in candidates[:filters.maxEdges]:
            proposed = identifiers | {edge.source, edge.target}
            if len(proposed) > filters.maxNodes:
                truncated = True
                continue
            identifiers = proposed
            accepted.append(edge)
        node_rows = db.scalars(select(Node).where(Node.project_id == project_id,
                                                   Node.id.in_(identifiers))
                              .order_by(Node.ordinal, Node.id)).all() if identifiers else []
        edge_rows = accepted
    else:
        candidates = db.scalars(select(Node).where(*node_filter)
                                .order_by(Node.ordinal, Node.id)
                                .limit(filters.maxNodes + 1)).all()
        truncated = len(candidates) > filters.maxNodes
        node_rows = candidates[:filters.maxNodes]
        identifiers = {row.id for row in node_rows}
        if identifiers:
            candidates = db.scalars(select(Edge).where(*edge_filter,
                                     Edge.source.in_(identifiers), Edge.target.in_(identifiers))
                .order_by(Edge.ordinal, Edge.id).limit(filters.maxEdges + 1)).all()
            truncated = truncated or len(candidates) > filters.maxEdges
            edge_rows = candidates[:filters.maxEdges]
        else:
            edge_rows = []

    # A second revision check detects a concurrent graph replacement during read.
    current_version = db.scalar(select(Project.version).where(Project.id == project_id))
    if current_version != project_version:
        raise HTTPException(409, 'Graph revision changed while searching; retry')
    return {'projectId': project_id, 'projectVersion': project_version,
            'nodes': [_node_dict(n) for n in node_rows],
            'edges': [_edge_dict(e) for e in edge_rows],
            'nodeCount': len(node_rows), 'edgeCount': len(edge_rows),
            'truncated': bool(truncated), 'graphModified': False,
            'notice': 'Filter results are investigative leads; evidence quality is not identity or attribution proof.'}


def serialize_view(row: SavedGraphView) -> dict:
    return {'id': row.id, 'projectId': row.project_id, 'name': row.name,
            'filters': row.filters, 'version': row.version,
            'createdAt': row.created_at.isoformat(), 'updatedAt': row.updated_at.isoformat()}


def list_views(db: Session, project_id: str) -> list[dict]:
    return [serialize_view(row) for row in db.scalars(select(SavedGraphView)
            .where(SavedGraphView.project_id == project_id)
            .order_by(SavedGraphView.name, SavedGraphView.id).limit(MAX_VIEWS + 1)).all()]


def require_view(db: Session, project_id: str, view_id: str) -> SavedGraphView:
    row = db.get(SavedGraphView, view_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(404, 'Saved graph view not found')
    return row


def create_view(db: Session, project_id: str, payload: ViewInput, actor_id: str = '') -> dict:
    if payload.expectedVersion is not None:
        raise HTTPException(422, 'New views cannot specify expectedVersion')
    # Serialize concurrent creations for a project on PostgreSQL so the
    # per-investigation 40-view cap cannot be bypassed by parallel requests.
    db.execute(select(Project.id).where(Project.id == project_id).with_for_update()).first()
    if db.scalar(select(func.count()).select_from(SavedGraphView)
                 .where(SavedGraphView.project_id == project_id)) >= MAX_VIEWS:
        raise HTTPException(409, 'Maximum of 40 saved views per investigation')
    now = datetime.now(timezone.utc)
    row = SavedGraphView(id=str(uuid.uuid4()), project_id=project_id, name=payload.name,
                         filters=payload.filters.model_dump(), version=1,
                         actor_user_id=actor_id, created_at=now, updated_at=now)
    db.add(row)
    db.add(AuditEvent(operation='graph_view_saved', project_id=project_id, details=''))
    db.commit()
    return serialize_view(row)


def update_view(db: Session, project_id: str, view_id: str, payload: ViewInput) -> dict:
    if payload.expectedVersion is None:
        raise HTTPException(422, 'expectedVersion is required to update a saved view')
    claimed = db.execute(update(SavedGraphView).where(
        SavedGraphView.id == view_id, SavedGraphView.project_id == project_id,
        SavedGraphView.version == payload.expectedVersion).values(
        name=payload.name, filters=payload.filters.model_dump(),
        version=payload.expectedVersion + 1, updated_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        db.rollback()
        require_view(db, project_id, view_id)
        raise HTTPException(409, 'Saved view changed; reload before updating')
    db.add(AuditEvent(operation='graph_view_updated', project_id=project_id, details=''))
    db.commit()
    return serialize_view(require_view(db, project_id, view_id))


def delete_view(db: Session, project_id: str, view_id: str, version: int) -> dict:
    claimed = db.execute(delete(SavedGraphView).where(
        SavedGraphView.id == view_id, SavedGraphView.project_id == project_id,
        SavedGraphView.version == version).execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        db.rollback()
        require_view(db, project_id, view_id)
        raise HTTPException(409, 'Saved view changed; reload before deleting')
    db.add(AuditEvent(operation='graph_view_deleted', project_id=project_id, details=''))
    db.commit()
    return {'deleted': True}
