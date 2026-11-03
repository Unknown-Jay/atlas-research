from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.database import Base, get_db


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with session() as db:
            yield db
    app.dependency_overrides[get_db] = override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


def make_graph(version=1):
    return {"title": "Corpus network", "isDemo": False, "version": version,
            "nodes": [{"id": "n1", "label": "example.org", "type": "Domain", "x": 20, "y": -40},
                      {"id": "n2", "label": "ns1.example.org", "type": "Domain", "x": 100, "y": 20,
                       "citation": "RDAP response"}],
            "edges": [{"id": "e1", "source": "n1", "target": "n2", "label": "RDAP nameserver",
                       "confidence": "Documented", "citation": "RDAP nameserver record",
                       "provider": "RDAP", "url": "https://rdap.example.org/domain/example.org",
                       "observedAt": "2026-11-02T10:00:00Z"}],
            "history": [{"provider": "RDAP", "subject": "example.org", "count": 1,
                         "at": "2026-11-02T10:00:00Z"}]}


def test_project_persistence_and_versions(client):
    assert client.get("/api/health").json()["status"] == "ok"
    created = client.post("/api/projects", json={"title": "Test"})
    assert created.status_code == 201
    pid = created.json()["id"]
    assert created.json()["nodes"] == []
    saved = client.put(f"/api/projects/{pid}", json=make_graph())
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] == 2
    from_db = client.get(f"/api/projects/{pid}").json()
    assert from_db["title"] == "Corpus network"
    assert from_db["nodes"][1]["citation"] == "RDAP response"
    assert from_db["edges"][0]["provider"] == "RDAP"
    assert from_db["history"][0]["count"] == 1
    assert len(client.get("/api/projects").json()) == 1
    changed = make_graph(version=2)
    changed["nodes"][0]["label"] = "news.example.org"
    assert client.put(f"/api/projects/{pid}", json=changed).status_code == 200
    assert client.get(f"/api/projects/{pid}").json()["nodes"][0]["label"] == "news.example.org"
    assert client.put(f"/api/projects/{pid}", json=make_graph()).status_code == 409
    assert client.get(f"/api/projects/{pid}").json()["version"] == 3


def test_graph_validation(client):
    pid = client.post("/api/projects", json={}).json()["id"]
    bad = make_graph()
    bad["edges"][0]["target"] = "missing"
    assert client.put(f"/api/projects/{pid}", json=bad).status_code == 422
    bad = make_graph()
    bad["nodes"].append(bad["nodes"][0])
    assert client.put(f"/api/projects/{pid}", json=bad).status_code == 422
    bad = make_graph()
    bad["nodes"][0]["type"] = "Unknown"
    assert client.put(f"/api/projects/{pid}", json=bad).status_code == 422
    assert client.get(f"/api/projects/{pid}").json()["nodes"] == []


def test_import_phase2_json(client):
    import json
    source = Path(__file__).resolve().parent / "fixtures" / "phase2_graph.json"
    graph = json.loads(source.read_text())
    # Importing a real prior-format JSON file retains all core source metadata.
    pid = client.post("/api/projects", json={}).json()["id"]
    graph["version"] = 1
    result = client.put(f"/api/projects/{pid}", json=graph)
    assert result.status_code == 200, result.text
    loaded = client.get(f"/api/projects/{pid}").json()
    assert len(loaded["nodes"]) == len(graph["nodes"])
    assert len(loaded["edges"]) == len(graph["edges"])
    assert any(e["provider"] for e in loaded["edges"])


def test_static_frontend(client):
    response = client.get("/")
    assert response.status_code == 200
    assert 'serverProjects' in response.text
    assert 'v0.11' in response.text
    assert 'AI assistant' in response.text
    assert 'Evidence review' in response.text
