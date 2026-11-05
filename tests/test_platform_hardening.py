"""v0.21: build determinism, source separation, diagnostics, synthetic performance."""
import hashlib
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.version import VERSION
from make_frontend import render
from scripts.benchmark_graph import run

ROOT = Path(__file__).resolve().parents[1]


def test_frontend_is_built_from_maintained_sources():
    assert (ROOT / 'app/static/index.html').read_text() == render()
    assert 'frontend_phase18_monitoring_patch.py' in (ROOT / 'make_frontend.py').read_text()
    assert 'runpy.run_path(' not in (ROOT / 'make_frontend.py').read_text()
    assert '__ATLAS_STYLES__' in (ROOT / 'frontend/src/shell.html').read_text()
    assert 'v' + VERSION in render()


def test_build_diagnostics_are_versioned_and_have_source_digest(monkeypatch):
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    with TestClient(app) as client:
        info = client.get('/api/system/build')
        assert info.status_code == 200
        assert info.json()['version'] == VERSION
        data = (ROOT / 'app/static/index.html').read_bytes()
        assert info.json()['frontendSha256'] == hashlib.sha256(data).hexdigest()
        assert info.json()['monitoringEnabled'] is False
        assert client.get('/api/health').json()['version'] == VERSION


def test_diagnostics_require_token_when_configured(monkeypatch):
    monkeypatch.setenv('ATLAS_API_TOKEN', 'test-v021-build-diagnostic-token-12345')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    with TestClient(app) as client:
        assert client.get('/api/system/build').status_code == 401
        assert client.get('/api/system/build', headers={
            'Authorization':'Bearer test-v021-build-diagnostic-token-12345'}).status_code == 200


def test_readiness_fails_if_opted_in_scheduler_is_gone(monkeypatch):
    from app.database import get_db
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    engine = create_engine('sqlite:///:memory:')
    def override():
        with Session(engine) as session: yield session
    app.dependency_overrides[get_db] = override
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    try:
        with TestClient(app) as client:
            monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '1')
            assert client.get('/api/ready').status_code == 503
            monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
            assert client.get('/api/ready').status_code == 200
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_synthetic_benchmark_does_not_touch_real_database():
    result = run(40, 90, 21)
    assert result['nodes'] == 40 and result['edges'] == 90
    assert result['dataset'].startswith('synthetic')
    assert all(0 <= milliseconds < 10000 for milliseconds in result['timingsMs'].values())
