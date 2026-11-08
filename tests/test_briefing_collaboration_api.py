"""Full-checkout HTTP regression: independent review, permissions and CSRF."""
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

PASSWORD = 'report-collaboration-test-passphrase-long'


@pytest.fixture
def sample(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', 'test-token-for-collaboration-abcdefghijklmnop')
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash('owner-collaboration-passphrase', salt=b'r'*24))
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "collaboration-http.sqlite"}',
                           connect_args={'check_same_thread':False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    ids = {name: str(uuid.uuid4()) for name in ['alice', 'bob', 'viewer']}
    with factory() as db:
        db.add_all([Project(id='report-case', title='Report case', version=1, is_demo=False),
                    Project(id='other-case', title='Restricted case', version=1, is_demo=False)])
        for name, uid in ids.items():
            db.add(AccessUser(id=uid, username='col'+name, role='viewer' if name == 'viewer' else 'analyst',
                 password_hash=password_hash(PASSWORD, salt=name[:1].encode()*24), enabled=True))
            db.add(ProjectGrant(user_id=uid, project_id='report-case',
                 role='viewer' if name == 'viewer' else 'editor'))
        db.add(CaseSource(id='collab-source', project_id='report-case', title='Public document',
                url='https://example.org/doc', citation='Example record', notes='', entity_ids=[],
                observed_at='2026-11-08', created_at=datetime.now(timezone.utc)))
        db.commit()
    def override():
        with factory() as db:
            yield db
    monkeypatch.setattr(security, 'SessionLocal', factory)
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as alice, \
             TestClient(app, base_url='http://127.0.0.1:8000') as bob, \
             TestClient(app, base_url='http://127.0.0.1:8000') as viewer:
            yield {'alice': alice, 'bob': bob, 'viewer': viewer}, ids
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def login(client, username):
    reply = client.post('/api/access/login', json={'username':'col'+username, 'password': PASSWORD})
    assert reply.status_code == 200, reply.text
    return {'X-Atlas-CSRF': reply.json()['csrfToken']}


def test_http_review_and_publication_gate(sample):
    clients, ids = sample
    base = '/api/projects/report-case/briefings/reviews'
    alice, bob, viewer = (clients[k] for k in ('alice','bob','viewer'))
    draft = {'expectedProjectVersion':1, 'title':'Two analyst briefing assessment',
             'executiveSummary':'The saved report reflects the existing document and retains appropriate limitations.',
             'analyticalLimitations':'No independent published source has conclusively verified the attribution.',
             'findings':[{'statement':'The stored document represents an observation, not verified ownership.',
                          'confidence':'low','sourceRefs':['source:collab-source']}]}
    assert alice.get(base).status_code == 401
    csrf_a = login(alice, 'alice')
    csrf_b = login(bob, 'bob')
    csrf_v = login(viewer, 'viewer')
    preview = alice.post('/api/projects/report-case/briefings/preview', json=draft, headers=csrf_a)
    assert preview.status_code == 200, preview.text
    body = {'draft':draft,'previewSha256':preview.json()['sha256'],
            'clientRequestId':'http-collaboration-key-001'}
    assert alice.post(base, json=body).status_code == 403  # CSRF required
    assert viewer.post(base, json=body, headers=csrf_v).status_code == 403
    created = alice.post(base, json=body, headers=csrf_a)
    assert created.status_code == 201, created.text
    row_id=created.json()['id']; dest=base+'/'+row_id
    assert alice.get('/api/projects/other-case/briefings/reviews/'+row_id).status_code == 404
    assert bob.get(dest).status_code == 200
    submitted=alice.post(dest+'/submit',json={'expectedRevision':1},headers=csrf_a)
    assert submitted.status_code == 200, submitted.text
    assert alice.post(dest+'/decision',json={'expectedRevision':2,'decision':'approve',
        'note':'I independently reviewed the cited evidence and its limitations.'},headers=csrf_a).status_code == 403
    approval=bob.post(dest+'/decision',json={'expectedRevision':2,'decision':'approve',
        'note':'I independently reviewed the cited evidence and its limitations.'},headers=csrf_b)
    assert approval.status_code == 200, approval.text
    assert viewer.post(dest+'/publish',json={'expectedRevision':3},headers=csrf_v).status_code == 403
    published=alice.post(dest+'/publish',json={'expectedRevision':3},headers=csrf_a)
    assert published.status_code == 201, published.text
    edition=published.json()
    assert edition['immutable']
    fetched=viewer.get('/api/projects/report-case/briefings/'+edition['id'])
    assert fetched.status_code == 200
    assert fetched.json()['snapshot']['publicationReview']['approvedBy']==ids['bob']
    assert viewer.get('/api/projects/report-case/briefings/'+edition['id']+'/export/pdf').status_code == 200
    assert bob.post(dest+'/comments',json={'expectedRevision':4,
        'note':'Post-publication review change.'},headers=csrf_b).status_code == 409
