"""v0.31.7 — explicit, idempotent, provenance-backed and reversible graph references."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import AuditEvent, CaseSource, Edge, Node, Project
from app.monitor_evidence import MonitorEvidenceCitation
from app.monitor_verification import MonitorEvidenceVerification, MonitorGraphPromotionProposal
from app import monitor_graph_execution as execution


def _now():
    return datetime.now(timezone.utc)


@pytest.fixture
def ctx(tmp_path):
    engine = create_engine(f'sqlite:///{tmp_path / "graph-execution.db"}')
    Base.metadata.create_all(engine)
    project_id = 'case-A'
    with Session(engine) as db:
        db.add_all([
            Project(id=project_id, title='A', is_demo=False, version=1),
            Project(id='case-B', title='B', is_demo=False, version=1),
        ])
        db.flush()
        db.add(Node(project_id=project_id, id='domain', ordinal=0, type='Domain',
                    label='example.org', x=1.0, y=5.0, description='',
                    citation='', url='', external_id=''))
        snapshot = {'sourceUrl': 'https://dns.google/resolve?name=example.org',
                    'checkedAt': '2026-11-07T12:00:00+00:00',
                    'alertTitle': 'DNS records changed', 'change': {'added': ['192.0.2.1']}}
        payload = json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), default=str).encode('utf-8')
        digest = hashlib.sha256(payload).hexdigest()
        db.add(MonitorEvidenceCitation(id='citation-1', project_id=project_id,
            notification_id='n1', monitor_id='m1', check_id='c1', review_event_id='r1',
            review_revision=1, captured_by='analyst-1', analyst_note='Unconfirmed observation',
            snapshot=snapshot, snapshot_sha256=digest, created_at=_now()))
        db.add(MonitorEvidenceVerification(id='verify-1', project_id=project_id,
            citation_id='citation-1', revision=1, assessment='corroborated',
            independent_source_url='https://example.net/dns-report',
            note='A separately operated resolver reports the same change.',
            citation_sha256=digest, assessed_by='analyst-1', created_at=_now()))
        db.add(MonitorGraphPromotionProposal(id='proposal-1', project_id=project_id,
            citation_id='citation-1', verification_id='verify-1', target_entity_id='domain',
            proposed_assertion='A DNS response indicated a new address for this domain.',
            status='approved', requested_by='analyst-1', reviewed_by='analyst-2',
            review_note='Separate reviewer accepts this as a cited source record.',
            created_at=_now(), reviewed_at=_now()))
        db.commit()
    try:
        yield engine, project_id, 'proposal-1'
    finally:
        engine.dispose()


def _counts(db, pid):
    return (db.scalar(select(func.count()).select_from(Node).where(Node.project_id == pid)),
            db.scalar(select(func.count()).select_from(Edge).where(Edge.project_id == pid)))


def _run(db, pid, proposal, version=1, actor='analyst-3'):
    return execution.execute(db, pid, proposal,
        execution.ExecuteRequest(expectedProjectVersion=version, confirmed=True), actor)


def _revert(db, pid, proposal, version=2, actor='analyst-4'):
    return execution.undo(db, pid, proposal,
        execution.UndoRequest(expectedProjectVersion=version, confirmed=True,
                              reason='Source validity has been reevaluated by the analyst.'), actor)


def test_preview_is_read_only_and_execution_is_provenance_backed(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        view = execution.preview(db, pid, proposal)
        assert view['eligible'] and view['graphWritePerformed'] is False
        assert view['projectVersion'] == 1 and view['referenceEdge']['confidence'] == 'Unverified'
        assert view['evidenceNode']['type'] == 'Document'
        assert _counts(db, pid) == (1, 0)
        assert db.get(Project, pid).version == 1
        event = _run(db, pid, proposal)
        assert event['status'] == 'executed' and event['graphVersionAfter'] == 2
        assert _counts(db, pid) == (2, 1)
        new = db.get(Node, (pid, event['evidenceNodeId']))
        edge = db.get(Edge, (pid, event['referenceEdgeId']))
        assert new.type == 'Document'
        assert 'verification verify-1' in new.citation
        assert new.url == 'https://dns.google/resolve?name=example.org'
        assert 'independently established graph fact' in new.description
        assert edge.source == 'domain' and edge.target == new.id
        assert edge.confidence == 'Unverified' and edge.provider == 'atlas-monitoring'
        assert db.get(Project, pid).version == 2
        assert [r.operation for r in db.scalars(select(AuditEvent).where(
            AuditEvent.operation == 'monitor_graph_executed')).all()] == ['monitor_graph_executed']
        # Retry must return the same journal without a second graph write.
        again = _run(db, pid, proposal, version=1)
        assert again['id'] == event['id']
        assert _counts(db, pid) == (2, 1) and db.get(Project, pid).version == 2
        assert execution.preview(db, pid, proposal)['execution']['id'] == event['id']


def test_execution_requires_actor_approval_target_and_current_graph_version(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal, actor='legacy')
        assert error.value.status_code == 403
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal, version=2)
        assert error.value.status_code == 409
        row = db.get(MonitorGraphPromotionProposal, proposal)
        row.status = 'proposed'; db.commit()
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal)
        assert error.value.status_code == 409
        row.status = 'approved';row.target_entity_id = 'not-in-graph';db.commit()
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal)
        assert error.value.status_code == 409
        assert _counts(db, pid) == (1, 0)
        assert db.get(Project, pid).version == 1


def test_execution_refuses_stale_and_tampered_citation(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        cited = db.get(MonitorEvidenceCitation, 'citation-1')
        cited.snapshot['sourceUrl'] = 'https://invalid.example/'
        # JSON in-place mutation isn't automatically tracked; replace a copy.
        cited.snapshot = {**cited.snapshot, 'sourceUrl': 'https://invalid.example/new'}
        db.commit()
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal)
        assert error.value.status_code == 409
    # Separate case: later re-assessment blocks old approval.
    with Session(engine) as db:
        original = {'sourceUrl': 'https://dns.google/resolve?name=example.org',
                    'checkedAt': '2026-11-07T12:00:00+00:00',
                    'alertTitle': 'DNS records changed', 'change': {'added': ['192.0.2.1']}}
        db.get(MonitorEvidenceCitation, 'citation-1').snapshot = original
        db.add(MonitorEvidenceVerification(id='verify-2', project_id=pid,
            citation_id='citation-1', revision=2, assessment='disputed',
            independent_source_url='', note='Later analyst conclusion disagrees with the first record.',
            citation_sha256=db.get(MonitorEvidenceCitation, 'citation-1').snapshot_sha256,
            assessed_by='analyst-2', created_at=_now()))
        db.commit()
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal)
        assert error.value.status_code == 409
        assert _counts(db, pid) == (1, 0)


def test_safe_reversal_and_repeat_block(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        event = _run(db, pid, proposal)
        reversed_event = _revert(db, pid, proposal)
        assert reversed_event['status'] == 'undone'
        assert reversed_event['undoGraphVersion'] == 3
        assert _counts(db, pid) == (1, 0)
        assert db.get(Project, pid).version == 3
        assert db.get(execution.MonitorGraphExecution, event['id']).status == 'undone'
        assert db.scalar(select(AuditEvent).where(AuditEvent.operation == 'monitor_graph_reversed'))
        with pytest.raises(HTTPException) as error:
            _run(db, pid, proposal)
        assert error.value.status_code == 409
        with pytest.raises(HTTPException) as error:
            _revert(db, pid, proposal, version=3)
        assert error.value.status_code == 409


def test_reversal_refuses_newer_graph_version_and_links(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        event = _run(db, pid, proposal)
        db.get(Project, pid).version = 3; db.commit()
        with pytest.raises(HTTPException) as error:
            _revert(db, pid, proposal, version=3)
        assert error.value.status_code == 409
        db.get(Project, pid).version = 2; db.commit()
        db.add(CaseSource(id='source-1', project_id=pid, title='Later source',
                          url='', citation='', notes='', entity_ids=[event['evidenceNodeId']],
                          observed_at='', created_at=_now()))
        db.commit()
        with pytest.raises(HTTPException) as error:
            _revert(db, pid, proposal)
        assert error.value.status_code == 409
        assert _counts(db, pid) == (2, 1)


def test_reversal_refuses_modified_generated_artifacts(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        event = _run(db, pid, proposal)
        node = db.get(Node, (pid, event['evidenceNodeId']))
        node.description += '\nEdited after promotion.'
        db.commit()
        with pytest.raises(HTTPException) as error:
            _revert(db, pid, proposal)
        assert error.value.status_code == 409
        assert _counts(db, pid) == (2, 1)


def test_no_cross_investigation_execution(ctx):
    engine, pid, proposal = ctx
    with Session(engine) as db:
        with pytest.raises(HTTPException) as error:
            _run(db, 'case-B', proposal)
        assert error.value.status_code == 404
        assert db.get(Project, 'case-B').version == 1


def test_migration_0022(tmp_path):
    root = Path(__file__).resolve().parents[1]
    database = tmp_path / 'graph-migration.sqlite'
    env = {**os.environ, 'DATABASE_URL':f'sqlite:///{database}', 'ATLAS_MONITORING_ENABLED':'0'}
    run = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', '0022'],
                         cwd=root, env=env, capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stderr
    engine = create_engine(f'sqlite:///{database}')
    with engine.connect() as connection:
        assert 'monitor_graph_executions' in inspect(connection).get_table_names()
        assert 'uq_monitor_graph_execution_proposal' in {
            c['name'] for c in inspect(connection).get_unique_constraints('monitor_graph_executions')}
    engine.dispose()


def test_routes_registered_and_scoped():
    from app.main import app
    paths = {route.path for route in app.routes if hasattr(route, 'path')}
    for suffix in ('/preview', '/execute', '/undo'):
        assert ('/api/projects/{project_id}/monitoring/promotion-proposals/{proposal_id}'
                + suffix) in paths
