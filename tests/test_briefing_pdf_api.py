"""v0.32.2: protected binary PDF download in individual-user mode.

Requires the complete Atlas app checkout, not just the curated source snapshot.
"""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app import security, intelligence_briefings as briefings
from app.admin_security import password_hash, _FAILED
from app.database import Base, get_db
from app.main import app
from app.models import AccessUser, CaseSource, Project, ProjectGrant


@pytest.fixture
def api_case(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', 'legacy-pdf-integration-token-abcdefghijklmnopqrstuvwxyz')
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash('owner-pdf-test-long-secret', salt=b'r'*24))
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "pdf-api.sqlite"}',
                           connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    password = 'viewer-pdf-test-long-secret'
    viewer_id = str(uuid.uuid4())
    with factory() as db:
        db.add_all([
            Project(id='pdf-case', title='PDF investigation', version=1, is_demo=False),
            Project(id='other-case', title='Restricted investigation', version=1, is_demo=False),
            AccessUser(id=viewer_id, username='viewerpdf', role='viewer',
                       password_hash=password_hash(password, salt=b'v'*24), enabled=True),
            ProjectGrant(user_id=viewer_id, project_id='pdf-case', role='viewer'),
        ])
        db.flush()
        db.add(CaseSource(id='pdf-source', project_id='pdf-case', title='Analyst source',
                          url='https://example.org/source', citation='Unverified example',
                          notes='', entity_ids=[], observed_at='2026-11-08',
                          created_at=datetime.now(timezone.utc)))
        db.commit()
        draft = briefings.BriefingDraft(expectedProjectVersion=1, title='Case briefing for export',
            executiveSummary='Saved source data is available, while attribution remains unconfirmed.',
            analyticalLimitations='No independent external source has verified the underlying material.',
            findings=[{'statement':'The saved registry entry is available for analyst inspection.',
                       'confidence':'low', 'sourceRefs':['source:pdf-source']}])
        preview = briefings.preview(db, 'pdf-case', draft)
        issuance = briefings.IssueBriefingRequest(**{**draft.model_dump(), 'confirmed':True,
            'previewSha256':preview['sha256'], 'clientRequestId':'pdf-api-test-key-00001'})
        edition = briefings.issue(db, 'pdf-case', issuance, 'fixture-issuer')

    def override_db():
        with factory() as db:
            yield db

    monkeypatch.setattr(security, 'SessionLocal', factory)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as client:
            yield client, factory, viewer_id, password, edition
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def test_pdf_binary_download_requires_session_and_project_grant(api_case):
    client, factory, viewer_id, password, edition = api_case
    endpoint = f'/api/projects/pdf-case/briefings/{edition["id"]}/export/pdf'
    assert client.get(endpoint).status_code == 401
    assert client.get(endpoint, headers={'Authorization':'Bearer legacy-pdf-integration-token-abcdefghijklmnopqrstuvwxyz'}).status_code == 401
    response = client.post('/api/access/login', json={'username':'viewerpdf','password':password})
    assert response.status_code == 200, response.text
    exported = client.get(endpoint)
    assert exported.status_code == 200, exported.text[:200] if exported.status_code != 200 else ''
    assert exported.headers['content-type'].startswith('application/pdf')
    assert exported.headers['content-disposition'].startswith('attachment;')
    assert exported.headers['x-atlas-edition-sha256'] == edition['sha256']
    assert exported.headers['cache-control'] == 'no-store'
    assert exported.content.startswith(b'%PDF-')
    assert client.get(endpoint.replace('/pdf-case/', '/other-case/')).status_code == 404
    with factory() as db:
        db.delete(db.get(ProjectGrant, (viewer_id, 'pdf-case')))
        db.commit()
    assert client.get(endpoint).status_code == 404
