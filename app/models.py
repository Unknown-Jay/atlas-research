"""Normalized research entities, links and import audit."""
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Float, String, Text, JSON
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


class Node(Base):
    __tablename__ = "nodes"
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


class TransformRun(Base):
    __tablename__ = "transform_runs"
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


class WorkflowRun(Base):
    """Persistent, reviewable workflow stage; does not mutate the research graph."""
    __tablename__ = "workflow_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    template: Mapped[str] = mapped_column(String(40), nullable=False)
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
