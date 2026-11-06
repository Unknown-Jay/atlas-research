"""v0.29.3 local checkpoint chain, saved-record integrity, and project-scoped audit."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.evidence_provenance import record_digest
from app.main import app
from app.models import EvidenceCheckpoint, Node
from make_frontend import render

TOKEN = 'atlas-provenance-test-token-123456789abcdef'


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    engine = create_engine(f'sqlite:///{tmp_path / "provenance.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    def dependency():
        with Session() as db:
            yield db
    app.dependency_overrides[get_db] = dependency
    try:
        with TestClient(app) as client:
            yield client, Session
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _setup(client, title='Checkpoint test'):
    h = {'Authorization': f'Bearer {TOKEN}'}
    created = client.post('/api/projects', headers=h, json={'title': title}).json()
    pid = created['id']
    response = client.put(f'/api/projects/{pid}', headers=h, json={
        'title': title, 'version': 1, 'nodes': [
            {'id': 'n1', 'type': 'Domain', 'label': 'test.example',
             'url': 'https://private.test/document'},
            {'id': 'n2', 'type': 'IP Address', 'label': '8.8.8.8'},
        ], 'edges': [
            {'id': 'e1', 'source': 'n1', 'target': 'n2', 'label': 'resolves to',
             'citation': 'DNS result', 'provider': 'Google DNS',
             'observedAt': '2026-11-06'},
        ], 'history': []})
    assert response.status_code == 200, response.text
    return pid, h


def _get(client, pid, headers):
    return client.get(f'/api/projects/{pid}/provenance', headers=headers)


def _seal(client, pid, headers, version=2, note='Reviewed for export'):
    return client.post(f'/api/projects/{pid}/provenance/checkpoints', headers=headers,
                       json={'projectVersion': version, 'note': note})


def test_checkpoint_creation_chain_and_read_only_verification(case):
    c, Session = case
    pid, h = _setup(c)
    first = _get(c, pid, h).json()
    assert first['recordCount'] == 3
    assert first['counts']['node'] == 2 and first['counts']['edge'] == 1
    assert first['checkpoints'] == []
    assert all(len(r['sha256']) == 64 for r in first['records'])
    audit_before = c.get('/api/audit', headers=h).json()
    assert _get(c, pid, h).json() == first
    assert c.get('/api/audit', headers=h).json() == audit_before
    created = _seal(c, pid, h)
    assert created.status_code == 201, created.text
    sealed = created.json()['provenance']
    assert sealed['sha256'] == first['sha256']
    assert sealed['checkpoints'][0]['status'] == 'matches_current'
    assert sealed['checkpoints'][0]['chainValid'] is True
    assert sealed['audit'][0]['operation'] == 'evidence_checkpoint'
    assert 'test.example' not in repr(sealed['audit'])
    assert 'private.test' not in repr(sealed['audit'])
    second = _seal(c, pid, h, note='Second checkpoint')
    assert second.status_code == 201
    chain = second.json()['provenance']['checkpoints']
    assert chain[0]['previousHash'] == chain[1]['chainSha256']
    assert all(item['chainValid'] for item in chain)
    with Session() as db:
        assert db.scalar(select(EvidenceCheckpoint).where(EvidenceCheckpoint.project_id == pid))


def test_record_change_detected_even_when_graph_version_unchanged(case):
    c, Session = case
    pid, h = _setup(c)
    assert _seal(c, pid, h).status_code == 201
    before = _get(c, pid, h).json()
    # Case-source writes are intentionally not a graph-version change.
    source = c.post(f'/api/projects/{pid}/sources', headers=h, json={
        'title': 'Additional archive', 'citation': 'Record B',
        'entityIds': ['n1'], 'url': 'https://archive.test/record'})
    assert source.status_code == 201, source.text
    after = _get(c, pid, h).json()
    assert after['projectVersion'] == before['projectVersion']
    assert after['sha256'] != before['sha256']
    assert after['checkpoints'][0]['status'] == 'different_content'
    assert after['chainValid'] is True
    assert after['recordCount'] == before['recordCount'] + 1
    assert _seal(c, pid, h).status_code == 201
    verified = _get(c, pid, h).json()
    assert verified['checkpoints'][0]['status'] == 'matches_current'
    assert verified['checkpoints'][1]['status'] == 'different_content'


def test_version_conflict_auth_and_cross_project_isolation(case):
    c, Session = case
    p1, h = _setup(c, 'Project One')
    p2, _ = _setup(c, 'Project Two')
    assert c.get(f'/api/projects/{p1}/provenance').status_code == 401
    assert c.post(f'/api/projects/{p1}/provenance/checkpoints',
                  json={'projectVersion': 2}).status_code == 401
    assert _seal(c, p1, h, version=1).status_code == 409
    assert _seal(c, p1, h).status_code == 201
    other = _get(c, p2, h).json()
    assert other['checkpoints'] == []
    assert all(a['operation'] != 'evidence_checkpoint' for a in other['audit'])
    assert c.get('/api/projects/invalid/provenance', headers=h).status_code == 404
    assert c.post(f'/api/projects/{p2}/provenance/checkpoints', headers=h,
                  json={'projectVersion': 2, 'note': 'x' * 241}).status_code == 422


def test_digest_changes_on_record_edit_and_detects_chain_mutation(case):
    c, Session = case
    pid, h = _setup(c)
    _seal(c, pid, h)
    with Session() as db:
        node = db.get(Node, (pid, 'n1'))
        original = record_digest('node', node)
        node.description = 'Modified by direct database edit'
        assert record_digest('node', node) != original
        db.commit()
    state = _get(c, pid, h).json()
    assert state['checkpoints'][0]['status'] == 'different_content'
    # Direct database mutation of checkpoint metadata is detected by chain replay.
    with Session() as db:
        cp = db.scalars(select(EvidenceCheckpoint).where(
            EvidenceCheckpoint.project_id == pid)).first()
        cp.note = 'Changed without recomputing chain hash'
        db.commit()
    broken = _get(c, pid, h).json()
    assert broken['chainValid'] is False
    assert broken['checkpoints'][0]['status'] == 'chain_broken'


def test_export_integrity_digests_are_scoped_and_raw(case):
    c, Session = case
    pid, h = _setup(c)
    c.post(f'/api/projects/{pid}/sources', headers=h, json={
        'title': 'Sensitive source', 'entityIds': ['n1'],
        'url': 'https://confidential.test/secret'})
    c.post(f'/api/projects/{pid}/sources', headers=h, json={
        'title': 'Out-of-scope', 'entityIds': ['n2'],
        'url': 'https://out-of-scope.test/secret'})
    payload = {'format': 'json', 'projectVersion': 2,
               'selectedEntityIds': ['n1'], 'redactSourceUrls': True}
    result = c.post(f'/api/projects/{pid}/reports/structured', headers=h,
                    json=payload)
    assert result.status_code == 200, result.text
    report = json.loads(result.json()['content'])
    assert report['integrity']['scope'] == 'included saved records only'
    assert len(report['entities']) == 1 and report['relationships'] == []
    assert len(report['sources']) == 1
    assert report['sources'][0]['url'] == ''
    assert 'out-of-scope' not in result.json()['content']
    assert all(len(row['recordSha256']) == 64 for group in
               ('entities','sources') for row in report[group])
    md = c.post(f'/api/projects/{pid}/reports/structured', headers=h,
                json={**payload, 'format':'markdown'}).json()['content']
    assert 'Evidence integrity (saved-record SHA-256)' in md
    assert 'Saved-record SHA-256' in md
    assert 'https://confidential.test/secret' not in md


def test_deleting_investigation_deletes_private_checkpoint_annotations(case):
    c, Session = case
    pid, h = _setup(c, 'Disposal case')
    response = _seal(c, pid, h, note='Potentially private reviewer annotation')
    assert response.status_code == 201
    deleted = c.request('DELETE', f'/api/projects/{pid}', headers=h,
                        json={'title': 'Disposal case', 'projectVersion': 2})
    assert deleted.status_code == 200, deleted.text
    with Session() as db:
        assert db.scalars(select(EvidenceCheckpoint).where(
            EvidenceCheckpoint.project_id == pid)).all() == []
    assert _get(c, pid, h).status_code == 404


def test_frontend_integrity_and_migration_contract():
    root = Path(__file__).resolve().parents[1]
    assert (root / 'app/static/index.html').read_text() == render()
    assert 'Evidence provenance' in render()
    assert 'caseProvenance' in render()
    assert (root / 'alembic/versions/0008_evidence_checkpoints.py').is_file()
