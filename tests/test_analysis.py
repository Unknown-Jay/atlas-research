"""Phase 5 pilot: metadata-based research checks and authenticated report API."""
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base, get_db
from app.main import app

TOKEN = "long-test-access-token-not-a-placeholder-987"


def test_evidence_review_and_read_only(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_REQUIRE_TOKEN", "1")
    monkeypatch.setenv("ATLAS_API_TOKEN", TOKEN)
    engine = create_engine(f"sqlite:///{tmp_path / 'analysis.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def session_override():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = session_override
    try:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {TOKEN}"}
            created = client.post("/api/projects", headers=headers, json={"title": "Evidence audit"})
            assert created.status_code == 201
            pid = created.json()["id"]
            graph = {
                "version": 1, "title": "Evidence audit", "nodes": [
                    {"id": "n1", "label": "example.org", "type": "Domain"},
                    {"id": "n2", "label": "IP 203.0.113.2", "type": "IP Address", "citation": "Public DNS"},
                    {"id": "n3", "label": "Orphan", "type": "Document"},
                ],
                "edges": [
                    {"id": "e1", "source": "n1", "target": "n2", "label": "resolves to", "confidence": "Documented", "provider": "DNS"},
                    {"id": "e2", "source": "n1", "target": "n2", "label": "resolves to", "confidence": "Unverified", "url": "https://example.org/dns", "observedAt": "2026-11-03"},
                ], "history": [],
            }
            assert client.put(f"/api/projects/{pid}", headers=headers, json=graph).status_code == 200
            assert client.get(f"/api/projects/{pid}/analysis").status_code == 401
            assert client.get("/api/projects/does-not-exist/analysis", headers=headers).status_code == 404
            report = client.get(f"/api/projects/{pid}/analysis", headers=headers)
            assert report.status_code == 200
            report = report.json()
            assert report["version"] == 2
            assert report["summary"] == {
                "entities": 3, "relationships": 2, "documented": 1,
                "probable": 0, "unverified": 1, "relationshipsMissingSources": 1,
                "entitiesMissingSources": 2, "isolatedEntities": 1,
                "providerLinksWithoutDate": 1, "duplicateDescriptionGroups": 1,
            }
            assert report["totalIssues"] == 5
            assert {issue["code"] for issue in report["issues"]} == {
                "unsupported_claim", "unverified_link", "missing_observation_date",
                "duplicate_link", "isolated_entity",
            }
            assert "no AI model" in report["methodology"]
            assert client.get(f"/api/projects/{pid}", headers=headers).json()["version"] == 2
            assert [event["operation"] for event in client.get("/api/audit", headers=headers).json()] == [
                "project_saved", "project_created",
            ]
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_empty_and_clean_graph(tmp_path, monkeypatch):
    monkeypatch.delenv("ATLAS_REQUIRE_TOKEN", raising=False)
    monkeypatch.delenv("ATLAS_API_TOKEN", raising=False)
    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            pid = client.post("/api/projects", json={}).json()["id"]
            empty = client.get(f"/api/projects/{pid}/analysis").json()
            assert empty["totalIssues"] == 0
            assert empty["recommendations"][0]["title"] == "Start with a research question"
            graph = {"version": 1, "title": "Clean", "nodes": [
                {"id": "n1", "label": "Org", "type": "Organization", "citation": "Source"},
                {"id": "n2", "label": "Domain", "type": "Domain", "citation": "Source"},
            ], "edges": [{"id": "e1", "source": "n1", "target": "n2", "label": "operates",
                         "confidence": "Documented", "citation": "registry doc", "observedAt": "2026-11-03"}], "history": []}
            assert client.put(f"/api/projects/{pid}", json=graph).status_code == 200
            report = client.get(f"/api/projects/{pid}/analysis").json()
            assert report["totalIssues"] == 0
            assert report["summary"]["documented"] == 1
            assert report["recommendations"][0]["title"] == "Review source quality"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
