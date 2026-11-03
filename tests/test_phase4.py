"""Phase 4 security, observability, audit, and backup regression tests."""
import os
from pathlib import Path
import sqlite3
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.main import app
from app.database import Base, get_db
from app.security import auth_config
from scripts.backup_sqlite import backup_sqlite
from scripts.restore_sqlite import restore_sqlite

TOKEN = "this-is-a-demo-unit-test-token-123456"


@pytest.fixture
def secured_client(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_API_TOKEN", TOKEN)
    monkeypatch.setenv("ATLAS_REQUIRE_TOKEN", "1")
    engine = create_engine(f"sqlite:///{tmp_path / 'secure.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    local = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with local() as db:
            yield db

    app.dependency_overrides[get_db] = override
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    engine.dispose()


def test_requires_token_for_private_api(secured_client):
    c = secured_client
    for path in ["/api/projects", "/api/audit", "/api/metrics"]:
        assert c.get(path).status_code == 401
        assert c.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/ready").status_code == 200
    assert c.get("/api/projects", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200


def test_changes_preserve_audit_and_source_data(secured_client):
    c = secured_client
    headers = {"Authorization": f"Bearer {TOKEN}"}
    r = c.post("/api/projects", json={"title": "Investigation"}, headers=headers)
    assert r.status_code == 201
    pid = r.json()["id"]
    graph = {"title": "OSINT Research", "isDemo": False, "version": 1,
             "nodes": [{"id": "a", "type": "Domain", "label": "example.org", "citation": "Test document"}],
             "edges": [], "history": []}
    r = c.put(f"/api/projects/{pid}", json=graph, headers=headers)
    assert r.status_code == 200
    got = c.get(f"/api/projects/{pid}", headers=headers).json()
    assert got["nodes"][0]["citation"] == "Test document"
    audit = c.get("/api/audit", headers=headers).json()
    assert [row["operation"] for row in audit] == ["project_saved", "project_created"]
    assert "example.org" not in repr(audit)


def test_request_protection_and_metrics(secured_client):
    c = secured_client
    headers = {"Authorization": f"Bearer {TOKEN}", "Origin": "https://not-this-website.invalid"}
    assert c.post("/api/projects", json={}, headers=headers).status_code == 403
    good = c.post("/api/projects", json={}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert good.status_code == 201
    assert good.headers["x-frame-options"] == "DENY"
    assert good.headers["x-content-type-options"] == "nosniff"
    assert len(good.headers["x-request-id"]) == 32
    metrics = c.get("/api/metrics", headers={"Authorization": f"Bearer {TOKEN}"})
    assert metrics.status_code == 200
    assert "atlas_http_requests_total" in metrics.text
    assert "not-this-website.invalid" not in metrics.text


def test_fails_closed_when_token_missing_or_short(monkeypatch):
    monkeypatch.setenv("ATLAS_REQUIRE_TOKEN", "1")
    monkeypatch.delenv("ATLAS_API_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="ATLAS_API_TOKEN"):
        auth_config()
    monkeypatch.setenv("ATLAS_API_TOKEN", "short")
    with pytest.raises(RuntimeError):
        auth_config()


def test_sqlite_backup_restore_roundtrip(tmp_path):
    origin = tmp_path / "atlas.db"
    with sqlite3.connect(origin) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE sample(value TEXT NOT NULL)")
        db.execute("INSERT INTO sample VALUES ('preserved research')")
        db.commit()
    out, sha = backup_sqlite(origin, tmp_path / "private-backups")
    assert len(sha) == 64
    assert out.stat().st_size > 0
    assert out.stat().st_mode & 0o077 == 0
    restored = tmp_path / "restored.db"
    restore_sqlite(out, restored, overwrite=False)
    with sqlite3.connect(restored) as db:
        assert db.execute("SELECT value FROM sample").fetchone()[0] == "preserved research"
    with pytest.raises(FileExistsError):
        restore_sqlite(out, restored, overwrite=False)
