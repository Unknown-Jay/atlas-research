"""v0.33.2 full-checkout API smoke: case scoping and individual-editor gate."""
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import pytest

from app.database import Base, get_db
from app.main import app


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    engine = create_engine(f'sqlite:///{tmp_path / "digests-api.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    def get_session():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = get_session
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_digest_routes_project_scoped_and_read_only(api):
    a = api.post('/api/projects', json={'title': 'Case one'}).json()['id']
    b = api.post('/api/projects', json={'title': 'Case two'}).json()['id']
    policy = api.get(f'/api/projects/{a}/monitoring/digest/policy')
    assert policy.status_code == 200 and policy.json()['revision'] == 0
    preview = api.get(f'/api/projects/{a}/monitoring/digest/preview')
    assert preview.status_code == 200 and preview.json()['snapshot']['projectId'] == a
    assert preview.json()['snapshot']['selectedCount'] == 0
    listed = api.get(f'/api/projects/{b}/monitoring/digest/editions')
    assert listed.status_code == 200 and listed.json() == []
    assert api.get('/api/projects/missing/monitoring/digest/preview').status_code == 404
    assert api.get(f'/api/projects/{b}/monitoring/digest/editions/unknown/markdown').status_code == 404


def test_legacy_mode_rejects_policy_changes_and_issuance(api):
    a = api.post('/api/projects', json={'title': 'Case three'}).json()['id']
    result = api.put(f'/api/projects/{a}/monitoring/digest/policy', json={
        'expectedRevision': 0, 'minimumPriority': 'high',
        'includeReviewed': True, 'lookbackDays': 7, 'maxItems': 25})
    assert result.status_code == 403
    preview = api.get(f'/api/projects/{a}/monitoring/digest/preview').json()
    result = api.post(f'/api/projects/{a}/monitoring/digest/editions', json={
        'expectedPolicyRevision': 0, 'expectedDigestSha256': preview['snapshotSha256'],
        'idempotencyKey': 'test-key-0123456789'})
    assert result.status_code == 403
    assert api.get(f'/api/projects/{a}/monitoring/digest/editions').json() == []
