"""v0.29.3: local evidence digests, deliberate integrity checkpoints, and audit review.

Hashes cover the persisted *record values*, not remote source authenticity. The
checkpoint chain is held in the same database and is NOT a cryptographic
signature, a trusted timestamp, or an immutable external audit log.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (AuditEvent, CaseSource, EvidenceCapture, EvidenceCheckpoint, Project,
                     TemporalObservation)

MAX_CHECKPOINTS = 100
MAX_DISPLAY_RECORDS = 150
MAX_AUDIT_EVENTS = 100


def _instant(value):
    if value is None:
        return ''
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat(timespec='microseconds')
    return str(value)


def _hash(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':'), allow_nan=False)
    return sha256(canonical.encode('utf-8')).hexdigest()


def record_payload(kind, record):
    """Explicit fields define a stable digest independent of ORM internals."""
    if kind == 'node':
        return dict(id=record.id, ordinal=record.ordinal, type=record.type,
                    label=record.label, x=getattr(record, 'x', 0), y=getattr(record, 'y', 0),
                    description=record.description, citation=record.citation,
                    url=record.url, externalId=getattr(record, 'external_id', ''))
    if kind == 'edge':
        return dict(id=record.id, ordinal=record.ordinal, source=record.source,
                    target=record.target, label=record.label, confidence=getattr(record, 'confidence', 'Unverified'),
                    citation=getattr(record, 'citation', ''), url=getattr(record, 'url', ''),
                    notes=getattr(record, 'notes', ''),
                    provider=getattr(record, 'provider', ''),
                    observedAt=getattr(record, 'observed_at', ''))
    if kind == 'source':
        return dict(id=record.id, title=record.title, url=record.url,
                    citation=record.citation, notes=record.notes,
                    entityIds=sorted(record.entity_ids or []),
                    observedAt=record.observed_at, createdAt=_instant(record.created_at))
    if kind == 'observation':
        return dict(id=record.id, title=record.title, kind=record.kind,
                    startAt=record.start_at, endAt=record.end_at,
                    locationLabel=record.location_label,
                    latitude=record.latitude, longitude=record.longitude,
                    entityIds=sorted(record.entity_ids or []), confidence=record.confidence,
                    citation=record.citation, sourceUrl=record.source_url,
                    notes=record.notes, recordedAt=_instant(record.recorded_at))
    if kind == 'capture':
        from .evidence_capture import metadata
        return {**metadata(record), 'metadataSha256': record.metadata_sha256,
                'actualContentSha256': sha256(record.content).hexdigest()}
    if kind == 'run':
        return dict(id=record.id, ordinal=record.ordinal, provider=record.provider,
                    subject=record.subject, count=record.count, at=record.at)
    raise ValueError('Unsupported evidence record type')


def record_digest(kind, record):
    return _hash({'kind': kind, 'record': record_payload(kind, record)})


def evidence_manifest(project: Project, sources, observations, captures=None):
    """Hash a deterministic, complete view of the current saved evidence."""
    groups = (
        ('node', project.nodes), ('edge', project.edges),
        ('source', sources), ('observation', observations), ('run', project.runs),
    )
    # Preserve pre-v0.31.1 canonical hashes when no captures are present.
    if captures:
        groups += (('capture', captures),)
    entries = sorted(({'kind': kind, 'id': str(row.id), 'sha256': record_digest(kind, row)}
                      for kind, records in groups for row in records),
                     key=lambda row: (row['kind'], row['id']))
    counts = {kind: len(records) for kind, records in groups}
    payload = {'projectId': project.id, 'projectVersion': project.version,
               'projectTitle': project.title, 'isDemo': project.is_demo,
               'records': entries}
    return {'sha256': _hash(payload), 'recordCount': len(entries),
            'counts': counts, 'records': entries}


def load_manifest(db: Session, project: Project):
    sources = db.scalars(select(CaseSource).where(CaseSource.project_id == project.id)).all()
    observations = db.scalars(select(TemporalObservation).where(
        TemporalObservation.project_id == project.id)).all()
    captures = db.scalars(select(EvidenceCapture).where(
        EvidenceCapture.project_id == project.id)).all()
    return evidence_manifest(project, sources, observations, captures)


def _chain_payload(checkpoint):
    return {'id': checkpoint.id, 'projectId': checkpoint.project_id,
            'projectVersion': checkpoint.project_version, 'at': _instant(checkpoint.created_at),
            'sha256': checkpoint.snapshot_sha256, 'previousHash': checkpoint.previous_hash,
            'note': checkpoint.note, 'recordCount': checkpoint.record_count}


def chain_digest(checkpoint):
    return _hash(_chain_payload(checkpoint))


def list_checkpoints(db: Session, project_id: str):
    return db.scalars(select(EvidenceCheckpoint).where(
        EvidenceCheckpoint.project_id == project_id).order_by(EvidenceCheckpoint.id.asc())).all()


def create_checkpoint(db: Session, project: Project, note=''):
    """Single-transaction checkpoint; locking protects the append point in PostgreSQL."""
    db.execute(select(Project.id).where(Project.id == project.id).with_for_update()).first()
    checkpoints = list_checkpoints(db, project.id)
    if len(checkpoints) >= MAX_CHECKPOINTS:
        raise ValueError(f'Limit of {MAX_CHECKPOINTS} integrity checkpoints reached')
    manifest = load_manifest(db, project)
    previous = checkpoints[-1].chain_sha256 if checkpoints else ''
    checkpoint = EvidenceCheckpoint(
        project_id=project.id, project_version=project.version,
        created_at=datetime.now(timezone.utc), note=note,
        snapshot_sha256=manifest['sha256'], previous_hash=previous,
        record_count=manifest['recordCount'], chain_sha256='',
    )
    # This record ID is allocated by the database on flush, before chain hashing.
    db.add(checkpoint)
    db.flush()
    checkpoint.chain_sha256 = chain_digest(checkpoint)
    db.add(AuditEvent(operation='evidence_checkpoint', project_id=project.id,
                      details=f'version={project.version} records={manifest["recordCount"]}'))
    db.commit()
    return checkpoint.id


def provenance_overview(db: Session, project: Project):
    manifest = load_manifest(db, project)
    checkpoints = list_checkpoints(db, project.id)
    checkpoint_rows = []
    expected = ''
    chain_ok = True
    for checkpoint in checkpoints:
        valid = (checkpoint.previous_hash == expected and
                 checkpoint.chain_sha256 == chain_digest(checkpoint))
        chain_ok = chain_ok and valid
        expected = checkpoint.chain_sha256
        if not chain_ok:
            status = 'chain_broken'
        elif checkpoint.snapshot_sha256 == manifest['sha256']:
            status = 'matches_current'
        elif checkpoint.project_version != project.version:
            status = 'historical_revision'
        else:
            status = 'different_content'
        checkpoint_rows.append({
            'id': checkpoint.id, 'createdAt': _instant(checkpoint.created_at),
            'projectVersion': checkpoint.project_version,
            'sha256': checkpoint.snapshot_sha256,
            'chainSha256': checkpoint.chain_sha256,
            'previousHash': checkpoint.previous_hash,
            'recordCount': checkpoint.record_count, 'note': checkpoint.note,
            'chainValid': chain_ok, 'status': status,
        })
    audits = db.scalars(select(AuditEvent).where(AuditEvent.project_id == project.id)
                        .order_by(AuditEvent.id.desc()).limit(MAX_AUDIT_EVENTS)).all()
    return {
        'projectId': project.id, 'projectVersion': project.version,
        'algorithm': 'SHA-256', 'canonicalization': 'atlas-evidence-manifest/1',
        'sha256': manifest['sha256'], 'counts': manifest['counts'],
        'recordCount': manifest['recordCount'],
        'records': manifest['records'][:MAX_DISPLAY_RECORDS],
        'recordsTruncated': len(manifest['records']) > MAX_DISPLAY_RECORDS,
        'checkpoints': list(reversed(checkpoint_rows)),
        'chainValid': chain_ok, 'audit': [
            {'id': event.id, 'at': _instant(event.at),
             'operation': event.operation, 'details': event.details}
            for event in audits],
        'limitations': (
            'Digests cover saved Atlas record values and detect differences from a checkpoint. '
            'They do not validate external sources, prove when material was first collected, '
            'prevent an administrator from rewriting the database, or establish legal chain of custody. '
            'The audit log is operational metadata, not a complete history of record contents.'
        ),
    }
