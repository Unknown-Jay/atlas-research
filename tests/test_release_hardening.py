"""v0.30.0 operational safeguards (no network or real investigation DB)."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.security import api_body_limit


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("ATLAS_API_TOKEN", raising=False)
    monkeypatch.delenv("ATLAS_REQUIRE_TOKEN", raising=False)
    monkeypatch.setenv("ATLAS_MAX_API_BODY_BYTES", "65536")
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def get_test_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    try:
        with TestClient(app) as current:
            yield current
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_request_size_limit_rejects_declared_oversized_write_without_changing_db(client):
    response = client.post('/api/projects', content=b'x' * 65537,
                           headers={'Content-Type': 'application/json'})
    assert response.status_code == 413
    assert 'size limit' in response.json()['detail']
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert response.headers['Cache-Control'] == 'no-store'
    assert response.headers['Cross-Origin-Opener-Policy'] == 'same-origin'
    assert response.headers['Cross-Origin-Resource-Policy'] == 'same-origin'
    assert client.get('/api/projects').json() == []


def test_streamed_body_without_content_length_still_has_a_size_limit(client):
    def chunks():
        for _ in range(17):
            yield b'a' * 4096
    response = client.post('/api/projects', content=chunks(),
                           headers={'Content-Type': 'application/json'})
    assert response.status_code == 413, response.text
    assert client.get('/api/projects').json() == []


def test_bounded_streamed_write_is_replayed_to_fastapi(client):
    data = json.dumps({'title': 'Evidence review project'}).encode()
    response = client.post('/api/projects', content=iter([data[:9], data[9:]]),
                           headers={'Content-Type': 'application/json'})
    assert response.status_code == 201, response.text
    assert response.json()['title'] == 'Evidence review project'


def test_readiness_not_blocked_by_write_limit(client):
    response = client.get('/api/ready')
    assert response.status_code == 200
    assert response.json()['status'] == 'ready'


@pytest.mark.parametrize('value', ['a lot', '-1', '65535', '67108865', ''])
def test_invalid_payload_limit_fails_closed_on_startup(monkeypatch, value):
    monkeypatch.setenv('ATLAS_MAX_API_BODY_BYTES', value)
    with pytest.raises(RuntimeError, match='ATLAS_MAX_API_BODY_BYTES'):
        api_body_limit()
    with pytest.raises(RuntimeError, match='ATLAS_MAX_API_BODY_BYTES'):
        with TestClient(app):
            pass


def test_postgres_test_reads_current_alembic_head_instead_of_pinned_revision():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    root = Path(__file__).resolve().parents[1]
    head = ScriptDirectory.from_config(Config(str(root / 'alembic.ini'))).get_current_head()
    assert head is not None
    source = (root / 'tests/test_postgres_integration.py').read_text()
    assert 'get_current_head()' in source
    assert "== '0008'" not in source
