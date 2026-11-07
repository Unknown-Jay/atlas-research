"""v0.31.6 — immutable assessments, provenance checks and graph approval gates."""
import os
import subprocess
import sys

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import monitoring, monitor_verification
from app.database import Base, get_db
from app.main import app
from app.models import MonitorCheck, MonitorNotification, ResearchMonitor
from app.monitor_evidence import MonitorEvidenceCitation


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    engine = create_engine(f'sqlite:///{tmp_path / "verification.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(monitoring, 'SessionLocal', factory)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            pid = client.post('/api/projects', json={'title': 'Primary Case'}).json()['id']
            other = client.post('/api/projects', json={'title': 'Other Case'}).json()['id']
            with factory() as db:
                db.add(ResearchMonitor(id='v-mon', project_id=pid, entity_id='domain',
                    subject_label='example.org', kind='dns-a', interval_minutes=60,
                    enabled=True, status='idle', created_at=monitoring.now()))
                db.add(MonitorCheck(id='v-check', project_id=pid, monitor_id='v-mon',
                    status='changed', checked_at=monitoring.now(), baseline=False,
                    change={'removed': ['1.1.1.1'], 'added': ['2.2.2.2']},
                    source_url='https://dns.google/resolve?name=example.org&type=A', error=''))
                db.add(MonitorNotification(id='v-notice', project_id=pid, monitor_id='v-mon',
                    check_id='v-check', title='DNS change', priority='high', read=False,
                    created_at=monitoring.now()))
                db.commit()
            review = client.post(f'/api/projects/{pid}/monitor-notifications/v-notice/review',
                json={'reviewed': True, 'expectedReviewed': False, 'expectedRevision': 0,
                      'note': 'Source-reported DNS change requires an independent check.'})
            assert review.status_code == 200, review.text
            response = client.post(f'/api/projects/{pid}/monitor-notifications/v-notice/evidence',
                json={'expectedRevision': 1,
                      'analystNote': 'Only the resolver output is known; independent checks pending.'})
            assert response.status_code == 201, response.text
            yield client, factory, pid, other, response.json()['id']
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_assessment_requires_independent_reference_and_revision(case):
    client, factory, pid, other, cid = case
    url = f'/api/projects/{pid}/monitoring/evidence/{cid}/verifications'
    data = {'expectedRevision': 0, 'assessment': 'corroborated',
            'independentSourceUrl': 'https://dns.google/different-path',
            'note': 'A second source is claimed but it is the original provider.'}
    assert client.post(url, json=data).status_code == 422
    data['independentSourceUrl'] = 'https://example.net/public/dns-record'
    saved = client.post(url, json=data)
    assert saved.status_code == 201, saved.text
    assert saved.json()['revision'] == 1
    assert client.post(url, json=data).status_code == 409
    assert client.get(url).json()[0]['assessment'] == 'corroborated'
    assert client.get(f'/api/projects/{other}/monitoring/evidence/{cid}/verifications').status_code == 404
    with factory() as db:
        original = db.get(MonitorEvidenceCitation, cid)
        assert db.scalar(select(monitor_verification.MonitorEvidenceVerification)).citation_sha256 == original.snapshot_sha256
        original.snapshot_sha256 = '0'*64
        db.commit()
    assert client.post(url, json={**data, 'expectedRevision': 1}).status_code == 409


def test_proposal_requires_current_corroboration_and_distinct_reviewer(case):
    client, factory, pid, other, cid = case
    base = f'/api/projects/{pid}/monitoring/evidence/{cid}'
    proposal_data = {'verificationId': 'not-found', 'targetEntityId': 'domain',
        'proposedAssertion': 'The observed records may support a domain relationship.'}
    assert client.post(base+'/promotion-proposals', json=proposal_data).status_code == 409
    assessed = client.post(base+'/verifications', json={'expectedRevision': 0,
        'assessment': 'corroborated', 'independentSourceUrl': 'https://example.net/lookup',
        'note': 'This separate public record appears consistent with the original observation.'})
    assert assessed.status_code == 201, assessed.text
    proposal_data['verificationId'] = assessed.json()['id']
    proposal = client.post(base+'/promotion-proposals', json=proposal_data)
    assert proposal.status_code == 201, proposal.text
    assert proposal.json()['graphWritePerformed'] is False
    assert client.post(base+'/promotion-proposals', json=proposal_data).status_code == 409
    assert client.get(f'/api/projects/{other}/monitoring/promotion-proposals').json() == []
    decision_url = f'/api/projects/{pid}/monitoring/promotion-proposals/{proposal.json()["id"]}/decision'
    data = {'decision': 'approved', 'note': 'Independent reviewer approves a manual, later graph action.'}
    assert client.post(decision_url, json=data).status_code == 403  # legacy actor cannot self-approve
    with factory() as db:
        decided = monitor_verification.decide(db, pid, proposal.json()['id'],
            monitor_verification.DecisionRequest(**data), actor='independent-analyst')
        assert decided['status'] == 'approved' and decided['graphWritePerformed'] is False
        assert db.get(monitor_verification.MonitorGraphPromotionProposal, proposal.json()['id']).reviewed_by == 'independent-analyst'
    assert client.post(decision_url, json=data).status_code == 409


def test_reassessment_blocks_stale_proposal_approval(case):
    client, factory, pid, _, cid = case
    base = f'/api/projects/{pid}/monitoring/evidence/{cid}'
    first = client.post(base+'/verifications', json={'expectedRevision': 0,
        'assessment': 'corroborated', 'independentSourceUrl': 'https://example.net/a',
        'note': 'Independent source appears to corroborate the observation.'})
    assert first.status_code == 201, first.text
    candidate = client.post(base+'/promotion-proposals', json={
        'verificationId': first.json()['id'], 'targetEntityId': 'domain',
        'proposedAssertion': 'Observed domain value may qualify as graph evidence.'})
    assert candidate.status_code == 201, candidate.text
    new = client.post(base+'/verifications', json={'expectedRevision': 1,
        'assessment': 'disputed', 'note': 'The independent source does not establish the original claim.'})
    assert new.status_code == 201, new.text
    with factory() as db:
        with pytest.raises(HTTPException) as err:
            monitor_verification.decide(db, pid, candidate.json()['id'],
                monitor_verification.DecisionRequest(decision='approved',
                  note='This proposal cannot proceed after a conflicting reassessment.'),
                actor='independent-analyst')
        assert err.value.status_code == 409


def test_migration_0021(tmp_path):
    root = __import__('pathlib').Path(__file__).resolve().parents[1]
    database = tmp_path/'verify-migration.sqlite'
    env = {**os.environ, 'DATABASE_URL': f'sqlite:///{database}',
           'ATLAS_MONITORING_ENABLED': '0'}
    run = subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', '0021'],
        cwd=root, env=env, capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stderr
    engine = create_engine(f'sqlite:///{database}')
    with engine.connect() as con:
        from sqlalchemy import inspect
        names = set(inspect(con).get_table_names())
        assert {'monitor_evidence_citations', 'monitor_evidence_verifications',
                'monitor_graph_promotion_proposals'} <= names
    engine.dispose()
