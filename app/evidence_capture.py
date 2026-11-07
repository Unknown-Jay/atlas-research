"""Project-scoped, upload-only source preservation. No URL fetching or active HTML rendering.

A SHA-256 digest detects accidental or unauthorized byte changes relative to the
stored reference. It does not authenticate the publisher or provide trusted time.
"""
from __future__ import annotations

import base64
import binascii
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import AuditEvent, CaseSource, EvidenceCapture, Node, Project

TEXT_MAX_BYTES = 512 * 1024
IMAGE_MAX_BYTES = 2 * 1024 * 1024
MAX_CAPTURES = 50
MEDIA = {'text/plain': '.txt', 'text/html': '.html', 'image/png': '.png', 'image/jpeg': '.jpg'}
SUPPORTED_METHODS = {'analyst_paste', 'analyst_upload'}


class CaptureInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    projectVersion: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=160)
    sourceUrl: str = Field(default='', max_length=1000)
    citation: str = Field(default='', max_length=600)
    notes: str = Field(default='', max_length=1200)
    observedAt: str = Field(default='', max_length=50)
    sourceId: str = Field(default='', max_length=36)
    entityIds: list[str] = Field(default_factory=list, max_length=20)
    collectionMethod: str
    mediaType: str
    filename: str = Field(default='', max_length=120)
    contentBase64: str = Field(min_length=1, max_length=3_000_000)

    @field_validator('title')
    @classmethod
    def trimmed_title(cls, value):
        if not value.strip():
            raise ValueError('Title is required')
        return value.strip()

    @field_validator('sourceUrl')
    @classmethod
    def validate_reference_url(cls, value):
        if not value:
            return value
        parsed = urlsplit(value)
        # The URL is captured as analyst metadata, never fetched by Atlas.
        if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Use a public HTTP(S) source URL without embedded credentials')
        if any(ord(char) < 32 for char in value):
            raise ValueError('Invalid source URL')
        return value


def _timestamp(value):
    if not value:
        return ''
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat(timespec='microseconds')
    return str(value)


def metadata(record):
    """Canonical metadata frozen at insertion, including bytes length and content SHA."""
    return {
        'id': record.id, 'projectId': record.project_id,
        'sourceId': record.source_id, 'entityRefs': record.entity_refs,
        'title': record.title, 'sourceUrl': record.source_url,
        'citation': record.citation, 'notes': record.notes,
        'observedAt': record.observed_at, 'actorUserId': record.actor_user_id,
        'collectionMethod': record.collection_method,
        'filename': record.original_filename, 'mediaType': record.media_type,
        'bytes': record.content_bytes, 'contentSha256': record.content_sha256,
        'capturedAt': _timestamp(record.created_at),
    }


def metadata_digest(record):
    value = json.dumps(metadata(record), ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False)
    return sha256(value.encode('utf-8')).hexdigest()


def verify(record):
    actual = sha256(record.content).hexdigest()
    return {'verified': actual == record.content_sha256 and
            len(record.content) == record.content_bytes and
            metadata_digest(record) == record.metadata_sha256,
            'contentSha256': record.content_sha256, 'actualSha256': actual,
            'metadataSha256': record.metadata_sha256}


def view(record):
    return {**metadata(record), 'metadataSha256': record.metadata_sha256}


def _decode(payload):
    if payload.mediaType not in MEDIA:
        raise HTTPException(422, 'Only UTF-8 text/HTML and PNG/JPEG screenshots are supported')
    if payload.collectionMethod not in SUPPORTED_METHODS:
        raise HTTPException(422, 'Unsupported analyst collection method')
    if payload.collectionMethod == 'analyst_paste' and payload.mediaType.startswith('image/'):
        raise HTTPException(422, 'Images must be uploaded as files')
    limit = TEXT_MAX_BYTES if payload.mediaType.startswith('text/') else IMAGE_MAX_BYTES
    if len(payload.contentBase64) > ((limit + 2) // 3 * 4) + 4:
        raise HTTPException(413, 'Capture exceeds per-file size limit')
    try:
        content = base64.b64decode(payload.contentBase64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, 'Invalid base64 evidence content') from None
    if not content or len(content) > limit:
        raise HTTPException(413, 'Capture is empty or exceeds size limit')
    if payload.mediaType.startswith('text/'):
        try:
            content.decode('utf-8', errors='strict')
        except UnicodeDecodeError:
            raise HTTPException(422, 'Source text must be valid UTF-8') from None
    if payload.mediaType == 'image/png' and not content.startswith(b'\x89PNG\r\n\x1a\n'):
        raise HTTPException(422, 'Invalid PNG header')
    if payload.mediaType == 'image/jpeg' and not (content.startswith(b'\xff\xd8\xff') and content.endswith(b'\xff\xd9')):
        raise HTTPException(422, 'Invalid JPEG file')
    return content


def create(db: Session, project: Project, payload: CaptureInput, actor_id: str = ''):
    if payload.projectVersion != project.version:
        raise HTTPException(409, 'Investigation changed; review current entities before capturing evidence')
    if len(set(payload.entityIds)) != len(payload.entityIds):
        raise HTTPException(422, 'Repeated linked entity')
    nodes = db.scalars(select(Node).where(Node.project_id == project.id,
                                         Node.id.in_(payload.entityIds))).all() if payload.entityIds else []
    if len(nodes) != len(payload.entityIds):
        raise HTTPException(422, 'Unknown linked entity')
    if payload.sourceId:
        row = db.get(CaseSource, payload.sourceId)
        if row is None or row.project_id != project.id:
            raise HTTPException(422, 'Registered source is not in this investigation')
    contents = _decode(payload)
    # Locking the owning project serializes the 50-capture limit on PostgreSQL.
    db.execute(select(Project.id).where(Project.id == project.id).with_for_update()).first()
    count = db.scalar(select(func.count()).select_from(EvidenceCapture).where(
        EvidenceCapture.project_id == project.id))
    if count >= MAX_CAPTURES:
        raise HTTPException(429, 'Maximum 50 captures per investigation')
    capture = EvidenceCapture(
        id=str(uuid4()), project_id=project.id, title=payload.title,
        source_id=payload.sourceId, entity_refs=[{'id': n.id, 'type': n.type, 'label': n.label}
                                                       for n in sorted(nodes, key=lambda n: n.id)],
        source_url=payload.sourceUrl, citation=payload.citation, notes=payload.notes,
        observed_at=payload.observedAt, actor_user_id=actor_id or '',
        collection_method=payload.collectionMethod, original_filename=payload.filename.split('/')[-1].split('\\')[-1],
        media_type=payload.mediaType, content=contents, content_bytes=len(contents),
        content_sha256=sha256(contents).hexdigest(), metadata_sha256='',
        created_at=datetime.now(timezone.utc))
    capture.metadata_sha256 = metadata_digest(capture)
    db.add(capture)
    db.add(AuditEvent(operation='evidence_captured', project_id=project.id,
                      details=f'capture={capture.id} type={payload.mediaType} bytes={len(contents)}'))
    db.commit()
    return view(capture)


def get_capture(db: Session, project_id: str, capture_id: str):
    row = db.get(EvidenceCapture, capture_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(404, 'Evidence capture not found')
    return row


def manifest(rows):
    entries = [view(row) for row in rows]
    canonical = json.dumps(entries, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':'), allow_nan=False)
    return {'algorithm': 'SHA-256', 'schema': 'atlas-evidence-capture-manifest/1',
            'manifestSha256': sha256(canonical.encode()).hexdigest(),
            'captures': entries, 'count': len(entries),
            'limitations': ('This manifest checks Atlas-stored records, not the authenticity '
                            'of third-party websites or independently trusted collection time.')}
