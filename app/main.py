"""Atlas Research API — local-first with optional individual project access."""
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
import os
import time
import uuid
from sqlalchemy.orm import sessionmaker

from fastapi import FastAPI, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, Response, RedirectResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import select, text, delete, func, update, tuple_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .database import get_db
from .version import VERSION
from .models import EvidenceCapture, Project, Node, Edge, EntityMerge, TransformRun, ProjectGrant, AccessUser, AuditEvent, EvidenceCheckpoint, WorkflowRun, VisualWorkflow, VisualWorkflowRun, SavedGraphView, BackgroundJob, CaseSnapshot, CaseCollection, CaseSource, TemporalObservation, ResearchMonitor, MonitorCheck, MonitorNotification
from .schemas import CreateProject, GraphData, DomainQuery, WikidataQuery, AssistantQuery, EmailInspectQuery, PhoneInspectQuery, UsernameInspectQuery, GraphPathQuery, GraphPathsExploreQuery, StartWorkflow, ApproveWorkflow, DeleteProjectRequest, DeleteNodesRequest, CreateSnapshotRequest, RestoreSnapshotRequest, CreateCollectionRequest, CreateSourceRequest, DataImportRequest, CommitDataImport, CreateEvidenceCheckpoint
from . import providers, workflows, data_integration, integration_registry, temporal_intel, monitoring, monitor_operations, job_queue, intelligence_sources, commercial_intelligence, advanced_investigation, osint_transforms, infrastructure_intel, evidence_correlation, investigation_briefing, analysis_workspace, historical_intelligence, cross_investigation
from .contact_intel import inspect_email, inspect_phone
from .social_intel import inspect_username
from .analysis import analyze_project
from .graph_intelligence import intelligence_overview, intelligence_path, intelligence_shared
from .path_exploration import explore_paths
from . import entity_resolution, transform_hub, visual_workflows, evidence_capture, graph_views
from .assistant import ai_status, build_context, call_ai
from .case_reports import build_report
from . import intelligence_briefings, report_templates, briefing_pdf, briefing_collaboration
from .structured_reports import StructuredReportRequest, generate_structured_report
from . import evidence_provenance
from .security import auth_config, api_body_limit, security_middleware
from . import admin_portal, access_portal
from .access_control import access_mode, accessible_projects, audit as access_audit, check_project
from .admin_security import admin_enabled
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

from . import monitor_digests

STATIC_DIR = Path(__file__).resolve().parent / "static"
CALLS = defaultdict(deque)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Fail closed before accepting requests when deployment requires a token.
    auth_config()
    api_body_limit()
    admin_enabled()
    access_mode()
    # Explicitly opt in to unattended provider requests. Only one web worker supported.
    stop = asyncio.Event()
    background = None
    _app.state.monitoring_task = None
    if os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1' and not job_queue.external_mode():
        from .database import SessionLocal
        with SessionLocal() as db:
            monitoring.recover_interrupted(db)
        background = asyncio.create_task(monitoring.scheduler(stop))
        _app.state.monitoring_task = background
    try:
        yield
    finally:
        stop.set()
        if background:
            background.cancel()
            try:
                await background
            except asyncio.CancelledError:
                pass
        _app.state.monitoring_task = None


app = FastAPI(title="Atlas Research", description="Evidence-first OSINT research workbench", version=VERSION, lifespan=lifespan)
app.middleware("http")(security_middleware)
app.include_router(admin_portal.router)
app.include_router(access_portal.router)
# BEGIN Atlas v0.35.5 scenario router
from . import conflict_scenarios
app.include_router(conflict_scenarios.router)
# END Atlas v0.35.5 scenario router
from . import scenario_drafts
app.include_router(scenario_drafts.router)
from . import graph_hubs
app.include_router(graph_hubs.router)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"] +
                   [h.strip() for h in os.environ.get("ATLAS_ALLOWED_HOSTS", "").split(",") if h.strip()])


def rate_limit(request: Request):
    """Small in-process limit on third-party provider requests per local client."""
    key = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = CALLS[key]
    while hits and hits[0] < now - 60:
        hits.popleft()
    if len(hits) >= 30:
        raise HTTPException(429, "Please wait before requesting further public-data transforms")
    hits.append(now)


AI_CALLS = defaultdict(deque)


def ai_rate_limit(request: Request):
    """Limit paid / compute-heavy AI requests independently of passive transforms."""
    key = request.client.host if request.client else 'unknown'
    now = time.monotonic()
    hits = AI_CALLS[key]
    while hits and hits[0] < now - 60:
        hits.popleft()
    if len(hits) >= 10:
        raise HTTPException(429, 'AI request limit reached. Try again in a minute.')
    hits.append(now)


def require_project(db: Session, pid: str) -> Project:
    """Check existence/revision without hydrating the complete research graph."""
    project = db.get(Project, pid)
    if project is None:
        raise HTTPException(404, "Project not found")
    return project


def get_project(db: Session, pid: str) -> Project:
    value = db.scalars(select(Project).options(selectinload(Project.nodes), selectinload(Project.edges),
                                             selectinload(Project.runs)).where(Project.id == pid)).first()
    if not value:
        raise HTTPException(404, "Project not found")
    return value


def serialize_project(project: Project):
    return {"id": project.id, "version": project.version, "title": project.title, "isDemo": project.is_demo,
            "nodes": [{"id": n.id, "type": n.type, "label": n.label, "x": n.x, "y": n.y,
                       "description": n.description, "citation": n.citation, "url": n.url, "externalId": n.external_id}
                      for n in project.nodes],
            "edges": [{"id": e.id, "source": e.source, "target": e.target, "label": e.label,
                       "confidence": e.confidence, "citation": e.citation, "url": e.url,
                       "notes": e.notes, "provider": e.provider, "observedAt": e.observed_at}
                      for e in project.edges],
            "history": [{"provider": r.provider, "subject": r.subject, "count": r.count, "at": r.at}
                        for r in project.runs]}


@app.get("/")
def home():
    return FileResponse(STATIC_DIR / "index.html")


# Standalone public sign-in surface. Unlike the application shell, these
# assets contain no private investigation content or embedded access tokens.
_LOGIN_ASSETS = {
    '': ('atlas-login.html', 'text/html'),
    'app.css': ('atlas-login.css', 'text/css'),
    'app.js': ('atlas-login.js', 'application/javascript'),
    'network.webp': ('atlas-login-network.webp', 'image/webp'),
    'world.svg': ('atlas-login-world.svg', 'image/svg+xml'),
}


def _login_asset(which: str):
    if access_mode() != 'users':
        # Existing single-operator deployments retain their established entry.
        return RedirectResponse('/', status_code=303)
    name, media = _LOGIN_ASSETS[which]
    response = FileResponse(STATIC_DIR / name, media_type=media)
    if not which:
        response.headers['Content-Security-Policy'] = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "img-src 'self'; connect-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'none'")
    return response


@app.get('/login', include_in_schema=False)
def sign_in_page():
    return _login_asset('')


@app.get('/login/app.css', include_in_schema=False)
def sign_in_style():
    return _login_asset('app.css')


@app.get('/login/app.js', include_in_schema=False)
def sign_in_script():
    return _login_asset('app.js')


@app.get('/login/network.webp', include_in_schema=False)
def sign_in_network():
    return _login_asset('network.webp')


@app.get('/login/world.svg', include_in_schema=False)
def sign_in_map():
    return _login_asset('world.svg')


@app.get("/api/health")
def health():
    return {"status": "ok", "version": app.version}


@app.get("/api/ready")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "Database not ready") from None
    task = getattr(app.state, "monitoring_task", None)
    if os.getenv("ATLAS_MONITORING_ENABLED", "0") == "1" and not job_queue.external_mode() and (task is None or task.done()):
        raise HTTPException(503, "Monitoring scheduler not ready")
    return {"status": "ready", "database": "connected"}


@app.get("/api/system/build")
def build_information():
    """Authenticated, non-secret deployment identity for troubleshooting stale images."""
    frontend = STATIC_DIR / "index.html"
    return {"version": VERSION,
            "frontendSha256": sha256(frontend.read_bytes()).hexdigest() if frontend.exists() else None,
            "monitoringEnabled": os.getenv("ATLAS_MONITORING_ENABLED", "0") == "1",
            "ownerPortalEnabled": admin_enabled(),
            "backgroundMode": "external" if job_queue.external_mode() else "embedded"}


@app.get("/api/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/audit")
def audit_events(request: Request, limit: int = 50, db: Session = Depends(get_db)):
    if not 1 <= limit <= 200:
        raise HTTPException(422, "limit must be between 1 and 200")
    query = select(AuditEvent)
    if access_mode() == 'users':
        allowed = list(accessible_projects(db, request.state.access_user_id))
        query = query.where(AuditEvent.project_id.in_(allowed))
    rows = db.scalars(query.order_by(AuditEvent.id.desc()).limit(limit)).all()
    return [{"id": e.id, "at": e.at.isoformat() if e.at else "", "operation": e.operation,
             "projectId": e.project_id, "details": e.details} for e in rows]


@app.get("/api/projects")
def list_projects(request: Request, db: Session = Depends(get_db)):
    query = select(Project)
    roles = {}
    if access_mode() == 'users':
        roles = accessible_projects(db, request.state.access_user_id)
        query = query.where(Project.id.in_(list(roles)))
    rows = db.scalars(query.order_by(Project.updated_at.desc())).all()
    return [{"id": p.id, "title": p.title, "version": p.version,
             "access": roles.get(p.id, 'editor'),
             "updatedAt": p.updated_at.isoformat() if p.updated_at else ""} for p in rows]


@app.post("/api/projects", status_code=201)
def create_project(payload: CreateProject, request: Request, db: Session = Depends(get_db)):
    p = Project(id=str(uuid.uuid4()), title=payload.title, is_demo=payload.isDemo, version=1)
    db.add(p)
    if access_mode() == 'users':
        db.add(ProjectGrant(user_id=request.state.access_user_id, project_id=p.id, role='editor'))
    db.add(AuditEvent(operation="project_created", project_id=p.id, details=""))
    db.commit()
    return serialize_project(get_project(db, p.id))


@app.get("/api/projects/{project_id}")
def read_project(project_id: str, db: Session = Depends(get_db)):
    return serialize_project(get_project(db, project_id))


@app.get("/api/projects/{project_id}/graph-summary")
def graph_summary(project_id: str, db: Session = Depends(get_db)):
    """Fast graph size/revision lookup; never materializes the graph itself."""
    project = require_project(db, project_id)
    return {"projectId": project.id, "projectVersion": project.version,
            "nodes": db.scalar(select(func.count()).select_from(Node).where(Node.project_id == project_id)),
            "edges": db.scalar(select(func.count()).select_from(Edge).where(Edge.project_id == project_id)),
            "history": db.scalar(select(func.count()).select_from(TransformRun).where(
                TransformRun.project_id == project_id))}


@app.get("/api/projects/{project_id}/graph-records")
def graph_records(project_id: str, kind: str, projectVersion: int,
                  limit: int = 200, cursor: str | None = None, db: Session = Depends(get_db)):
    """Opt-in, stable-order pages. Callers must supply the saved graph version.

    A subsequent version change returns 409; clients should discard previous
    pages and restart rather than combine records from different revisions.
    """
    models = {"nodes": Node, "edges": Edge, "history": TransformRun}
    if kind not in models:
        raise HTTPException(422, "kind must be nodes, edges or history")
    if not 1 <= limit <= 500:
        raise HTTPException(422, "limit must be between 1 and 500")
    project = require_project(db, project_id)
    if project.version != projectVersion:
        raise HTTPException(409, "Investigation revision changed; restart graph pagination")
    model = models[kind]
    statement = select(model).where(model.project_id == project_id)
    if cursor is not None:
        # The cursor is a position, not a SQL fragment. Both parts are typed
        # and passed as bound query values; malformed cursors fail closed.
        if len(cursor) > 256 or ':' not in cursor:
            raise HTTPException(422, "Invalid graph page cursor")
        ordinal_text, id_text = cursor.split(':', 1)
        try:
            ordinal = int(ordinal_text)
            record_id = int(id_text) if kind == 'history' else id_text
        except (TypeError, ValueError):
            raise HTTPException(422, "Invalid graph page cursor") from None
        if not 0 <= ordinal <= 1000000 or not id_text or (kind != 'history' and len(id_text) > 100):
            raise HTTPException(422, "Invalid graph page cursor")
        statement = statement.where(tuple_(model.ordinal, model.id) > (ordinal, record_id))
    rows = db.scalars(statement.order_by(model.ordinal, model.id).limit(limit + 1)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    # READ COMMITTED can observe a revision change during the page query.
    # Check once more before returning; the next page always checks again.
    if db.scalar(select(Project.version).where(Project.id == project_id)) != projectVersion:
        raise HTTPException(409, "Investigation revision changed; restart graph pagination")
    if kind == 'nodes':
        records = [{"id": n.id, "type": n.type, "label": n.label, "x": n.x, "y": n.y,
                    "description": n.description, "citation": n.citation, "url": n.url,
                    "externalId": n.external_id} for n in rows]
    elif kind == 'edges':
        records = [{"id": e.id, "source": e.source, "target": e.target,
                    "label": e.label, "confidence": e.confidence, "citation": e.citation,
                    "url": e.url, "notes": e.notes, "provider": e.provider,
                    "observedAt": e.observed_at} for e in rows]
    else:
        records = [{"provider": r.provider, "subject": r.subject,
                    "count": r.count, "at": r.at} for r in rows]
    return {"projectId": project_id, "projectVersion": projectVersion, "kind": kind,
            "records": records, "hasMore": more,
            "nextCursor": f"{rows[-1].ordinal}:{rows[-1].id}" if more else None}


# v0.31.2 — SQL-bounded graph search and versioned reusable filter views.
@app.post('/api/projects/{project_id}/graph-search/query')
def query_graph_view(project_id: str, payload: graph_views.QueryInput,
                     db: Session = Depends(get_db)):
    return graph_views.search(db, project_id, payload, project_version=payload.projectVersion)


@app.get('/api/projects/{project_id}/graph-views')
def get_graph_views(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return graph_views.list_views(db, project_id)


@app.post('/api/projects/{project_id}/graph-views', status_code=201)
def post_graph_view(project_id: str, payload: graph_views.ViewInput,
                    request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return graph_views.create_view(db, project_id, payload,
                                  getattr(request.state, 'access_user_id', '') or '')


@app.put('/api/projects/{project_id}/graph-views/{view_id}')
def put_graph_view(project_id: str, view_id: str, payload: graph_views.ViewInput,
                   db: Session = Depends(get_db)):
    require_project(db, project_id)
    return graph_views.update_view(db, project_id, view_id, payload)


@app.delete('/api/projects/{project_id}/graph-views/{view_id}')
def remove_graph_view(project_id: str, view_id: str, expectedVersion: int,
                      db: Session = Depends(get_db)):
    require_project(db, project_id)
    if expectedVersion < 1:
        raise HTTPException(422, 'expectedVersion must be positive')
    return graph_views.delete_view(db, project_id, view_id, expectedVersion)


@app.get('/api/projects/{project_id}/graph-views/{view_id}/results')
def search_saved_graph_view(project_id: str, view_id: str, projectVersion: int,
                            db: Session = Depends(get_db)):
    record = graph_views.require_view(db, project_id, view_id)
    return graph_views.search(db, project_id, graph_views.Filters.model_validate(record.filters),
                              project_version=projectVersion)


@app.get("/api/projects/{project_id}/analysis")
def read_graph_analysis(project_id: str, db: Session = Depends(get_db)):
    # Same access-control boundary as the project read endpoint.
    return analyze_project(get_project(db, project_id))


@app.get("/api/projects/{project_id}/graph-intelligence")
def read_graph_intelligence(project_id: str, db: Session = Depends(get_db)):
    return intelligence_overview(get_project(db, project_id))


@app.post("/api/projects/{project_id}/graph-intelligence/path")
def read_intelligence_path(project_id: str, payload: GraphPathQuery, db: Session = Depends(get_db)):
    return intelligence_path(get_project(db, project_id), payload.sourceId, payload.targetId,
                             payload.documentedOnly, payload.maxHops)


@app.post("/api/projects/{project_id}/graph-intelligence/paths/explore")
def read_intelligence_paths(project_id: str, payload: GraphPathsExploreQuery, db: Session = Depends(get_db)):
    # The same project-scoped authorization boundary as the existing path API.
    return explore_paths(get_project(db, project_id), payload.sourceId, payload.targetId,
                         evidence=payload.evidence, direction=payload.direction,
                         max_hops=payload.maxHops, max_paths=payload.maxPaths,
                         excluded=payload.excludeNodeIds)


# v0.30.8 — operator-reviewed entity resolution; never automatically merge identities.
@app.get('/api/projects/{project_id}/entity-resolution/suggestions')
def entity_resolution_suggestions(project_id: str, limit: int = 50, db: Session = Depends(get_db)):
    return entity_resolution.suggestions(get_project(db, project_id), limit)


@app.post('/api/projects/{project_id}/entity-resolution/preview')
def entity_resolution_preview(project_id: str, payload: entity_resolution.MergePair,
                              db: Session = Depends(get_db)):
    return entity_resolution.preview(get_project(db, project_id), db, payload)


@app.post('/api/projects/{project_id}/entity-resolution/merge')
def entity_resolution_merge(project_id: str, payload: entity_resolution.MergeApproval,
                            request: Request, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    actor = request.state.access_user_id if access_mode() == 'users' else None
    return entity_resolution.apply(project, db, payload, case_snapshot, actor)


@app.get('/api/projects/{project_id}/entity-resolution/history')
def entity_resolution_history(project_id: str, limit: int = 20, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return entity_resolution.history(db, project_id, limit)


@app.get('/api/projects/{project_id}/entity-resolution/merges/{merge_id}')
def entity_resolution_merge_detail(project_id: str, merge_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    row = db.get(EntityMerge, merge_id)
    if row is None or row.project_id != project_id:
        raise HTTPException(404, 'Entity merge not found')
    original = row.before
    edges = original['originalEdges']
    links = original['links']
    return {'id': row.id, 'sourceId': row.source_id, 'targetId': row.target_id,
            'reason': row.explanation, 'originalEntity': original['sourceNode'],
            'originalRelationships': edges[:100], 'relationshipCount': len(edges),
            'relationshipsTruncated': len(edges)>100,
            'linkedRecordIds': {name:[item['id'] for item in entries[:100]] for name,entries in links.items()},
            'snapshotId': row.snapshot_id, 'appliedVersion': row.applied_version,
            'undoneAt': row.undone_at.isoformat() if row.undone_at else None}


@app.post('/api/projects/{project_id}/entity-resolution/merges/{merge_id}/undo')
def entity_resolution_undo(project_id: str, merge_id: str, payload: entity_resolution.MergeUndo,
                           db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    record = db.get(EntityMerge, merge_id)
    if record is None or record.project_id != project_id:
        raise HTTPException(404, 'Entity merge not found')
    return entity_resolution.undo(project, db, record, payload, case_snapshot)


@app.get("/api/projects/{project_id}/graph-intelligence/shared")
def read_intelligence_shared(project_id: str, entity_id: str, documented_only: bool = False,
                             db: Session = Depends(get_db)):
    return intelligence_shared(get_project(db, project_id), entity_id, documented_only)


@app.post('/api/projects/{project_id}/investigation/compare')
def compare_saved_investigations(project_id: str, payload: cross_investigation.ComparisonRequest,
                                request: Request, db: Session = Depends(get_db)):
    """Only compare two investigations the current individual can access."""
    if access_mode() == 'users':
        check_project(db, db.get(AccessUser, request.state.access_user_id), payload.targetProjectId)
    source = get_project(db, project_id)
    if payload.targetProjectId == project_id:
        raise HTTPException(422, 'Select a different saved investigation to compare')
    target = get_project(db, payload.targetProjectId)
    return cross_investigation.compare_projects(source, target,
                  include_handles=payload.includeHandleCandidates, limit=payload.limit)


@app.post('/api/projects/{project_id}/investigation/search')
def investigation_search(project_id: str, payload: advanced_investigation.SearchRequest,
                         db: Session = Depends(get_db)):
    from .models import CaseSource
    project = get_project(db, project_id)
    sources = db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)).all()
    return advanced_investigation.search(project, sources, payload.query, payload.entityType)


@app.get('/api/projects/{project_id}/investigation/resolve')
def investigation_resolve(project_id: str, db: Session = Depends(get_db)):
    return advanced_investigation.resolution(get_project(db, project_id))


@app.get('/api/projects/{project_id}/investigation/evidence-audit')
def investigation_evidence_audit(project_id: str, db: Session = Depends(get_db)):
    return advanced_investigation.evidence_audit(get_project(db, project_id))


@app.get('/api/projects/{project_id}/investigation/correlations')
def investigation_correlations(project_id: str, db: Session = Depends(get_db)):
    return evidence_correlation.correlate(get_project(db, project_id))


@app.get('/api/projects/{project_id}/investigation/analysis-workspace')
def investigation_analysis_workspace(project_id: str, db: Session = Depends(get_db)):
    """Read-only deterministic analysis; never invokes the optional assistant."""
    return analysis_workspace.build_analysis(get_project(db, project_id))


@app.get('/api/projects/{project_id}/investigation/briefing')
def investigation_brief(project_id: str, db: Session = Depends(get_db)):
    return investigation_briefing.build_briefing(get_project(db, project_id))


@app.post('/api/projects/{project_id}/investigation/bulk-preview', dependencies=[Depends(rate_limit)])
async def investigation_bulk_preview(project_id: str, payload: advanced_investigation.BatchRequest,
                                     db: Session = Depends(get_db)):
    return await advanced_investigation.batch_preview(get_project(db, project_id), payload)


@app.get("/api/assistant/status")
def read_assistant_status():
    return ai_status()


@app.post("/api/projects/{project_id}/assistant", dependencies=[Depends(ai_rate_limit)])
async def ask_assistant(project_id: str, payload: AssistantQuery, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    context = build_context(project, payload.question)
    return await call_ai(payload.question, context)


@app.put("/api/projects/{project_id}")
def save_project(project_id: str, graph: GraphData, db: Session = Depends(get_db)):
    p = get_project(db, project_id)
    if graph.version is None or graph.version != p.version:
        raise HTTPException(409, "Another version of this project is stored on the server. Export your local edits before reloading.")
    # Lock the revision with an atomic compare-and-swap before touching any
    # graph rows. PostgreSQL serializes competing writes at this UPDATE:
    # only the first writer for a given revision can commit its replacement.
    next_version = graph.version + 1
    claimed = db.execute(update(Project)
        .where(Project.id == project_id, Project.version == graph.version)
        .values(version=next_version, title=graph.title, is_demo=graph.isDemo,
                updated_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session='fetch'))
    if claimed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Investigation was modified concurrently; export edits before reloading")
    # One transaction: full graph replacement preserves exact v0.3 JSON semantics.
    p.edges.clear()
    p.nodes.clear()
    p.runs.clear()
    db.flush()
    for i, n in enumerate(graph.nodes):
        p.nodes.append(Node(project_id=p.id, ordinal=i, id=n.id, type=n.type,
                            label=n.label, x=n.x, y=n.y, description=n.description,
                            citation=n.citation, url=n.url, external_id=n.externalId))
    for i, e in enumerate(graph.edges):
        p.edges.append(Edge(project_id=p.id, ordinal=i, id=e.id, source=e.source,
                            target=e.target, label=e.label, confidence=e.confidence,
                            citation=e.citation, url=e.url, notes=e.notes,
                            provider=e.provider, observed_at=e.observedAt))
    for i, r in enumerate(graph.history):
        p.runs.append(TransformRun(project_id=p.id, ordinal=i, provider=r.provider,
                                   subject=r.subject, count=r.count, at=r.at))
    db.add(AuditEvent(operation="project_saved", project_id=p.id,
                      details=f"nodes={len(graph.nodes)} edges={len(graph.edges)} version={next_version}"))
    db.commit()
    return {"id": p.id, "version": next_version, "saved": True}


@app.post("/api/transforms/wikidata/search", dependencies=[Depends(rate_limit)])
async def wikidata_search(payload: WikidataQuery):
    return await providers.wikidata_search(payload.query)


@app.get("/api/transforms/wikidata/{qid}", dependencies=[Depends(rate_limit)])
async def wikidata_entity(qid: str):
    return await providers.wikidata_entity(qid)


@app.post("/api/transforms/rdap", dependencies=[Depends(rate_limit)])
async def rdap(payload: DomainQuery):
    return await providers.rdap(payload.domain)


@app.post("/api/transforms/ct", dependencies=[Depends(rate_limit)])
async def certificate_transparency(payload: DomainQuery):
    return await providers.certificate_transparency(payload.domain)


@app.get("/api/transforms/dns", dependencies=[Depends(rate_limit)])
async def dns_lookup(name: str, record: str):
    return await providers.dns_lookup(name, record)


@app.post("/api/transforms/contact/email", dependencies=[Depends(rate_limit)])
async def email_inspection(payload: EmailInspectQuery):
    return await inspect_email(payload.email)


@app.post("/api/transforms/contact/phone", dependencies=[Depends(rate_limit)])
def phone_inspection(payload: PhoneInspectQuery):
    return inspect_phone(payload.number, payload.region)


@app.post("/api/transforms/social/username", dependencies=[Depends(rate_limit)])
async def social_username_inspection(payload: UsernameInspectQuery):
    return await inspect_username(payload.username, payload.platform)


@app.post("/api/transforms/intelligence", dependencies=[Depends(rate_limit)])
async def public_intelligence_inspection(payload: intelligence_sources.IntelligenceQuery):
    return await intelligence_sources.inspect(payload.provider, payload.value)


@app.get("/api/transforms/catalog")
def osint_transform_catalog():
    return osint_transforms.catalog()


@app.get("/api/transforms/hub")
def transform_hub_catalog():
    """Reviewed built-in transform manifests; no secrets or executable plugins."""
    return transform_hub.catalog()


@app.get('/api/projects/{project_id}/transforms/hub/applicability')
def transform_hub_applicability(project_id: str, db: Session = Depends(get_db)):
    """Live input-format and provider-readiness snapshot; no external lookups."""
    project = require_project(db, project_id)
    nodes = db.query(Node).filter(Node.project_id == project_id).all()
    snapshot = transform_hub.project_applicability([
        {'id': node.id, 'type': node.type, 'label': node.label, 'externalId': node.external_id}
        for node in nodes
    ])
    recent = db.scalars(select(AuditEvent).where(
        AuditEvent.project_id == project_id,
        AuditEvent.operation.in_(('transform_hub_lookup', 'transform_hub_attempt_failed')),
    ).order_by(AuditEvent.id.desc()).limit(200)).all()
    outcomes = {}
    for event in recent:
        parts = event.details.split()
        if len(parts) != 2:
            continue
        transform_id = parts[0].removeprefix('transform=')
        if transform_id not in snapshot or transform_id in outcomes:
            continue
        if event.operation == 'transform_hub_lookup':
            outcome = 'completed'
        else:
            outcome = parts[1].removeprefix('outcome=')
            if outcome not in transform_hub.ATTEMPT_ERRORS:
                continue
        outcomes[transform_id] = {'outcome': outcome, 'at': monitoring.iso(event.at)}
    return {'projectId': project_id, 'projectVersion': project.version,
            'transforms': snapshot, 'recentOutcomes': outcomes, 'countMeaning': 'Validated input format only, not provider result availability'}


@app.post("/api/projects/{project_id}/transforms/hub/execute", dependencies=[Depends(rate_limit)])
async def run_installed_transform(project_id: str, payload: transform_hub.HubExecutionRequest,
                                  request: Request, db: Session = Depends(get_db)):
    """Explicit analyst lookup of a saved entity; never mutate the saved graph."""
    project = require_project(db, project_id)
    if payload.projectVersion != project.version:
        raise HTTPException(409, 'Investigation changed; refresh before running the transform')
    node = db.get(Node, (project_id, payload.nodeId))
    if node is None:
        raise HTTPException(404, 'Entity not found in this investigation')
    original_label, original_type = node.label, node.type
    original_external_id, node_id = node.external_id, node.id
    db.rollback()  # End the read transaction before contacting an external provider.
    failure = None
    try:
        result = await transform_hub.execute(payload.transformId, original_type, original_label,
                                             project_id=project_id, node_id=node_id,
                                             allow_paid=payload.allowPaid, external_id=original_external_id)
    except transform_hub.AttemptFailure as exc:
        failure = exc
    # Permissions and graph revision can change while a remote provider is queried.
    # Discard the returned results rather than exposing data after revocation.
    db.expire_all()
    if access_mode() == 'users':
        actor_id = getattr(request.state, 'access_user_id', None)
        actor = db.get(AccessUser, actor_id) if actor_id else None
        if actor is None or not actor.enabled:
            raise HTTPException(403, 'Research account is no longer authorized')
        check_project(db, actor, project_id, write=True)
    current = db.get(Project, project_id)
    current_node = db.get(Node, (project_id, payload.nodeId))
    if (current is None or current.version != payload.projectVersion or current_node is None or
            current_node.label != original_label or current_node.type != original_type or
            current_node.external_id != original_external_id):
        raise HTTPException(409, 'Investigation changed during the provider lookup; rerun after refreshing')
    if failure is not None:
        db.add(AuditEvent(operation='transform_hub_attempt_failed', project_id=project_id,
                          details=f'transform={payload.transformId} outcome={failure.outcome}'))
        db.commit()
        raise failure
    db.add(AuditEvent(operation='transform_hub_lookup', project_id=project_id,
                      details=f'transform={payload.transformId} findings={result["findingCount"]}'))
    db.commit()
    return result


# v0.36.5 — authorized, read-only blockchain handoff preparation.
# Findings are client-submitted candidate data, never proof of a provider response.
class BlockchainReviewHandoffRequest(BaseModel):
    transformId: str = Field(min_length=2, max_length=64)
    nodeId: str = Field(min_length=1, max_length=100)
    projectVersion: int = Field(ge=1)
    result: dict
    selectedIds: list[str] = Field(min_length=1, max_length=12)
    acknowledgedIds: list[str] = Field(min_length=1, max_length=12)


@app.post('/api/projects/{project_id}/transforms/blockchain/review-handoff',
          dependencies=[Depends(rate_limit)])
def blockchain_review_handoff(project_id: str, payload: BlockchainReviewHandoffRequest,
                              request: Request, db: Session = Depends(get_db)):
    """Prepare a review-only packet under the existing project access policy."""
    from . import blockchain_intelligence
    project = require_project(db, project_id)
    if project.version != payload.projectVersion:
        raise HTTPException(409, 'Investigation changed; refresh before preparing handoff')
    node = db.get(Node, (project_id, payload.nodeId))
    if node is None or node.type != 'Dataset':
        raise HTTPException(422, 'Choose a saved Dataset source')
    adapter = transform_hub.ADAPTERS.get(payload.transformId)
    if adapter is None or payload.transformId not in {
            'bitcoin_address_snapshot', 'bitcoin_transaction_detail', 'ethereum_address_snapshot'}:
        raise HTTPException(422, 'Handoff is only available for blockchain transforms')
    if node.type not in adapter.manifest.input_types:
        raise HTTPException(422, 'Source type is not supported by this transform')
    # Provider output supplied by the browser is untrusted. Never treat it as
    # authenticated provider evidence or store it; verify each field rigorously.
    expected_provider = ('Etherscan API V2' if payload.transformId == 'ethereum_address_snapshot'
                         else 'Bitcoin Esplora')
    if payload.result.get('provider') != expected_provider or payload.result.get('subject') != node.label:
        raise HTTPException(422, 'Handoff provider or saved source does not match')
    handoff = blockchain_intelligence.prepare_review_handoff(
        payload.result, payload.selectedIds, payload.acknowledgedIds)
    # No candidate evidence is saved, no graph is mutated, no approval occurs.
    db.add(AuditEvent(operation='blockchain_review_handoff_prepared', project_id=project_id,
                      details=f'transform={payload.transformId} count={len(payload.selectedIds)}'))
    db.commit()
    return {**handoff, 'graphModified': False, 'persisted': False,
            'sourceTrust': 'client_submitted_unverified', 'projectVersion': project.version,
            'notice': handoff['notice'] + ' Browser-submitted observations are not authenticated provider records.'}


# ============== v0.31.0 Visual Investigation Workflow Builder ==============
def visual_workflow_dict(record: VisualWorkflow) -> dict:
    return {'id': record.id, 'name': record.name, 'seedType': record.seed_type,
            'steps': record.steps, 'version': record.version,
            'updatedAt': record.updated_at.isoformat() if record.updated_at else None}


def _visual_definition(db: Session, project_id: str, workflow_id: str) -> VisualWorkflow:
    flow = db.get(VisualWorkflow, workflow_id)
    if flow is None or flow.project_id != project_id:
        raise HTTPException(404, 'Workflow not found')
    return flow


@app.post('/api/projects/{project_id}/visual-workflows/plan')
def visual_workflow_plan(project_id: str, payload: visual_workflows.PlanDefinition,
                         db: Session = Depends(get_db)):
    require_project(db, project_id)
    return visual_workflows.validated_plan(payload)


@app.get('/api/projects/{project_id}/visual-workflows')
def list_visual_workflows(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(VisualWorkflow).where(VisualWorkflow.project_id == project_id)
                      .order_by(VisualWorkflow.updated_at.desc()).limit(50)).all()
    return [visual_workflow_dict(row) for row in rows]


@app.post('/api/projects/{project_id}/visual-workflows', status_code=201)
def create_visual_workflow(project_id: str, payload: visual_workflows.DefinitionInput,
                            request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    plan = visual_workflows.validated_plan(payload)
    count = db.scalar(select(func.count()).select_from(VisualWorkflow)
                      .where(VisualWorkflow.project_id == project_id))
    if count >= 30:
        raise HTTPException(429, 'Maximum 30 visual workflows per investigation')
    flow = VisualWorkflow(id=str(uuid.uuid4()), project_id=project_id, name=plan['name'],
                          seed_type=payload.seedType, steps=[s.model_dump() for s in payload.steps],
                          version=1, actor_user_id=getattr(request.state, 'access_user_id', None))
    db.add(flow)
    db.add(AuditEvent(operation='visual_flow_saved', project_id=project_id, details=f'flow={flow.id}'))
    db.commit()
    return visual_workflow_dict(flow)


@app.put('/api/projects/{project_id}/visual-workflows/{workflow_id}')
def update_visual_workflow(project_id: str, workflow_id: str,
                            payload: visual_workflows.SaveDefinition,
                            request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    if payload.expectedVersion is None:
        raise HTTPException(422, 'Expected definition version is required')
    plan = visual_workflows.validated_plan(payload)
    # Atomic compare-and-swap to prevent two editors overwriting one another.
    changed = db.execute(update(VisualWorkflow).where(VisualWorkflow.id == workflow_id,
        VisualWorkflow.project_id == project_id,
        VisualWorkflow.version == payload.expectedVersion).values(
            name=plan['name'], seed_type=payload.seedType,
            steps=[s.model_dump() for s in payload.steps],
            version=VisualWorkflow.version + 1,
            actor_user_id=getattr(request.state, 'access_user_id', None),
            updated_at=datetime.now(timezone.utc)))
    if changed.rowcount != 1:
        _visual_definition(db, project_id, workflow_id)
        raise HTTPException(409, 'Workflow definition changed; reload before saving')
    db.add(AuditEvent(operation='visual_flow_updated', project_id=project_id,
                      details=f'flow={workflow_id}'))
    db.commit()
    return visual_workflow_dict(_visual_definition(db, project_id, workflow_id))


@app.delete('/api/projects/{project_id}/visual-workflows/{workflow_id}')
def delete_visual_workflow(project_id: str, workflow_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    flow = _visual_definition(db, project_id, workflow_id)
    existing = db.scalar(select(func.count()).select_from(VisualWorkflowRun)
                         .where(VisualWorkflowRun.workflow_id == workflow_id))
    if existing:
        raise HTTPException(409, 'This workflow has execution history; retain it for provenance')
    db.delete(flow)
    db.add(AuditEvent(operation='visual_flow_deleted', project_id=project_id, details=f'flow={workflow_id}'))
    db.commit()
    return {'deleted': True}


@app.get('/api/projects/{project_id}/visual-workflows/{workflow_id}/runs')
def list_visual_workflow_runs(project_id: str, workflow_id: str,
                               db: Session = Depends(get_db)):
    require_project(db, project_id)
    _visual_definition(db, project_id, workflow_id)
    rows = db.scalars(select(VisualWorkflowRun).where(VisualWorkflowRun.workflow_id == workflow_id,
        VisualWorkflowRun.project_id == project_id)
        .order_by(VisualWorkflowRun.created_at.desc()).limit(15)).all()
    return [{'id': r.id, 'createdAt': r.created_at.isoformat(), 'workflowVersion': r.workflow_version,
             'projectVersion': r.project_version, 'seedId': r.seed_id,
             'findingCount': r.result['findingCount'], 'providerCalls': r.result['providerCalls']}
            for r in rows]


@app.get('/api/projects/{project_id}/visual-workflows/{workflow_id}/runs/{run_id}')
def read_visual_workflow_run(project_id: str, workflow_id: str, run_id: str,
                              db: Session = Depends(get_db)):
    require_project(db, project_id)
    row = db.get(VisualWorkflowRun, run_id)
    if row is None or row.project_id != project_id or row.workflow_id != workflow_id:
        raise HTTPException(404, 'Run not found')
    return {'id': row.id, 'workflowId': workflow_id, 'seedId': row.seed_id,
            'projectVersion': row.project_version, 'workflowVersion': row.workflow_version,
            **row.result}


@app.post('/api/projects/{project_id}/visual-workflows/{workflow_id}/execute',
          dependencies=[Depends(rate_limit)])
async def execute_visual_workflow(project_id: str, workflow_id: str,
                                   payload: visual_workflows.ExecuteDefinition,
                                   request: Request, db: Session = Depends(get_db)):
    project = require_project(db, project_id)
    flow = _visual_definition(db, project_id, workflow_id)
    if project.version != payload.projectVersion:
        raise HTTPException(409, 'Investigation changed; refresh before running')
    seed = db.get(Node, (project_id, payload.nodeId))
    if seed is None:
        raise HTTPException(404, 'Starting entity not found')
    if seed.type != flow.seed_type:
        raise HTTPException(422, 'Starting entity type does not match workflow')
    captured = {'projectId': project_id, 'id': seed.id, 'label': seed.label, 'type': seed.type,
                'externalId': seed.external_id}
    revision = flow.version
    definition = {'name': flow.name, 'seedType': flow.seed_type, 'steps': flow.steps}
    actor_id = getattr(request.state, 'access_user_id', None) if access_mode() == 'users' else None
    def guard():
        db.expire_all()
        if access_mode() == 'users':
            actor = db.get(AccessUser, actor_id) if actor_id else None
            if not actor or not actor.enabled:
                raise HTTPException(403, 'Research account no longer has access')
            check_project(db, actor, project_id, write=True)
        current = db.get(Project, project_id)
        node = db.get(Node, (project_id, payload.nodeId))
        current_flow = db.get(VisualWorkflow, workflow_id)
        if (current is None or current.version != payload.projectVersion
                or node is None or node.label != captured['label'] or node.type != captured['type']
                or node.external_id != captured['externalId']
                or current_flow is None or current_flow.version != revision):
            raise HTTPException(409, 'Graph or workflow changed during execution; discard results and retry')
        db.rollback()  # The guard only reads; release its snapshot before provider calls.
    guard()
    result = await visual_workflows.execute(definition, seed=captured, guard=guard)
    guard()
    row = VisualWorkflowRun(id=str(uuid.uuid4()), project_id=project_id, workflow_id=workflow_id,
                            actor_user_id=actor_id, workflow_version=revision,
                            project_version=payload.projectVersion, seed_id=seed.id, result=result)
    db.add(row)
    db.add(AuditEvent(operation='visual_flow_run', project_id=project_id,
                      details=f'flow={workflow_id} calls={result["providerCalls"]}'))
    db.commit()
    return {'id': row.id, 'workflowId': workflow_id, 'seedId': seed.id,
            'projectVersion': payload.projectVersion, 'workflowVersion': revision, **result}


@app.post("/api/transforms/username-discovery", dependencies=[Depends(rate_limit)])
async def discover_public_username(payload: osint_transforms.UsernameDiscoveryQuery):
    return await osint_transforms.username_discovery(payload.username)


@app.post("/api/transforms/infrastructure", dependencies=[Depends(rate_limit)])
async def infrastructure_inspection(payload: infrastructure_intel.InfrastructureQuery):
    return await infrastructure_intel.inspect(payload.provider, payload.value)


@app.post("/api/transforms/optional-intelligence", dependencies=[Depends(rate_limit)])
async def optional_intelligence_inspection(payload: commercial_intelligence.PremiumQuery):
    return await commercial_intelligence.inspect(payload.provider, payload.value,
                                                allow_paid=payload.allow_paid)


@app.get("/api/workflows/catalog")
def workflow_catalog():
    return workflows.catalog()


@app.get("/api/projects/{project_id}/workflows")
def list_workflows(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    runs = db.scalars(select(WorkflowRun).where(WorkflowRun.project_id == project_id)
                      .order_by(WorkflowRun.created_at.desc()).limit(30)).all()
    return [workflows.workflow_dict(row) for row in runs]


@app.post("/api/projects/{project_id}/workflows", status_code=202)
async def start_workflow(project_id: str, payload: StartWorkflow, request: Request, db: Session = Depends(get_db)):
    p = get_project(db, project_id)
    inputs = workflows.ensure_inputs(p, payload.template, payload.entityIds)
    active = db.scalars(select(WorkflowRun).where(WorkflowRun.project_id == project_id,
                                    WorkflowRun.status.in_(['queued','running']))).all()
    if job_queue.external_mode():
        # Active runs persist across web restarts; workers reclaim expired leases.
        if len(active) >= 2:
            raise HTTPException(429, 'Only two active workflows per investigation')
    else:
        for old in active:
            if old.id not in workflows.TASKS:
                old.status = 'interrupted'
        active = [old for old in active if old.id in workflows.TASKS]
        if len(active) >= 2:
            raise HTTPException(429, 'Only two active workflows per investigation')
    run = WorkflowRun(id=str(uuid.uuid4()), project_id=project_id, template=payload.template,
                      actor_user_id=getattr(request.state, 'access_user_id', None) if access_mode() == 'users' else None,
                      status='queued', inputs=inputs, steps=[], findings=[], errors=[],
                      max_retries=payload.maxRetries, cancel_requested=False, approved_count=0)
    db.add(run)
    db.add(AuditEvent(operation='workflow_started', project_id=project_id,
                      details=f'run={run.id} template={run.template} inputs={len(inputs)}'))
    if job_queue.external_mode():
        job_queue.enqueue(db, project_id=project_id, kind='workflow', target_id=run.id)
        db.commit()
    else:
        db.commit()
        # Local development remains compatible with the earlier embedded runner.
        factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
        workflows.schedule_run(run.id, factory)
    return workflows.workflow_dict(run)


@app.get("/api/projects/{project_id}/workflows/{run_id}")
def read_workflow(project_id: str, run_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    run = db.get(WorkflowRun, run_id)
    if not run or run.project_id != project_id:
        raise HTTPException(404, "Workflow not found")
    # An interrupted local worker cannot continue after application restart.
    if not job_queue.external_mode() and run.status in ('queued','running') and run.id not in workflows.TASKS:
        run.status = 'interrupted'
        db.commit()
    return workflows.workflow_dict(run, details=True)


@app.post("/api/projects/{project_id}/workflows/{run_id}/cancel")
def stop_workflow(project_id: str, run_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    run = db.get(WorkflowRun, run_id)
    if not run or run.project_id != project_id:
        raise HTTPException(404, "Workflow not found")
    workflows.cancel_run(run)
    if job_queue.external_mode():
        job_queue.cancel_queued(db, kind='workflow', target_id=run.id)
    db.commit()
    return {"cancelRequested": True}


@app.post("/api/projects/{project_id}/workflows/{run_id}/retry", status_code=202)
async def retry_workflow(project_id: str, run_id: str, request: Request, db: Session = Depends(get_db)):
    get_project(db, project_id)
    previous = db.get(WorkflowRun, run_id)
    if not previous or previous.project_id != project_id:
        raise HTTPException(404, 'Workflow not found')
    if previous.status not in ('failed','cancelled','interrupted'):
        raise HTTPException(409, 'Only failed, cancelled, or interrupted workflows may be retried')
    p = get_project(db, project_id)
    ids = [row['id'] for row in previous.inputs]
    workflows.ensure_inputs(p, previous.template, ids)
    return await start_workflow(project_id, StartWorkflow(template=previous.template,
                             entityIds=ids, maxRetries=previous.max_retries), request, db)


@app.post("/api/projects/{project_id}/workflows/{run_id}/approve")
def approve_workflow(project_id: str, run_id: str, payload: ApproveWorkflow, db: Session = Depends(get_db)):
    p = get_project(db, project_id)
    run = db.get(WorkflowRun, run_id)
    if not run or run.project_id != project_id:
        raise HTTPException(404, 'Workflow not found')
    return workflows.approve_run(run, p, payload.indices, payload.projectVersion, db)


# ============== v0.17 Evidence & Case Management ==============
def case_clock(value):
    return value.isoformat() if value else ''


def case_revision(project, version):
    if project.version != version:
        raise HTTPException(409, 'The project has changed. Reload and review the latest version before retrying.')


def case_snapshot(db, project, name, note=''):
    record = CaseSnapshot(id=str(uuid.uuid4()), project_id=project.id, name=name, note=note,
                          graph_version=project.version, graph=serialize_project(project))
    db.add(record)
    return record


@app.delete('/api/projects/{project_id}')
def delete_project(project_id: str, payload: DeleteProjectRequest, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    case_revision(project, payload.projectVersion)
    if payload.title != project.title:
        raise HTTPException(422, 'The confirmation title does not match this investigation')
    running = db.scalars(select(WorkflowRun).where(WorkflowRun.project_id == project_id,
                                                 WorkflowRun.status.in_(['queued', 'running']))).first()
    if running:
        raise HTTPException(409, 'Cancel active workflows before deleting this investigation')
    # Explicit child cleanup makes SQLite test behavior independent of FK PRAGMA;
    # PostgreSQL also has cascade constraints as a second safety net.
    for table in (EvidenceCapture, WorkflowRun, VisualWorkflow, VisualWorkflowRun, SavedGraphView, BackgroundJob, EntityMerge, CaseSnapshot, CaseCollection, CaseSource, EvidenceCheckpoint, MonitorNotification, MonitorCheck, ResearchMonitor):
        db.execute(delete(table).where(table.project_id == project_id))
    db.delete(project)
    db.add(AuditEvent(operation='project_deleted', project_id=project_id,
                      details=f'previous_version={payload.projectVersion}'))
    db.commit()
    return {'deleted': True, 'id': project_id}


@app.post('/api/projects/{project_id}/nodes/bulk-delete')
def bulk_delete_nodes(project_id: str, payload: DeleteNodesRequest, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    case_revision(project, payload.projectVersion)
    ids = set(payload.ids)
    existing = {n.id for n in project.nodes}
    if ids - existing:
        raise HTTPException(422, f'Unknown entity IDs: {len(ids - existing)}')
    # A recovery point is written in the same transaction as the deletion.
    case_snapshot(db, project, f'Before deleting {len(ids)} nodes', 'Automatic pre-deletion snapshot')
    dropped_edges = sum(e.source in ids or e.target in ids for e in project.edges)
    project.edges[:] = [e for e in project.edges if e.source not in ids and e.target not in ids]
    project.nodes[:] = [n for n in project.nodes if n.id not in ids]
    for item in db.scalars(select(CaseCollection).where(CaseCollection.project_id == project_id)).all():
        item.entity_ids = [x for x in item.entity_ids if x not in ids]
    # Preserve original case source records as historical evidence; linked references
    # are pruned so the UI never claims links to nonexistent live entities.
    for item in db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)).all():
        item.entity_ids = [x for x in item.entity_ids if x not in ids]
    project.version += 1
    project.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(operation='nodes_bulk_deleted', project_id=project_id,
                      details=f'nodes={len(ids)} edges={dropped_edges} version={project.version}'))
    db.commit()
    return {'deletedNodes': len(ids), 'deletedRelationships': dropped_edges, 'version': project.version,
            'recoverySnapshotCreated': True}


@app.get('/api/projects/{project_id}/snapshots')
def list_case_snapshots(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(CaseSnapshot).where(CaseSnapshot.project_id == project_id)
                      .order_by(CaseSnapshot.created_at.desc())).all()
    return [{'id': s.id, 'name': s.name, 'note': s.note, 'graphVersion': s.graph_version,
             'entities': len(s.graph.get('nodes', [])), 'createdAt': case_clock(s.created_at)} for s in rows]


@app.post('/api/projects/{project_id}/snapshots', status_code=201)
def create_case_snapshot(project_id: str, payload: CreateSnapshotRequest, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    case_revision(project, payload.projectVersion)
    record = case_snapshot(db, project, payload.name, payload.note)
    db.add(AuditEvent(operation='snapshot_created', project_id=project_id, details=''))
    db.commit()
    return {'id': record.id, 'name': record.name, 'graphVersion': record.graph_version}


@app.post('/api/projects/{project_id}/snapshots/{snapshot_id}/restore')
def restore_case_snapshot(project_id: str, snapshot_id: str, payload: RestoreSnapshotRequest,
                          db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    case_revision(project, payload.projectVersion)
    snapshot = db.get(CaseSnapshot, snapshot_id)
    if not snapshot or snapshot.project_id != project_id:
        raise HTTPException(404, 'Snapshot not found')
    # Restoring must not lose the current state. Save it as a new recovery point.
    case_snapshot(db, project, 'Before snapshot restoration', f'Restoring {snapshot.name}')
    data = GraphData.model_validate({**snapshot.graph, 'version': project.version})
    # Reuse the existing validated full-graph writer and optimistic revision checks.
    result = save_project(project_id, data, db)
    return {'restored': True, 'version': result['version']}


@app.get('/api/projects/{project_id}/collections')
def list_case_collections(project_id: str, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    valid = {n.id for n in project.nodes}
    records = db.scalars(select(CaseCollection).where(CaseCollection.project_id == project_id)
                         .order_by(CaseCollection.created_at.desc())).all()
    return [{'id': c.id, 'name': c.name, 'entityIds': [x for x in c.entity_ids if x in valid],
             'createdAt': case_clock(c.created_at)} for c in records]


@app.post('/api/projects/{project_id}/collections', status_code=201)
def create_case_collection(project_id: str, payload: CreateCollectionRequest, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    case_revision(project, payload.projectVersion)
    if set(payload.entityIds) - {n.id for n in project.nodes}:
        raise HTTPException(422, 'A selected entity no longer exists')
    record = CaseCollection(id=str(uuid.uuid4()), project_id=project_id, name=payload.name,
                            entity_ids=payload.entityIds)
    db.add(record)
    db.add(AuditEvent(operation='collection_created', project_id=project_id, details=''))
    db.commit()
    return {'id': record.id, 'name': record.name, 'entityIds': record.entity_ids}


@app.delete('/api/projects/{project_id}/collections/{collection_id}')
def delete_case_collection(project_id: str, collection_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    record = db.get(CaseCollection, collection_id)
    if not record or record.project_id != project_id:
        raise HTTPException(404, 'Collection not found')
    db.delete(record)
    db.commit()
    return {'deleted': True}


@app.get('/api/projects/{project_id}/sources')
def list_case_sources(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)
                      .order_by(CaseSource.created_at.desc())).all()
    return [{'id': s.id, 'title': s.title, 'url': s.url, 'citation': s.citation,
             'notes': s.notes, 'entityIds': s.entity_ids, 'observedAt': s.observed_at,
             'createdAt': case_clock(s.created_at)} for s in rows]


@app.post('/api/projects/{project_id}/sources', status_code=201)
def create_case_source(project_id: str, payload: CreateSourceRequest, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    if set(payload.entityIds) - {n.id for n in project.nodes}:
        raise HTTPException(422, 'Unknown linked entity')
    record = CaseSource(id=str(uuid.uuid4()), project_id=project_id, title=payload.title,
                        url=payload.url, citation=payload.citation, notes=payload.notes,
                        entity_ids=payload.entityIds, observed_at=payload.observedAt)
    db.add(record)
    db.add(AuditEvent(operation='source_record_added', project_id=project_id, details=''))
    db.commit()
    return {'id': record.id, 'title': record.title}


# ============== v0.31.1 Evidence Vault (analyst-supplied files only) ==============
@app.get('/api/projects/{project_id}/evidence-captures')
def list_evidence_captures(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(EvidenceCapture).where(EvidenceCapture.project_id == project_id)
                      .order_by(EvidenceCapture.created_at.desc())).all()
    return [evidence_capture.view(row) for row in rows]


@app.post('/api/projects/{project_id}/evidence-captures', status_code=201)
def create_evidence_capture(project_id: str, payload: evidence_capture.CaptureInput,
                            request: Request, db: Session = Depends(get_db)):
    project = require_project(db, project_id)
    return evidence_capture.create(db, project, payload,
        actor_id=getattr(request.state, 'access_user_id', None) or '')


@app.get('/api/projects/{project_id}/evidence-captures/manifest')
def evidence_capture_manifest(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(EvidenceCapture).where(EvidenceCapture.project_id == project_id)
                      .order_by(EvidenceCapture.created_at.asc(), EvidenceCapture.id.asc())).all()
    return evidence_capture.manifest(rows)


@app.get('/api/projects/{project_id}/evidence-captures/{capture_id}/verify')
def verify_evidence_capture(project_id: str, capture_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    row = evidence_capture.get_capture(db, project_id, capture_id)
    return {'id': row.id, **evidence_capture.verify(row)}


@app.get('/api/projects/{project_id}/evidence-captures/{capture_id}/content')
def download_evidence_capture(project_id: str, capture_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    row = evidence_capture.get_capture(db, project_id, capture_id)
    if not evidence_capture.verify(row)['verified']:
        raise HTTPException(409, 'Stored evidence failed SHA-256 integrity verification')
    extension = evidence_capture.MEDIA[row.media_type]
    # Never render user-provided HTML, SVG or an image inline in Atlas's origin.
    return Response(content=row.content, media_type='application/octet-stream', headers={
        'Content-Disposition': f'attachment; filename="atlas-evidence-{row.id}{extension}"',
        'X-Atlas-Content-SHA256': row.content_sha256,
        'Content-Security-Policy': 'sandbox',
        'X-Content-Type-Options': 'nosniff',
    })


@app.get('/api/projects/{project_id}/report')
def report_case(project_id: str, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    source_rows = db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)).all()
    capture_rows = db.scalars(select(EvidenceCapture).where(EvidenceCapture.project_id == project_id)
                             .order_by(EvidenceCapture.created_at.asc())).all()
    return build_report(project, source_rows, capture_rows)


@app.get('/api/projects/{project_id}/briefings/templates')
def briefing_templates(project_id: str, db: Session = Depends(get_db)):
    return report_templates.list_templates(db, project_id)


@app.post('/api/projects/{project_id}/briefings/templates', status_code=201)
def briefing_create_template(project_id: str, payload: report_templates.CreateTemplateRequest,
                             request: Request, db: Session = Depends(get_db)):
    actor = getattr(request.state, 'access_user_id', 'legacy')
    return report_templates.create(db, project_id, payload, actor)


@app.get('/api/projects/{project_id}/briefings/sources')
def briefing_source_catalog(project_id: str, db: Session = Depends(get_db)):
    return intelligence_briefings.source_catalog(db, project_id)


@app.post('/api/projects/{project_id}/briefings/preview')
def briefing_preview(project_id: str, payload: intelligence_briefings.BriefingDraft,
                     db: Session = Depends(get_db)):
    return intelligence_briefings.preview(db, project_id, payload)


@app.post('/api/projects/{project_id}/briefings/issue', status_code=201)
def briefing_issue(project_id: str, payload: intelligence_briefings.IssueBriefingRequest,
                   request: Request, db: Session = Depends(get_db)):
    actor = getattr(request.state, 'access_user_id', 'legacy')
    return intelligence_briefings.issue(db, project_id, payload, actor)


@app.get('/api/projects/{project_id}/briefings')
def briefing_list(project_id: str, limit: int = 50, db: Session = Depends(get_db)):
    return intelligence_briefings.list_editions(db, project_id, limit=limit)


# v0.32.3 — collaboration endpoints are investigation-scoped. The existing
# session/CSRF/project editor gate is enforced by security_middleware.
@app.get('/api/projects/{project_id}/briefings/reviews')
def briefing_review_list(project_id: str, limit: int = 50, db: Session = Depends(get_db)):
    return briefing_collaboration.list_drafts(db, project_id, limit)


@app.post('/api/projects/{project_id}/briefings/reviews', status_code=201)
def briefing_review_create(project_id: str, payload: briefing_collaboration.CreateReviewDraft,
                           request: Request, db: Session = Depends(get_db)):
    return briefing_collaboration.create(db, project_id, payload,
        getattr(request.state, 'access_user_id', 'legacy'))


@app.get('/api/projects/{project_id}/briefings/reviews/{draft_id}')
def briefing_review_detail(project_id: str, draft_id: str, db: Session = Depends(get_db)):
    return briefing_collaboration.get_draft(db, project_id, draft_id)


@app.patch('/api/projects/{project_id}/briefings/reviews/{draft_id}')
def briefing_review_update(project_id: str, draft_id: str,
                           payload: briefing_collaboration.UpdateReviewDraft,
                           request: Request, db: Session = Depends(get_db)):
    return briefing_collaboration.update(db, project_id, draft_id, payload,
        getattr(request.state, 'access_user_id', 'legacy'))


@app.post('/api/projects/{project_id}/briefings/reviews/{draft_id}/submit')
def briefing_review_submit(project_id: str, draft_id: str,
                           payload: briefing_collaboration.RevisionAction,
                           request: Request, db: Session = Depends(get_db)):
    return briefing_collaboration.submit(db, project_id, draft_id, payload.expectedRevision,
        getattr(request.state, 'access_user_id', 'legacy'))


@app.post('/api/projects/{project_id}/briefings/reviews/{draft_id}/comments')
def briefing_review_comment(project_id: str, draft_id: str,
                            payload: briefing_collaboration.ReviewComment,
                            request: Request, db: Session = Depends(get_db)):
    return briefing_collaboration.comment(db, project_id, draft_id, payload,
        getattr(request.state, 'access_user_id', 'legacy'))


@app.post('/api/projects/{project_id}/briefings/reviews/{draft_id}/decision')
def briefing_review_decide(project_id: str, draft_id: str,
                           payload: briefing_collaboration.ReviewDecision,
                           request: Request, db: Session = Depends(get_db)):
    return briefing_collaboration.decide(db, project_id, draft_id, payload,
        getattr(request.state, 'access_user_id', 'legacy'))


@app.post('/api/projects/{project_id}/briefings/reviews/{draft_id}/publish', status_code=201)
def briefing_review_publish(project_id: str, draft_id: str,
                            payload: briefing_collaboration.RevisionAction,
                            request: Request, db: Session = Depends(get_db)):
    return briefing_collaboration.publish(db, project_id, draft_id, payload.expectedRevision,
        getattr(request.state, 'access_user_id', 'legacy'))


@app.get('/api/projects/{project_id}/briefings/{edition_id}')
def briefing_detail(project_id: str, edition_id: str, db: Session = Depends(get_db)):
    return intelligence_briefings.get_edition(db, project_id, edition_id)


@app.get('/api/projects/{project_id}/briefings/{edition_id}/export')
def briefing_download(project_id: str, edition_id: str, format: str = 'markdown',
                      db: Session = Depends(get_db)):
    # Client downloads a Blob. Never serve analyst-authored HTML inline on the app origin.
    return intelligence_briefings.export(db, project_id, edition_id, format)


@app.get('/api/projects/{project_id}/briefings/{edition_id}/export/pdf')
def briefing_download_pdf(project_id: str, edition_id: str, db: Session = Depends(get_db)):
    # Project access is checked by security_middleware before this handler.
    # Revalidate the immutable edition digest before exporting binary bytes.
    edition, pdf = briefing_pdf.export_edition(db, project_id, edition_id)
    return Response(content=pdf, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="atlas-briefing-{edition["id"]}.pdf"',
        'Cache-Control': 'private, no-store',
        'X-Atlas-Edition-SHA256': edition['sha256'],
    })


@app.get('/api/projects/{project_id}/provenance')
def get_evidence_provenance(project_id: str, db: Session = Depends(get_db)):
    """Read-only integrity comparison and project-scoped operational audit."""
    return evidence_provenance.provenance_overview(db, get_project(db, project_id))


@app.post('/api/projects/{project_id}/provenance/checkpoints', status_code=201)
def add_evidence_checkpoint(project_id: str, payload: CreateEvidenceCheckpoint,
                            db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    case_revision(project, payload.projectVersion)
    try:
        checkpoint_id = evidence_provenance.create_checkpoint(db, project, payload.note.strip())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Concurrent checkpoint creation; refresh and retry') from exc
    return {'checkpointId': checkpoint_id,
            'provenance': evidence_provenance.provenance_overview(db, project)}


@app.post('/api/projects/{project_id}/reports/structured')
def structured_report_case(project_id: str, payload: StructuredReportRequest,
                           db: Session = Depends(get_db)):
    """Preview/download a read-only text report from one saved investigation revision."""
    project = get_project(db, project_id)
    if payload.projectVersion != project.version:
        raise HTTPException(409, 'Investigation changed; refresh the report preview')
    sources = db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)).all()
    try:
        return generate_structured_report(project, sources, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/projects/{project_id}/imports/preview")
def preview_bulk_import(project_id: str, payload: DataImportRequest, db: Session = Depends(get_db)):
    p = get_project(db, project_id)
    if payload.format in {s.strip() for s in os.getenv('ATLAS_DISABLED_CONNECTORS', '').split(',')}:
        raise HTTPException(403, 'Connector disabled on this server')
    try:
        result = data_integration.prepare(payload, p)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    result["projectVersion"] = p.version
    return result


@app.post("/api/projects/{project_id}/imports/commit")
def commit_bulk_import(project_id: str, payload: CommitDataImport, db: Session = Depends(get_db)):
    # Reparse the exact data on commit. No trusting browser-supplied graph records.
    if payload.format in {s.strip() for s in os.getenv('ATLAS_DISABLED_CONNECTORS', '').split(',')}:
        raise HTTPException(403, 'Connector disabled on this server')
    p = get_project(db, project_id)
    if p.version != payload.projectVersion:
        raise HTTPException(409, "Project was modified since import preview; review again")
    try:
        candidate = data_integration.prepare(payload, p)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if payload.fingerprint != candidate['fingerprint']:
        raise HTTPException(409, "Import content changed since preview")
    node_ids=set(payload.nodeKeys);edge_ids=set(payload.edgeKeys)
    if len(node_ids)!=len(payload.nodeKeys) or len(edge_ids)!=len(payload.edgeKeys):
        raise HTTPException(422, 'Repeated selection key')
    if node_ids-set(n['sourceKey'] for n in candidate['nodes']):
        raise HTTPException(422, 'Unknown selected node')
    if edge_ids-set(e['sourceKey'] for e in candidate['edges']):
        raise HTTPException(422, 'Unknown selected relationship')
    chosen_nodes=[n for n in candidate['nodes'] if n['sourceKey'] in node_ids]
    chosen_edges=[e for e in candidate['edges'] if e['sourceKey'] in edge_ids]
    admissible={n.id for n in p.nodes}
    admissible.update(n['id'] for n in chosen_nodes)
    if any(e['source'] not in admissible or e['target'] not in admissible for e in chosen_edges):
        raise HTTPException(422,'Select both endpoints of each imported relationship')
    to_add_nodes=[n for n in chosen_nodes if n['status']=='new']
    to_add_edges=[e for e in chosen_edges if e['status']=='new']
    if len(p.nodes)+len(to_add_nodes)>2000 or len(p.edges)+len(to_add_edges)>8000:
        raise HTTPException(422,'Project node/edge limits exceeded')
    for n in to_add_nodes:
        d=n['data'];p.nodes.append(Node(project_id=p.id,ordinal=len(p.nodes),id=d['id'],
                        type=d['type'],label=d['label'],x=float(d.get('x',0)),y=float(d.get('y',0)),
                        description=d.get('description',''),citation=d.get('citation',''),
                        url=d.get('url',''),external_id=d.get('externalId','')))
    for e in to_add_edges:
        d=e['data'];p.edges.append(Edge(project_id=p.id,ordinal=len(p.edges),id=d['id'],
                        source=d['source'],target=d['target'],label=d['label'],
                        confidence=d['confidence'],citation=d.get('citation',''),
                        url=d.get('url',''),notes=d.get('notes',''),provider=d.get('provider','Bulk import'),
                        observed_at=d.get('observedAt','')))
    if to_add_nodes or to_add_edges:
        p.version+=1;p.updated_at=datetime.now(timezone.utc)
        db.add(AuditEvent(operation='bulk_data_import',project_id=p.id,
                          details=f"format={payload.format} nodes={len(to_add_nodes)} edges={len(to_add_edges)}"))
        db.commit()
    return {'addedNodes':len(to_add_nodes),'addedEdges':len(to_add_edges),'version':p.version,
            'ignoredExisting':len(chosen_nodes)+len(chosen_edges)-len(to_add_nodes)-len(to_add_edges)}


@app.get('/api/connectors')
def list_registered_connectors():
    return integration_registry.catalog()


# Atlas v0.19 — temporal and geographical observations. No external geocoding.
@app.get('/api/projects/{project_id}/spacetime')
def read_spacetime(project_id: str, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    rows = db.scalars(select(TemporalObservation).where(TemporalObservation.project_id == project_id)
                      .order_by(TemporalObservation.start_at, TemporalObservation.id)).all()
    sources = db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)).all()
    response = temporal_intel.timeline(project, rows, sources)
    response['projectVersion'] = project.version
    response['observations'] = [temporal_intel.serialize_observation(o) for o in rows]
    return response


@app.post('/api/projects/{project_id}/spacetime/observations', status_code=201)
def create_temporal_observation(project_id: str, payload: temporal_intel.ObservationInput,
                                db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    if project.version != payload.projectVersion:
        raise HTTPException(409, 'Project changed; reload before saving observation')
    if set(payload.entityIds) - {n.id for n in project.nodes}:
        raise HTTPException(422, 'Linked entity no longer exists')
    count = db.scalar(select(func.count()).select_from(TemporalObservation)
                      .where(TemporalObservation.project_id == project_id)) or 0
    if count >= 2000:
        raise HTTPException(422, 'Maximum 2,000 manual observations per project')
    row = TemporalObservation(id=str(uuid.uuid4()), project_id=project_id, title=payload.title,
        kind=payload.kind, start_at=temporal_intel.canonical_date(payload.startAt),
        end_at=temporal_intel.canonical_date(payload.endAt) if payload.endAt else '',
        location_label=payload.locationLabel, latitude=payload.latitude, longitude=payload.longitude,
        entity_ids=payload.entityIds, confidence=payload.confidence,
        citation=payload.citation, source_url=payload.sourceUrl, notes=payload.notes)
    db.add(row)
    project.version += 1
    project.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(operation='temporal_observation_created', project_id=project_id, details=''))
    db.commit()
    return {'observation': temporal_intel.serialize_observation(row), 'version': project.version}


@app.post('/api/projects/{project_id}/spacetime/observations/{observation_id}/delete')
def delete_temporal_observation(project_id: str, observation_id: str,
                                payload: temporal_intel.ObservationDelete, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    if project.version != payload.projectVersion:
        raise HTTPException(409, 'Project changed; reload before deleting observation')
    row = db.get(TemporalObservation, observation_id)
    if not row or row.project_id != project_id:
        raise HTTPException(404, 'Observation not found')
    db.delete(row)
    project.version += 1
    project.updated_at = datetime.now(timezone.utc)
    db.add(AuditEvent(operation='temporal_observation_deleted', project_id=project_id, details=''))
    db.commit()
    return {'deleted': True, 'version': project.version}


@app.get('/api/projects/{project_id}/spacetime/history')
def read_historical_intelligence(project_id: str, db: Session = Depends(get_db)):
    """Read-only event/record clocks and saved graph-state transitions."""
    project = get_project(db, project_id)
    snapshots = db.scalars(select(CaseSnapshot).where(CaseSnapshot.project_id == project_id)
                           .order_by(CaseSnapshot.created_at.desc(), CaseSnapshot.id.desc())
                           .limit(historical_intelligence.MAX_SNAPSHOTS)).all()
    count = db.scalar(select(func.count()).select_from(CaseSnapshot)
                      .where(CaseSnapshot.project_id == project_id)) or 0
    observations = db.scalars(select(TemporalObservation)
                              .where(TemporalObservation.project_id == project_id)).all()
    sources = db.scalars(select(CaseSource).where(CaseSource.project_id == project_id)).all()
    return historical_intelligence.build_history(project, snapshots, observations, sources,
                                                 total_snapshots=count)


@app.get('/api/projects/{project_id}/spacetime/compare/{snapshot_id}')
def compare_temporal_snapshot(project_id: str, snapshot_id: str, db: Session = Depends(get_db)):
    project = get_project(db, project_id)
    snapshot = db.get(CaseSnapshot, snapshot_id)
    if not snapshot or snapshot.project_id != project_id:
        raise HTTPException(404, 'Snapshot not found')
    return temporal_intel.snapshot_difference(project, snapshot)


# Atlas v0.20 — persistent, review-only public-source monitoring.
@app.get('/api/monitoring/catalog')
def monitor_catalog():
    return {'scheduledEnabled': os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1',
            'providers': monitoring.catalog_providers(),
            'minIntervalMinutes': 60, 'maxMonitorsPerProject': monitoring.MAX_MONITORS,
            'notice': 'Provider checks are passive public-data requests. Provider may log the identifier queried.'}


@app.get('/api/projects/{project_id}/monitors')
def list_monitors(project_id: str, db: Session = Depends(get_db)):
    project = require_project(db, project_id)
    rows = db.scalars(select(ResearchMonitor).where(ResearchMonitor.project_id == project.id)
                      .order_by(ResearchMonitor.created_at.desc())).all()
    return [monitoring.monitor_dict(m) for m in rows]


@app.post('/api/projects/{project_id}/monitors', status_code=201)
def create_monitor(project_id: str, data: monitoring.MonitorCreate, request: Request, db: Session = Depends(get_db)):
    actor = getattr(request.state, 'access_user_id', None) if access_mode() == 'users' else None
    return monitoring.monitor_dict(monitoring.register(db, get_project(db, project_id), data, actor_user_id=actor))


@app.post('/api/projects/{project_id}/monitors/{monitor_id}/state')
def set_monitor_state(project_id: str, monitor_id: str, data: monitoring.MonitorState,
                      request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    m = monitoring.get_monitor(db, project_id, monitor_id)
    if m.status == 'running':
        raise HTTPException(409, 'Wait until the current provider check finishes')
    values = {'enabled': data.enabled}
    if data.enabled:
        if access_mode() == 'users':
            values['actor_user_id'] = request.state.access_user_id
        due = monitoring.now()
        cooldown = monitoring.cooldown_seconds(m.kind)
        if cooldown > 60 and m.last_checked_at:
            due = max(due, monitoring.aware(m.last_checked_at) + __import__('datetime').timedelta(seconds=cooldown))
        values['next_due_at'] = due
    updated = db.execute(update(ResearchMonitor).where(ResearchMonitor.id == m.id,
                         ResearchMonitor.status != 'running').values(**values))
    if updated.rowcount != 1:
        raise HTTPException(409, 'Wait until the current provider check finishes')
    db.add(AuditEvent(operation='monitor_state', project_id=project_id, details='enabled' if data.enabled else 'paused'))
    db.commit()
    return monitoring.monitor_dict(m)


@app.post('/api/projects/{project_id}/monitors/{monitor_id}/run', dependencies=[Depends(rate_limit)])
async def run_monitor_manually(project_id: str, monitor_id: str, request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    m = monitoring.get_monitor(db, project_id, monitor_id)
    if m.status == 'running' and (m.running_since is None or monitoring.now() - monitoring.aware(m.running_since) < __import__('datetime').timedelta(minutes=5)):
        raise HTTPException(409, 'Monitor is already running')
    cooldown = monitoring.cooldown_seconds(m.kind)
    if cooldown > 60 and not m.enabled:
        raise HTTPException(409, 'Resume the financial monitor before running a check')
    if m.last_checked_at and monitoring.now() - monitoring.aware(m.last_checked_at) < __import__('datetime').timedelta(seconds=cooldown):
        raise HTTPException(429, f'Wait at least {cooldown} seconds between checks')
    if access_mode() == 'users':
        m.actor_user_id = request.state.access_user_id
        db.commit()  # Persist the new actor before any worker can claim the monitor.
    if job_queue.external_mode():
        job = job_queue.enqueue(db, project_id=project_id, kind='monitor', target_id=monitor_id)
        db.commit()
        return Response(content=__import__('json').dumps({'status':'queued','jobId':job.id}),
                        media_type='application/json', status_code=202)
    # Uses its own short-lived sessions; no session is held open across network IO.
    result = await monitoring.run_check(monitor_id)
    if result is None:
        raise HTTPException(409, 'Monitor unavailable; its entity may have been removed')
    return result


@app.get('/api/projects/{project_id}/monitors/{monitor_id}/history')
def monitor_history(project_id: str, monitor_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    monitoring.get_monitor(db, project_id, monitor_id)
    rows = db.scalars(select(MonitorCheck).where(MonitorCheck.project_id == project_id,
                       MonitorCheck.monitor_id == monitor_id)
                      .order_by(MonitorCheck.checked_at.desc()).limit(100)).all()
    return [monitoring.check_dict(row) for row in rows]


@app.get('/api/projects/{project_id}/monitoring/dashboard')
def monitoring_dashboard(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitoring.dashboard(db, project_id, scheduled_enabled=os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1')


@app.get('/api/projects/{project_id}/monitoring/operations')
def monitoring_operations_dashboard(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_operations.overview(
        db, project_id,
        scheduled_enabled=os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1',
        external_mode=job_queue.external_mode())


@app.get('/api/projects/{project_id}/monitor-notifications')
def monitor_notifications(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(MonitorNotification).where(MonitorNotification.project_id == project_id)
                     .order_by(MonitorNotification.created_at.desc()).limit(100)).all()
    return [monitoring.notice_dict(row) for row in rows]


# v0.33.2 — case policies and explicit, locally issued monitoring digests.
# Individual-user write authorization/CSRF remains enforced by check_user_api.
@app.get('/api/projects/{project_id}/monitoring/digest/policy')
def get_monitor_digest_policy(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_digests.current_policy(db, project_id)


@app.put('/api/projects/{project_id}/monitoring/digest/policy')
def set_monitor_digest_policy(project_id: str, data: monitor_digests.PolicyUpdate,
                              request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    if access_mode() != 'users' or not getattr(request.state, 'access_user_id', None):
        raise HTTPException(403, 'Individual editor login required to change monitoring policy')
    return monitor_digests.change_policy(db, project_id, data, request.state.access_user_id)


@app.get('/api/projects/{project_id}/monitoring/digest/preview')
def preview_monitor_digest(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_digests.build_preview(db, project_id)


@app.post('/api/projects/{project_id}/monitoring/digest/editions', status_code=201)
def issue_monitor_digest(project_id: str, data: monitor_digests.DigestIssue,
                         request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    if access_mode() != 'users' or not getattr(request.state, 'access_user_id', None):
        raise HTTPException(403, 'Individual editor login required to issue monitoring digests')
    return monitor_digests.issue(db, project_id, data, request.state.access_user_id)


@app.get('/api/projects/{project_id}/monitoring/digest/editions')
def list_monitor_digest_editions(project_id: str, limit: int = 20, db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_digests.list_editions(db, project_id, limit)


@app.get('/api/projects/{project_id}/monitoring/digest/editions/{edition_id}/markdown')
def download_monitor_digest(project_id: str, edition_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    row = monitor_digests.get_edition(db, project_id, edition_id)
    content = monitor_digests.markdown(row.snapshot, row.snapshot_sha256)
    return Response(content=content, media_type='text/markdown; charset=utf-8', headers={
        'Content-Disposition': f'attachment; filename="atlas-monitor-digest-{row.id}.md"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@app.post('/api/projects/{project_id}/monitor-notifications/{notification_id}/read')
def mark_monitor_notification(project_id: str, notification_id: str, request: Request, db: Session = Depends(get_db)):
    # Compatibility endpoint: idempotent ack, with one history event per actual transition.
    from app.models import MonitorReviewEvent
    require_project(db, project_id)
    row = db.get(MonitorNotification, notification_id)
    if not row or row.project_id != project_id:
        raise HTTPException(404, 'Monitoring notification not found')
    if row.read:
        return {'id': row.id, 'read': True}
    revision = row.review_revision or 0
    reviewer = getattr(request.state, 'access_user_id', None) or 'legacy'
    moment = monitoring.now()
    changed = db.execute(update(MonitorNotification).where(
        MonitorNotification.id == notification_id,
        MonitorNotification.project_id == project_id,
        MonitorNotification.read.is_(False),
        MonitorNotification.review_revision == revision).values(
            read=True, reviewed_at=moment, reviewed_by=reviewer,
            review_revision=revision + 1))
    if changed.rowcount != 1:
        db.rollback()
        db.refresh(row)
        if row.read:
            return {'id': row.id, 'read': True}
        raise HTTPException(409, 'Alert changed. Reload before acknowledging')
    db.add(MonitorReviewEvent(id=__import__('uuid').uuid4().hex, project_id=project_id,
        notification_id=notification_id, revision=revision + 1, action='acknowledged', note='',
        reviewer_id=reviewer, from_reviewed=False, to_reviewed=True, created_at=moment))
    db.add(AuditEvent(operation='monitor_alert_acknowledged', project_id=project_id, details=row.id))
    db.commit()
    return {'id': row.id, 'read': True}


@app.post('/api/projects/{project_id}/monitor-notifications/{notification_id}/review')
def review_monitor_notification(project_id: str, notification_id: str, data: monitoring.MonitorReview,
                                request: Request, db: Session = Depends(get_db)):
    from app.models import MonitorReviewEvent
    require_project(db, project_id)
    row = db.get(MonitorNotification, notification_id)
    if not row or row.project_id != project_id:
        raise HTTPException(404, 'Monitoring notification not found')
    note = data.note.strip()
    if data.reviewed == data.expectedReviewed:
        raise HTTPException(422, 'Review action must change the alert status')
    if data.reviewed and not note:
        raise HTTPException(422, 'Enter a review note before acknowledging an alert')
    # For newer clients the revision also defeats review→reopen→review ABA races.
    revision = row.review_revision or 0
    if data.expectedRevision is not None and data.expectedRevision != revision:
        raise HTTPException(409, 'Alert revision changed. Reload before updating')
    reviewer = getattr(request.state, 'access_user_id', None) or 'legacy'
    moment = monitoring.now()
    changed = db.execute(update(MonitorNotification).where(
        MonitorNotification.id == notification_id,
        MonitorNotification.project_id == project_id,
        MonitorNotification.read == data.expectedReviewed,
        MonitorNotification.review_revision == revision).values(
            read=data.reviewed,
            review_revision=revision + 1,
            review_note=note if data.reviewed else '',
            reviewed_at=moment if data.reviewed else None,
            reviewed_by=reviewer if data.reviewed else ''))
    if changed.rowcount != 1:
        db.rollback()
        raise HTTPException(409, 'Alert changed. Reload before updating the review')
    action = 'reviewed' if data.reviewed else 'reopened'
    db.add(MonitorReviewEvent(id=__import__('uuid').uuid4().hex, project_id=project_id,
        notification_id=notification_id, revision=revision + 1, action=action, note=note,
        reviewer_id=reviewer, from_reviewed=data.expectedReviewed,
        to_reviewed=data.reviewed, created_at=moment))
    db.add(AuditEvent(operation='monitor_alert_reviewed' if data.reviewed else 'monitor_alert_reopened',
                      project_id=project_id, details=notification_id))
    db.commit()
    db.refresh(row)
    return monitoring.notice_dict(row)


# Import at module load so evidence citations are registered with Base.metadata.
from app import monitor_evidence


@app.get('/api/projects/{project_id}/monitor-notifications/{notification_id}/reviews')
def monitor_review_history(project_id: str, notification_id: str,
                           limit: int = 30, db: Session = Depends(get_db)):
    # Read-only and investigation-scoped: assigned viewers may inspect history.
    from app.models import MonitorReviewEvent
    require_project(db, project_id)
    notice = db.get(MonitorNotification, notification_id)
    if not notice or notice.project_id != project_id:
        raise HTTPException(404, 'Monitoring notification not found')
    size = min(50, max(1, limit))
    events = db.scalars(select(MonitorReviewEvent).where(
        MonitorReviewEvent.project_id == project_id,
        MonitorReviewEvent.notification_id == notification_id)
        .order_by(MonitorReviewEvent.revision.desc()).limit(size)).all()
    return [monitoring.review_event_dict(event) for event in events]


from app import monitor_verification

@app.get('/api/projects/{project_id}/monitoring/evidence')
def list_monitor_evidence(project_id: str, limit: int = 30,
                          notificationId: str | None = None, db: Session = Depends(get_db)):
    """Bounded, investigation-scoped read; remains available after monitor deletion."""
    require_project(db, project_id)
    return monitor_evidence.list_citations(db, project_id, limit=limit,
                                           notification_id=notificationId)


@app.post('/api/projects/{project_id}/monitor-notifications/{notification_id}/evidence', status_code=201)
def capture_monitor_evidence(project_id: str, notification_id: str,
                             data: monitor_evidence.CaptureRequest, request: Request,
                             db: Session = Depends(get_db)):
    """An explicit case-editor action; never writes to the investigation graph."""
    require_project(db, project_id)
    actor = getattr(request.state, 'access_user_id', None) or 'legacy'
    return monitor_evidence.capture(db, project_id, notification_id, data, actor)


@app.get('/api/projects/{project_id}/monitoring/evidence/{citation_id}/verifications')
def list_monitor_verifications(project_id: str, citation_id: str, limit: int = 30,
                               db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_verification.list_verifications(db, project_id, citation_id, limit=limit)


@app.post('/api/projects/{project_id}/monitoring/evidence/{citation_id}/verifications', status_code=201)
def assess_monitor_evidence(project_id: str, citation_id: str,
                            data: monitor_verification.AssessmentRequest, request: Request,
                            db: Session = Depends(get_db)):
    require_project(db, project_id)
    actor = getattr(request.state, 'access_user_id', None) or 'legacy'
    return monitor_verification.assess(db, project_id, citation_id, data, actor)


@app.get('/api/projects/{project_id}/monitoring/promotion-proposals')
def list_monitor_graph_proposals(project_id: str, limit: int = 30,
                                 db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_verification.list_proposals(db, project_id, limit=limit)


@app.post('/api/projects/{project_id}/monitoring/evidence/{citation_id}/promotion-proposals', status_code=201)
def propose_monitor_graph_promotion(project_id: str, citation_id: str,
                                    data: monitor_verification.PromotionRequest, request: Request,
                                    db: Session = Depends(get_db)):
    require_project(db, project_id)
    actor = getattr(request.state, 'access_user_id', None) or 'legacy'
    return monitor_verification.propose(db, project_id, citation_id, data, actor)


@app.post('/api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/decision')
def decide_monitor_graph_promotion(project_id: str, proposal_id: str,
                                   data: monitor_verification.DecisionRequest, request: Request,
                                   db: Session = Depends(get_db)):
    require_project(db, project_id)
    actor = getattr(request.state, 'access_user_id', None) or 'legacy'
    return monitor_verification.decide(db, project_id, proposal_id, data, actor)


# v0.31.7 — explicit approved-evidence graph reference execution.
# Import before Alembic/metadata testing discovers the new execution table.
from app import monitor_graph_execution

@app.get('/api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/preview')
def preview_monitor_graph_execution(project_id: str, proposal_id: str,
                                    db: Session = Depends(get_db)):
    require_project(db, project_id)
    return monitor_graph_execution.preview(db, project_id, proposal_id)


@app.post('/api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/execute')
def execute_monitor_graph_promotion(project_id: str, proposal_id: str,
                                   data: monitor_graph_execution.ExecuteRequest,
                                   request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    actor = getattr(request.state, 'access_user_id', None) or 'legacy'
    return monitor_graph_execution.execute(db, project_id, proposal_id, data, actor)


@app.post('/api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}/undo')
def reverse_monitor_graph_promotion(project_id: str, proposal_id: str,
                                   data: monitor_graph_execution.UndoRequest,
                                   request: Request, db: Session = Depends(get_db)):
    require_project(db, project_id)
    actor = getattr(request.state, 'access_user_id', None) or 'legacy'
    return monitor_graph_execution.undo(db, project_id, proposal_id, data, actor)


@app.delete('/api/projects/{project_id}/monitors/{monitor_id}')
def delete_monitor(project_id: str, monitor_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    m = monitoring.get_monitor(db, project_id, monitor_id)
    if m.status == 'running':
        raise HTTPException(409, 'Cannot remove a monitor during a provider check')
    # In SQLite as well as PostgreSQL, remove children before parent.
    db.execute(delete(MonitorNotification).where(MonitorNotification.monitor_id == monitor_id))
    db.execute(delete(MonitorCheck).where(MonitorCheck.monitor_id == monitor_id))
    db.delete(m)
    db.add(AuditEvent(operation='monitor_deleted', project_id=project_id, details=m.kind))
    db.commit()
    return {'deleted': True}


@app.get('/api/projects/{project_id}/background-jobs')
def background_jobs(project_id: str, db: Session = Depends(get_db)):
    require_project(db, project_id)
    rows = db.scalars(select(BackgroundJob).where(BackgroundJob.project_id == project_id)
                      .order_by(BackgroundJob.created_at.desc()).limit(50)).all()
    return [job_queue.as_dict(row) for row in rows]


@app.get('/api/system/background')
def background_status(db: Session = Depends(get_db)):
    """Non-secret operations status; never returns provider inputs or credentials."""
    return {'mode': 'external' if job_queue.external_mode() else 'embedded',
            'services': job_queue.service_status(db) if job_queue.external_mode() else {},
            'monitoringEnabled': os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1'}
