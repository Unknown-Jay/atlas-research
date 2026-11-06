"""v0.30.8: bounded duplicate suggestions and analyst-approved, reversible entity merges.

A merge is a *graph editing decision*, never automatic identity attribution.
The audit journal captures the original record and every rewritten reference;
undo is permitted only when the exact post-merge graph/references are intact.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import hmac
from ipaddress import ip_address
import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .models import (Project, Node, Edge, CaseCollection, CaseSource, TemporalObservation,
                     ResearchMonitor, WorkflowRun, EntityMerge, AuditEvent)


class MergePair(BaseModel):
    sourceId: str = Field(min_length=1, max_length=100)
    targetId: str = Field(min_length=1, max_length=100)
    projectVersion: int = Field(ge=1)

    @model_validator(mode='after')
    def different_entities(self):
        if self.sourceId == self.targetId:
            raise ValueError('Choose two different entities')
        return self


class MergeApproval(MergePair):
    previewToken: str = Field(min_length=64, max_length=64, pattern=r'^[0-9a-f]{64}$')
    reason: str = Field(min_length=10, max_length=500)
    confirmed: bool = False


class MergeUndo(BaseModel):
    projectVersion: int = Field(ge=1)
    confirmed: bool = False


def _identifier(node: Node):
    external = (node.external_id or '').strip()
    if external:
        return ('external-identifier', node.type, external.casefold())
    label = (node.label or '').strip()
    if node.type == 'IP Address':
        try:
            return ('canonical-ip', node.type, str(ip_address(label)))
        except ValueError:
            return None
    if node.type == 'Domain':
        candidate = label.rstrip('.').casefold()
        return ('normalized-domain', node.type, candidate) if '.' in candidate else None
    if node.type == 'Email':
        # A matching address is a research lead, not proof two people are identical.
        return ('normalized-email', node.type, label.casefold()) if label.count('@') == 1 else None
    if node.type == 'Phone':
        return ('e164-phone', node.type, label) if label.startswith('+') and label[1:].isdigit() else None
    return None


def suggestions(project: Project, limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise HTTPException(422, 'limit must be 1 through 100')
    buckets = defaultdict(list)
    for node in project.nodes[:2000]:
        key = _identifier(node)
        if key:
            buckets[key].append(node)
    result = []
    # Each group can be large. Only bounded adjacent candidates per key.
    # No pairwise O(n^2) expansion on large duplicate sets.
    for key, nodes in sorted(buckets.items()):
        if len(nodes) < 2:
            continue
        ordered = sorted(nodes, key=lambda n: (n.ordinal, n.id))
        for node in ordered[1:]:
            result.append({'sourceId': node.id, 'sourceLabel': node.label,
                           'targetId': ordered[0].id, 'targetLabel': ordered[0].label,
                           'type': node.type, 'matchKind': key[0],
                           'basis': 'Matching stored identifier' if key[0] == 'external-identifier' else 'Matching normalized value',
                           'reviewRequired': True})
    result.sort(key=lambda item: (item['type'], item['matchKind'], item['targetId'], item['sourceId']))
    return {'projectVersion': project.version, 'total': len(result), 'suggestions': result[:limit],
            'truncated': len(result) > limit,
            'notice': 'These are possible duplicate graph records, not verified identity matches. Review original evidence before merging.'}


def _resolve_pair(project: Project, source_id: str, target_id: str):
    by_id = {n.id: n for n in project.nodes}
    source, target = by_id.get(source_id), by_id.get(target_id)
    if source is None or target is None:
        raise HTTPException(422, 'Select two existing entities from this investigation')
    if source.id == target.id:
        raise HTTPException(422, 'Choose two different entities')
    if source.type != target.type:
        raise HTTPException(422, 'Only entities of the same type may be merged')
    # Conflicting identifiers must never be silently treated as the same.
    if source.external_id and target.external_id and source.external_id.strip().casefold() != target.external_id.strip().casefold():
        raise HTTPException(422, 'Conflicting external identifiers require separate graph records')
    return source, target


def _links(db: Session, project_id: str, source_id: str, target_id: str):
    result = {}
    for key, model in [('collections', CaseCollection), ('sources', CaseSource), ('observations', TemporalObservation)]:
        rows = db.scalars(select(model).where(model.project_id == project_id)).all()
        changed = []
        for record in rows:
            original = list(record.entity_ids)
            if source_id not in original:
                continue
            replacement = []
            for entity in original:
                new = target_id if entity == source_id else entity
                if new not in replacement:
                    replacement.append(new)
            changed.append({'id': record.id, 'before': original, 'after': replacement})
        result[key] = changed
    return result


def _safety(db: Session, project_id: str, source_id: str):
    active = db.scalars(select(WorkflowRun.id).where(
        WorkflowRun.project_id == project_id, WorkflowRun.status.in_(['queued', 'running']))).first()
    if active:
        raise HTTPException(409, 'Complete or cancel active workflows before merging entities')
    monitors = db.scalars(select(ResearchMonitor.id).where(
        ResearchMonitor.project_id == project_id, ResearchMonitor.entity_id == source_id)).first()
    if monitors:
        raise HTTPException(409, 'Remove or reassign monitors of the source entity before merging')


def _node_dict(n: Node):
    return {'project_id': n.project_id, 'id': n.id, 'ordinal': n.ordinal, 'type': n.type,
            'label': n.label, 'x': n.x, 'y': n.y, 'description': n.description,
            'citation': n.citation, 'url': n.url, 'external_id': n.external_id}


def _edge_dict(e: Edge):
    return {'project_id': e.project_id, 'id': e.id, 'ordinal': e.ordinal, 'source': e.source,
            'target': e.target, 'label': e.label, 'confidence': e.confidence,
            'citation': e.citation, 'url': e.url, 'notes': e.notes,
            'provider': e.provider, 'observed_at': e.observed_at}


def _graph_sha(project: Project):
    nodes = sorted((_node_dict(n) for n in project.nodes), key=lambda n: (n['ordinal'], n['id']))
    edges = sorted((_edge_dict(e) for e in project.edges), key=lambda e: (e['ordinal'], e['id']))
    payload = {'nodes': nodes, 'edges': edges}
    return sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def preview(project: Project, db: Session, pair: MergePair):
    if project.version != pair.projectVersion:
        raise HTTPException(409, 'Investigation changed; refresh before reviewing the merge')
    source, target = _resolve_pair(project, pair.sourceId, pair.targetId)
    changed = [e for e in project.edges if source.id in (e.source, e.target)]
    loops = [e for e in changed if (target.id if e.source == source.id else e.source) ==
             (target.id if e.target == source.id else e.target)]
    links = _links(db, project.id, source.id, target.id)
    _safety(db, project.id, source.id)
    result = {'projectVersion': project.version, 'source': _node_dict(source), 'target': _node_dict(target),
            'redirectedRelationships': len(changed) - len(loops),
            'collapsedSelfRelationships': len(loops),
            'originalRelationships': [_edge_dict(e) for e in changed],
            'linkedCollections': len(links['collections']), 'linkedSources': len(links['sources']),
            'linkedObservations': len(links['observations']),
            'warning': 'Source metadata and original links are retained in a reversal journal and automatic graph snapshot. Unmerge is blocked if the graph or linked evidence later changes.'}
    # Bind approval to the exact reviewed graph, original evidence, and linked references.
    result['previewToken'] = sha256(json.dumps({'preview': result, 'links': links,
           'graphSha': _graph_sha(project)}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return result


def _cas(db: Session, project: Project, expected: int):
    stamp = datetime.now(timezone.utc)
    updated = db.execute(update(Project).where(Project.id == project.id, Project.version == expected)
                         .values(version=expected + 1, updated_at=stamp))
    if updated.rowcount != 1:
        raise HTTPException(409, 'Investigation revision changed; reload before continuing')
    project.version = expected + 1
    project.updated_at = stamp


def _apply_links(db: Session, project_id: str, links: dict, side: str, *, verify: str | None = None):
    for key, model in [('collections', CaseCollection), ('sources', CaseSource), ('observations', TemporalObservation)]:
        for item in links[key]:
            record = db.get(model, item['id'])
            if record is None or record.project_id != project_id:
                raise HTTPException(409, 'Linked evidence was removed after the merge')
            if verify is not None and list(record.entity_ids) != item[verify]:
                raise HTTPException(409, 'Linked evidence changed; automatic unmerge is unsafe')
            record.entity_ids = list(item[side])


def apply(project: Project, db: Session, approval: MergeApproval, snapshot_factory, actor_id: str | None):
    if not approval.confirmed:
        raise HTTPException(422, 'Explicit analyst confirmation is required')
    if project.version != approval.projectVersion:
        raise HTTPException(409, 'Investigation changed; preview the merge again')
    reviewed = preview(project, db, approval)
    if not hmac.compare_digest(reviewed['previewToken'], approval.previewToken):
        raise HTTPException(409, 'Merge preview is stale; review the latest evidence before merging')
    source, target = _resolve_pair(project, approval.sourceId, approval.targetId)
    _safety(db, project.id, source.id)
    links = _links(db, project.id, source.id, target.id)
    original_edges = [_edge_dict(e) for e in project.edges if source.id in (e.source, e.target)]
    before_node = _node_dict(source)
    _cas(db, project, approval.projectVersion)
    recovery = snapshot_factory(db, project, 'Before entity merge',
                                f'Original graph for entity merge; operation maintained in merge journal')
    # Snapshot records the pre-merge graph but should carry its original revision.
    recovery.graph_version = approval.projectVersion
    recovery.graph['version'] = approval.projectVersion
    for edge in list(project.edges):
        if source.id not in (edge.source, edge.target):
            continue
        new_source = target.id if edge.source == source.id else edge.source
        new_target = target.id if edge.target == source.id else edge.target
        if new_source == new_target:
            project.edges.remove(edge)
        else:
            edge.source, edge.target = new_source, new_target
    project.nodes.remove(source)
    _apply_links(db, project.id, links, 'after')
    record = EntityMerge(id=str(uuid4()), project_id=project.id, source_id=source.id,
                         target_id=target.id, actor_user_id=actor_id,
                         explanation=approval.reason.strip(), before={
                             'sourceNode': before_node, 'originalEdges': original_edges, 'links': links,
                         }, post_graph_sha=_graph_sha(project), snapshot_id=recovery.id,
                         applied_version=project.version)
    db.add(record)
    db.add(AuditEvent(operation='entity_merged', project_id=project.id,
                      details=f'edges={len(original_edges)} version={project.version}'))
    db.commit()
    return {'mergeId': record.id, 'version': project.version, 'snapshotId': recovery.id,
            'redirectedRelationships': len(original_edges),
            'linkedEvidenceUpdated': sum(map(len, links.values())), 'undoAvailable': True}


def undo(project: Project, db: Session, record: EntityMerge, payload: MergeUndo, snapshot_factory):
    if not payload.confirmed:
        raise HTTPException(422, 'Explicit unmerge confirmation is required')
    if record.project_id != project.id:
        raise HTTPException(404, 'Entity merge not found')
    if record.undone_at is not None:
        raise HTTPException(409, 'This merge has already been reversed')
    if project.version != payload.projectVersion or project.version != record.applied_version:
        raise HTTPException(409, 'Investigation changed after merge; automatic unmerge is unavailable. Review the saved recovery snapshot.')
    if _graph_sha(project) != record.post_graph_sha:
        raise HTTPException(409, 'Graph changed since merge; automatic unmerge is unsafe')
    source = record.before['sourceNode']
    if source['id'] in {n.id for n in project.nodes} or record.target_id not in {n.id for n in project.nodes}:
        raise HTTPException(409, 'Merge endpoints changed; automatic unmerge is unsafe')
    _safety(db, project.id, record.source_id)
    links = record.before['links']
    # Validate the *entire* inverse before mutating anything.
    for key, model in [('collections', CaseCollection), ('sources', CaseSource), ('observations', TemporalObservation)]:
        for item in links[key]:
            row = db.get(model, item['id'])
            if row is None or row.project_id != project.id or list(row.entity_ids) != item['after']:
                raise HTTPException(409, 'Linked evidence changed; automatic unmerge is unsafe')
    _cas(db, project, payload.projectVersion)
    recovery = snapshot_factory(db, project, 'Before entity unmerge', 'Automatic recovery point before reversal')
    recovery.graph_version = payload.projectVersion
    recovery.graph['version'] = payload.projectVersion
    project.nodes.append(Node(**source))
    by_edge = {e.id: e for e in project.edges}
    for original in record.before['originalEdges']:
        edge = by_edge.get(original['id'])
        if edge is None:
            project.edges.append(Edge(**original))
        else:
            edge.source = original['source']
            edge.target = original['target']
    _apply_links(db, project.id, links, 'before', verify='after')
    record.undone_at = datetime.now(timezone.utc)
    db.add(AuditEvent(operation='entity_merge_reversed', project_id=project.id,
                      details=f'version={project.version}'))
    db.commit()
    return {'reversed': True, 'version': project.version, 'snapshotId': recovery.id,
            'restoredEntityId': record.source_id}


def history(db: Session, project_id: str, limit: int = 20):
    if not 1 <= limit <= 50:
        raise HTTPException(422, 'limit must be 1 through 50')
    records = db.scalars(select(EntityMerge).where(EntityMerge.project_id == project_id)
                         .order_by(EntityMerge.created_at.desc(), EntityMerge.id.desc()).limit(limit)).all()
    return [{'id': r.id, 'sourceId': r.source_id, 'targetId': r.target_id,
             'reason': r.explanation, 'appliedVersion': r.applied_version,
             'createdAt': r.created_at.isoformat() if r.created_at else '',
             'undoneAt': r.undone_at.isoformat() if r.undone_at else None,
             'snapshotId': r.snapshot_id} for r in records]
