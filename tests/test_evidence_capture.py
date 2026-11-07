"""v0.31.1: byte-for-byte evidence preservation, permission boundaries, provenance."""
import base64
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import security
from app.database import Base, get_db
from app.main import app
from app.models import (AccessUser, AuditEvent, EvidenceCapture, ProjectGrant)
from app.admin_security import password_hash
from app.access_control import make_session

TOKEN = 'atlas-evidence-capture-test-token-0123456789'
PNG = b'\x89PNG\r\n\x1a\n' + b'v0.31.1 sample image data'
TEXT = '<html><body><h1>Public page</h1><script>alert(1)</script></body></html>'.encode()


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash('capture-test-owner-pass', salt=b'c'*24))
    engine = create_engine('sqlite:///' + str(tmp_path/'vault.db'),
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(security, 'SessionLocal', factory)

    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as client:
            client.headers['Authorization'] = 'Bearer ' + TOKEN
            pid = client.post('/api/projects', json={'title': 'Evidence capture project'}).json()['id']
            graph = {'title': 'Evidence capture project', 'version': 1,
                     'nodes': [{'id': 'domain', 'type': 'Domain', 'label': 'example.org'}],
                     'edges': []}
            assert client.put(f'/api/projects/{pid}', json=graph).status_code == 200
            yield client, factory, pid, monkeypatch
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def endpoint(pid, tail=''):
    return f'/api/projects/{pid}/evidence-captures{tail}'


def submission(data=TEXT, **overrides):
    return dict({'projectVersion': 2, 'title': 'Source page',
                 'sourceUrl': 'https://example.org/public', 'citation': 'Publisher archive reference',
                 'notes': 'Captured by analyst; external page not independently authenticated',
                 'entityIds': ['domain'], 'collectionMethod': 'analyst_paste',
                 'mediaType': 'text/html', 'contentBase64': base64.b64encode(data).decode()},
                **overrides)


def test_preserve_exact_bytes_verify_download_report_manifest_and_checkpoint(ctx):
    client, factory, pid, _ = ctx
    source = client.post(f'/api/projects/{pid}/sources', json={
        'title': 'Registered reference', 'url': 'https://example.org/public', 'entityIds': ['domain']})
    assert source.status_code == 201, source.text
    data = submission(sourceId=source.json()['id'])
    before = client.get(f'/api/projects/{pid}').json()
    result = client.post(endpoint(pid), json=data)
    assert result.status_code == 201, result.text
    record = result.json()
    assert record['contentSha256'] == sha256(TEXT).hexdigest()
    assert record['bytes'] == len(TEXT)
    assert record['entityRefs'] == [{'id': 'domain', 'type': 'Domain', 'label': 'example.org'}]
    assert record['sourceId'] == source.json()['id']
    assert record['capturedAt'].endswith('+00:00')
    assert client.get(f'/api/projects/{pid}').json() == before  # Never change graph
    assert client.get(endpoint(pid)).json()[0]['id'] == record['id']

    verify = client.get(endpoint(pid, '/' + record['id'] + '/verify'))
    assert verify.status_code == 200 and verify.json()['verified'] is True
    download = client.get(endpoint(pid, '/' + record['id'] + '/content'))
    assert download.status_code == 200 and download.content == TEXT
    assert download.headers['content-type'].startswith('application/octet-stream')
    assert download.headers['content-disposition'].startswith('attachment; filename="atlas-evidence-')
    assert download.headers['x-content-type-options'] == 'nosniff'
    assert download.headers['x-atlas-content-sha256'] == sha256(TEXT).hexdigest()
    assert download.headers['content-security-policy'] == 'sandbox'

    manifest = client.get(endpoint(pid, '/manifest')).json()
    assert manifest['count'] == 1 and manifest['captures'][0]['metadataSha256'] == record['metadataSha256']
    report = client.get(f'/api/projects/{pid}/report').json()
    assert report['summary']['preservedCaptures'] == 1
    assert record['contentSha256'] in report['html']
    provenance = client.get(f'/api/projects/{pid}/provenance').json()
    assert provenance['counts']['capture'] == 1
    assert any(r['kind'] == 'capture' for r in provenance['records'])
    checkpoint = client.post(f'/api/projects/{pid}/provenance/checkpoints',
                             json={'projectVersion': 2, 'note': 'After capturing page'})
    assert checkpoint.status_code == 201, checkpoint.text
    assert client.get(f'/api/projects/{pid}/provenance').json()['checkpoints'][0]['status'] == 'matches_current'
    with factory() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.operation == 'evidence_captured')).all()
        assert len(events) == 1
        assert 'Public page' not in events[0].details
        assert 'example.org/public' not in events[0].details


def test_upload_png_and_filename_does_not_control_download_path(ctx):
    client, _, pid, _ = ctx
    result = client.post(endpoint(pid), json=submission(PNG, title='Screenshot', mediaType='image/png',
        collectionMethod='analyst_upload', filename='../../suspicious.png'))
    assert result.status_code == 201, result.text
    saved = result.json()
    assert saved['filename'] == 'suspicious.png'
    raw = client.get(endpoint(pid, '/' + saved['id'] + '/content'))
    assert raw.status_code == 200 and raw.content == PNG
    assert raw.headers['content-disposition'].endswith('.png"')
    assert 'suspicious' not in raw.headers['content-disposition']


@pytest.mark.parametrize('mutation,expected', [
    ({'projectVersion': 1}, 409),
    ({'entityIds': ['other']}, 422),
    ({'entityIds': ['domain', 'domain']}, 422),
    ({'sourceId': 'nonexistent'}, 422),
    ({'mediaType': 'image/svg+xml'}, 422),
    ({'mediaType': 'text/html', 'collectionMethod': 'nobody'}, 422),
    ({'sourceUrl': 'file:///etc/passwd'}, 422),
    ({'sourceUrl': 'javascript:alert(1)'}, 422),
    ({'sourceUrl': 'https://password:secret@example.org/'}, 422),
    ({'contentBase64': '%%%bad'}, 422),
    ({'contentBase64': ''}, 422),
    ({'mediaType': 'image/png', 'collectionMethod': 'analyst_paste'}, 422),
])
def test_reject_invalid_capture_without_graph_change(ctx, mutation, expected):
    client, factory, pid, _ = ctx
    response = client.post(endpoint(pid), json=submission(**mutation))
    assert response.status_code == expected, response.text
    with factory() as db:
        assert db.scalars(select(EvidenceCapture)).all() == []


def test_size_limits_and_binary_signature_checks(ctx):
    c, factory, pid, _ = ctx
    attempts = [
        submission(b'x' * (512 * 1024 + 1), mediaType='text/plain'),
        submission(b'x' * (2 * 1024 * 1024 + 1), mediaType='image/png', collectionMethod='analyst_upload'),
        submission(b'not really PNG', mediaType='image/png', collectionMethod='analyst_upload'),
        submission(b'not really JPEG', mediaType='image/jpeg', collectionMethod='analyst_upload'),
        submission(b'\xff', mediaType='text/plain'),
    ]
    assert [c.post(endpoint(pid), json=payload).status_code for payload in attempts] == [413, 413, 422, 422, 422]
    with factory() as db:
        assert not db.scalars(select(EvidenceCapture)).all()


def test_tampering_is_detected_and_download_fails_closed(ctx):
    c, factory, pid, _ = ctx
    before = c.get(f'/api/projects/{pid}/provenance').json()['sha256']
    row = c.post(endpoint(pid), json=submission()).json()
    with factory() as db:
        capture = db.get(EvidenceCapture, row['id'])
        capture.content = b'altered original bytes'
        db.commit()
    checked = c.get(endpoint(pid, '/' + row['id'] + '/verify')).json()
    assert not checked['verified']
    assert checked['actualSha256'] == sha256(b'altered original bytes').hexdigest()
    assert c.get(endpoint(pid, '/' + row['id'] + '/content')).status_code == 409
    assert c.get(f'/api/projects/{pid}/provenance').json()['sha256'] != before
    with factory() as db:
        capture = db.get(EvidenceCapture, row['id'])
        capture.content = TEXT
        capture.title = 'Wrong title'
        db.commit()
    assert not c.get(endpoint(pid, '/' + row['id'] + '/verify')).json()['verified']
    assert c.get(endpoint(pid, '/' + row['id'] + '/content')).status_code == 409


def test_other_project_isolation_and_source_reference(ctx):
    c, _, pid, _ = ctx
    other = c.post('/api/projects', json={'title': 'Other project'}).json()['id']
    foreign = c.post(f'/api/projects/{other}/sources', json={'title': 'Other source'}).json()['id']
    assert c.post(endpoint(pid), json=submission(sourceId=foreign)).status_code == 422
    row = c.post(endpoint(pid), json=submission()).json()
    for tail in ('/'+row['id']+'/verify', '/'+row['id']+'/content'):
        assert c.get(endpoint(other, tail)).status_code == 404
    assert c.get(endpoint(other)).json() == []


def test_viewer_cannot_write_and_revoked_case_cannot_read(ctx):
    c, factory, pid, monkeypatch = ctx
    original = c.post(endpoint(pid), json=submission()).json()
    with factory() as db:
        user = AccessUser(id='capture-viewer-test-id', username='vaultviewer', role='viewer',
                          enabled=True, password_hash=password_hash('viewer secure password', salt=b'v'*24))
        db.add(user)
        db.add(ProjectGrant(user_id=user.id, project_id=pid, role='viewer'))
        db.commit()
        cookie, csrf, _ = make_session(db, user)
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    c.headers.pop('Authorization', None)
    c.cookies.set('atlas_access_session', cookie, path='/api')
    headers = {'X-Atlas-CSRF': csrf}
    assert c.get(endpoint(pid)).status_code == 200
    assert c.get(endpoint(pid, '/'+original['id']+'/content')).content == TEXT
    assert c.post(endpoint(pid), json=submission(), headers=headers).status_code == 403
    assert c.post(endpoint(pid), json=submission()).status_code == 403
    assert c.get(endpoint('not-an-assigned-project')).status_code == 404
    with factory() as db:
        row = db.get(ProjectGrant, (user.id, pid))
        db.delete(row)
        db.commit()
    assert c.get(endpoint(pid)).status_code == 404
    assert c.get(endpoint(pid, '/'+original['id']+'/verify')).status_code == 404


def test_old_checkpoint_digest_unchanged_with_zero_captures(ctx):
    c, factory, pid, _ = ctx
    from app.evidence_provenance import evidence_manifest, load_manifest
    from app.models import Project, CaseSource, TemporalObservation
    with factory() as db:
        project = db.get(Project, pid)
        sources = db.scalars(select(CaseSource).where(CaseSource.project_id == pid)).all()
        observations = db.scalars(select(TemporalObservation).where(TemporalObservation.project_id == pid)).all()
        assert load_manifest(db, project)['sha256'] == evidence_manifest(project, sources, observations)['sha256']


def test_bounded_captures_and_whole_case_deletion(ctx):
    c, factory, pid, _ = ctx
    for index in range(50):
        response = c.post(endpoint(pid), json=submission(title=f'Capture {index}'))
        assert response.status_code == 201, (index, response.text)
    assert len(c.get(endpoint(pid)).json()) == 50
    refused = c.post(endpoint(pid), json=submission(title='Capture 51'))
    assert refused.status_code == 429, refused.text
    assert len(c.get(endpoint(pid, '/manifest')).json()['captures']) == 50
    assert c.get(f'/api/projects/{pid}').json()['version'] == 2
    assert c.request('DELETE', f'/api/projects/{pid}',
                     json={'title': 'Evidence capture project', 'projectVersion': 2}).status_code == 200
    with factory() as db:
        assert not db.scalars(select(EvidenceCapture).where(EvidenceCapture.project_id == pid)).all()
