"""Normalized research entities, links and import audit."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Float, String, Text, JSON, UniqueConstraint, Index, LargeBinary
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    nodes: Mapped[list["Node"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Node.ordinal")
    edges: Mapped[list["Edge"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="Edge.ordinal")
    runs: Mapped[list["TransformRun"]] = relationship(back_populates="project", cascade="all, delete-orphan", order_by="TransformRun.ordinal")
    saved_views: Mapped[list["SavedGraphView"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ScenarioDraft(Base):
    __tablename__ = "scenario_drafts"
    __table_args__ = (Index("ix_scenario_drafts_project_updated", "project_id", "updated_at", "id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    plan: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class Node(Base):
    __tablename__ = "nodes"
    __table_args__ = (Index("ix_nodes_project_ordinal_id", "project_id", "ordinal", "id"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(130), nullable=False)
    x: Mapped[float] = mapped_column(Float, default=0)
    y: Mapped[float] = mapped_column(Float, default=0)
    description: Mapped[str] = mapped_column(Text, default="")
    citation: Mapped[str] = mapped_column(String(600), default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    external_id: Mapped[str] = mapped_column(String(80), default="")
    project: Mapped[Project] = relationship(back_populates="nodes")


class Edge(Base):
    __tablename__ = "edges"
    __table_args__ = (Index("ix_edges_project_ordinal_id", "project_id", "ordinal", "id"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    target: Mapped[str] = mapped_column(String(100), nullable=False)
    label: Mapped[str] = mapped_column(String(130), nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), default="Unverified")
    citation: Mapped[str] = mapped_column(String(600), default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    provider: Mapped[str] = mapped_column(String(60), default="")
    observed_at: Mapped[str] = mapped_column(String(40), default="")
    project: Mapped[Project] = relationship(back_populates="edges")


class SavedGraphView(Base):
    """Versioned, reusable filter definition; never stores a graph data copy."""
    __tablename__ = "saved_graph_views"
    __table_args__ = (Index("ix_saved_graph_views_project_name", "project_id", "name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    filters: Mapped[dict] = mapped_column(JSON, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    actor_user_id: Mapped[str] = mapped_column(String(36), nullable=False, default="")
    project: Mapped[Project] = relationship(back_populates="saved_views")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SavedGraphHub(Base):
    __tablename__ = "saved_graph_hubs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    view_id: Mapped[str] = mapped_column(ForeignKey("saved_graph_views.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    node_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    label_size: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)


class TransformRun(Base):
    __tablename__ = "transform_runs"
    __table_args__ = (Index("ix_transform_runs_project_ordinal_id", "project_id", "ordinal", "id"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    subject: Mapped[str] = mapped_column(String(130), nullable=False)
    count: Mapped[int] = mapped_column(Integer, default=0)
    at: Mapped[str] = mapped_column(String(40), nullable=False)
    project: Mapped[Project] = relationship(back_populates="runs")


class AuditEvent(Base):
    """Minimal change audit without sensitive entity labels or query strings."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    operation: Mapped[str] = mapped_column(String(40), nullable=False)
    project_id: Mapped[str] = mapped_column(String(36), nullable=False)
    details: Mapped[str] = mapped_column(String(200), default="")


class AdminSession(Base):
    """Server-revocable, expiring owner sessions; only hashes are stored."""
    __tablename__ = "admin_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    csrf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    credential_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class OwnerMFA(Base):
    """Owner TOTP seed, encrypted with an operator-owned server key."""
    __tablename__ = 'owner_mfa'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    secret_enc: Mapped[str | None] = mapped_column(String(512), nullable=True)
    pending_secret_enc: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_counter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserMFA(Base):
    """Individually enrolled user TOTP seed; off until user confirms setup."""
    __tablename__ = 'user_mfa'
    user_id: Mapped[str] = mapped_column(ForeignKey('access_users.id', ondelete='CASCADE'), primary_key=True)
    secret_enc: Mapped[str | None] = mapped_column(String(512), nullable=True)
    pending_secret_enc: Mapped[str | None] = mapped_column(String(512), nullable=True)
    last_counter: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MFARecoveryCode(Base):
    """Only hashed one-time codes; subject and digest are checked atomically."""
    __tablename__ = 'mfa_recovery_codes'
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject_kind: Mapped[str] = mapped_column(String(8), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(36), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EvidenceCheckpoint(Base):
    """Append-only (at API level) local hash-chain checkpoint for saved evidence."""
    __tablename__ = "evidence_checkpoints"
    __table_args__ = (UniqueConstraint("project_id", "previous_hash", name="uq_evidence_checkpoints_predecessor"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    project_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    chain_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    record_count: Mapped[int] = mapped_column(Integer, nullable=False)


class WorkflowRun(Base):
    """Persistent, reviewable workflow stage; does not mutate the research graph."""
    __tablename__ = "workflow_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    template: Mapped[str] = mapped_column(String(40), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", nullable=False)
    inputs: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    steps: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    findings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    errors: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    approved_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)




class VisualWorkflow(Base):
    """Project-specific, versioned and type-checked visual Transform Hub DAG."""
    __tablename__ = 'visual_workflows'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    seed_type: Mapped[str] = mapped_column(String(40), nullable=False)
    steps: Mapped[list] = mapped_column(JSON, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class VisualWorkflowRun(Base):
    """Read-only recorded execution; original parent context is never collapsed."""
    __tablename__ = 'visual_workflow_runs'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False, index=True)
    workflow_id: Mapped[str] = mapped_column(ForeignKey('visual_workflows.id', ondelete='CASCADE'), nullable=False, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    workflow_version: Mapped[int] = mapped_column(Integer, nullable=False)
    project_version: Mapped[int] = mapped_column(Integer, nullable=False)
    seed_id: Mapped[str] = mapped_column(String(100), nullable=False)
    result: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EntityMerge(Base):
    """Reversible, authenticated entity-resolution decision with original evidence pointers."""
    __tablename__ = 'entity_merges'
    __table_args__ = (Index('ix_entity_merges_project_created', 'project_id', 'created_at'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    source_id: Mapped[str] = mapped_column(String(100), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    explanation: Mapped[str] = mapped_column(String(500), nullable=False)
    before: Mapped[dict] = mapped_column(JSON, nullable=False)
    post_graph_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_id: Mapped[str] = mapped_column(String(36), nullable=False)
    applied_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CaseSnapshot(Base):
    """Immutable, manually or automatically captured research graph state."""
    __tablename__ = 'case_snapshots'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    note: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    graph_version: Mapped[int] = mapped_column(Integer, nullable=False)
    graph: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CaseCollection(Base):
    """Named view of entity IDs; does not duplicate or own graph data."""
    __tablename__ = 'case_collections'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    entity_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CaseSource(Base):
    """Explicit case source with original reference, context and linked graph IDs."""
    __tablename__ = 'case_sources'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    citation: Mapped[str] = mapped_column(String(600), default='', nullable=False)
    notes: Mapped[str] = mapped_column(String(2000), default='', nullable=False)
    entity_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    observed_at: Mapped[str] = mapped_column(String(50), default='', nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)



class EvidenceCapture(Base):
    """Immutable, analyst-supplied source bytes and collection metadata.

    The stored digest is an integrity check, NOT a cryptographic attestation of
    the remote website, collection clock or collector's assertions.
    """
    __tablename__ = 'evidence_captures'
    __table_args__ = (Index('ix_evidence_captures_project_created', 'project_id', 'created_at'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    source_id: Mapped[str] = mapped_column(String(36), nullable=False, default='')
    entity_refs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False, default='')
    citation: Mapped[str] = mapped_column(String(600), nullable=False, default='')
    notes: Mapped[str] = mapped_column(String(1200), nullable=False, default='')
    observed_at: Mapped[str] = mapped_column(String(50), nullable=False, default='')
    actor_user_id: Mapped[str] = mapped_column(String(36), nullable=False, default='')
    collection_method: Mapped[str] = mapped_column(String(24), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(120), nullable=False, default='')
    media_type: Mapped[str] = mapped_column(String(40), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    content_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

class TemporalObservation(Base):
    """Analyst-entered dated/geolocated observation, independent of graph placement."""
    __tablename__ = 'temporal_observations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(35), nullable=False)
    start_at: Mapped[str] = mapped_column(String(40), nullable=False)
    end_at: Mapped[str] = mapped_column(String(40), default='', nullable=False)
    location_label: Mapped[str] = mapped_column(String(160), default='', nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    entity_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    confidence: Mapped[str] = mapped_column(String(20), nullable=False)
    citation: Mapped[str] = mapped_column(String(600), default='', nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    notes: Mapped[str] = mapped_column(String(2000), default='', nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

class ResearchMonitor(Base):
    """A scheduled, explicit read of one saved domain or username."""
    __tablename__ = 'research_monitors'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    entity_id: Mapped[str] = mapped_column(String(100), nullable=False)
    subject_label: Mapped[str] = mapped_column(String(130), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=1440)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default='idle')
    last_hash: Mapped[str] = mapped_column(String(64), default='', nullable=False)
    last_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    running_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(200), default='', nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MonitorCheck(Base):
    """Immutable check history. A transient provider error never becomes a data-change alert."""
    __tablename__ = 'monitor_checks'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    monitor_id: Mapped[str] = mapped_column(ForeignKey('research_monitors.id', ondelete='CASCADE'), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    baseline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    change: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    source_url: Mapped[str] = mapped_column(String(1000), default='', nullable=False)
    error: Mapped[str] = mapped_column(String(200), default='', nullable=False)


class MonitorNotification(Base):
    """In-app change notice with explicit acknowledgement; no email or webhook delivery."""
    __tablename__ = 'monitor_notifications'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    monitor_id: Mapped[str] = mapped_column(ForeignKey('research_monitors.id', ondelete='CASCADE'), nullable=False)
    check_id: Mapped[str] = mapped_column(ForeignKey('monitor_checks.id', ondelete='CASCADE'), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    priority: Mapped[str] = mapped_column(String(12), default='medium', nullable=False)
    review_note: Mapped[str] = mapped_column(String(500), default='', nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed_by: Mapped[str] = mapped_column(String(36), default='', nullable=False)
    review_revision: Mapped[int] = mapped_column(default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


from sqlalchemy import Integer, Index, UniqueConstraint


class MonitorReviewEvent(Base):
    """Append-only analyst decision captured at a successful alert transition."""
    __tablename__ = 'monitor_review_events'
    __table_args__ = (
        UniqueConstraint('notification_id', 'revision', name='uq_monitor_review_event_revision'),
        Index('ix_monitor_review_events_case_alert_rev', 'project_id', 'notification_id', 'revision'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), nullable=False)
    notification_id: Mapped[str] = mapped_column(ForeignKey('monitor_notifications.id', ondelete='CASCADE'), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    note: Mapped[str] = mapped_column(String(500), default='', nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(36), nullable=False)
    from_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    to_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BackgroundJob(Base):
    """Leased, at-least-once reference to a workflow or monitor run."""
    __tablename__ = 'background_jobs'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    target_id: Mapped[str] = mapped_column(String(36), nullable=False)
    trigger: Mapped[str] = mapped_column(String(16), nullable=False, default='manual')
    status: Mapped[str] = mapped_column(String(20), nullable=False, default='queued')
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    lease_owner: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str] = mapped_column(String(200), nullable=False, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ServiceHeartbeat(Base):
    """Last observed liveness for the single-worker/scheduler deployment."""
    __tablename__ = 'service_heartbeats'
    role: Mapped[str] = mapped_column(String(20), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AccessUser(Base):
    """Owner-provisioned user; cannot access any investigation without a grant."""
    __tablename__ = 'access_users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    username: Mapped[str] = mapped_column(String(48), nullable=False, unique=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(180), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)


class AccessSession(Base):
    """Revocable, HttpOnly cookie session; never stores raw bearer secrets."""
    __tablename__ = 'access_sessions'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey('access_users.id', ondelete='CASCADE'), nullable=False, index=True)
    csrf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    credential_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ProjectGrant(Base):
    """Explicit project-specific read/editor grant; absent means no access."""
    __tablename__ = 'project_grants'
    user_id: Mapped[str] = mapped_column(ForeignKey('access_users.id', ondelete='CASCADE'), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
