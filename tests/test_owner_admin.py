"""Owner portal security: no shared-token escalation, CSRF, session revocation."""
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.admin_security import _FAILED, admin_enabled, password_hash, verify_password
from app.database import Base, get_db
from app.main import app
from app.models import AdminSession, AuditEvent
from app.version import VERSION

TOKEN = 'atlas-owner-unit-test-api-token-not-the-owner-password'
PASSWORD = 'the-owner-test-password-is-separate-from-the-api-token'


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(PASSWORD, salt=b'a' * 24))
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "admin.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def db_override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as client:
            yield client, factory
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def login(client, password=PASSWORD):
    return client.post('/api/admin/login', json={'password': password},
                       headers={'Origin': 'http://127.0.0.1:8000'})


def test_password_hash_contract_and_bad_configuration(monkeypatch):
    encoded = password_hash(PASSWORD)
    assert verify_password(PASSWORD, encoded)
    assert not verify_password('different-very-long-password', encoded)
    assert '$' not in encoded  # Safe in Compose .env without dollar escaping.
    with pytest.raises(ValueError):
        password_hash('short')
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', 'placeholder')
    with pytest.raises(RuntimeError, match='scripts.admin_password'):
        admin_enabled()
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', encoded)
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    with pytest.raises(RuntimeError, match='ATLAS_REQUIRE_TOKEN'):
        admin_enabled()
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    assert admin_enabled() is True
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '0')
    assert admin_enabled() is False


def test_portal_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '0')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '0')
    monkeypatch.delenv('ATLAS_API_TOKEN', raising=False)
    with TestClient(app, base_url='http://127.0.0.1:8000') as c:
        assert c.get('/admin').status_code == 404
        assert c.get('/api/admin/status').status_code == 404
        assert c.post('/api/admin/login', json={'password': PASSWORD}).status_code == 404


def test_owner_session_auth_csrf_logout_and_audit(owner):
    client, factory = owner
    assert client.get('/admin').status_code == 200
    html = client.get('/admin')
    assert "script-src 'self'" in html.headers['content-security-policy']
    assert client.get('/admin/app.js').status_code == 200
    assert client.get('/api/admin/status').status_code == 401
    # The ordinary Atlas Bearer token does NOT authorize owner administration.
    assert client.get('/api/admin/status', headers={'Authorization': 'Bearer ' + TOKEN}).status_code == 401
    assert client.get('/api/projects').status_code == 401
    wrong = login(client, 'a-wrong-owner-password-that-is-not-the-password')
    assert wrong.status_code == 401
    r = login(client)
    assert r.status_code == 200, r.text
    csrf = r.json()['csrfToken']
    assert r.json()['role'] == 'owner'
    cookie = r.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie and 'path=/api/admin' in cookie
    assert 'secure' not in cookie  # HTTP localhost mode only, HTTPS uses Secure.
    status = client.get('/api/admin/status')
    assert status.status_code == 200, status.text
    assert status.json()['authMode'] == 'separate-owner-session'
    assert status.json()['multiUserPermissions'] is False
    assert status.json()['version'] == VERSION
    assert client.get('/api/projects').status_code == 401  # Owner cookie is not an API Bearer token.
    assert client.post('/api/admin/logout').status_code == 403
    assert client.post('/api/admin/logout', headers={'X-Atlas-CSRF': 'invalid'}).status_code == 403
    assert client.post('/api/admin/logout', headers={
        'X-Atlas-CSRF': csrf, 'Origin':'https://evil.example'}).status_code == 403
    assert client.post('/api/admin/logout', headers={'X-Atlas-CSRF': csrf}).status_code == 200
    assert client.get('/api/admin/status').status_code == 401
    with factory() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.project_id == 'system')).all()
        assert [e.operation for e in events] == ['owner_login_denied', 'owner_login', 'owner_logout']
        assert db.scalar(select(AdminSession.id)) is not None
        assert PASSWORD not in str(events)


def test_revoke_other_sessions_and_refresh_csrf(owner):
    client, factory = owner
    a = login(client)
    csrf_a = a.json()['csrfToken']
    # Save the first session in a distinct browser client before creating the second.
    with TestClient(app, base_url='http://127.0.0.1:8000') as other:
        cookie_name = 'atlas_admin_session'
        other.cookies.set(cookie_name, client.cookies.get(cookie_name), path='/api/admin')
        b = login(client)
        csrf_b = b.json()['csrfToken']
        sessions = client.get('/api/admin/sessions').json()
        assert len(sessions) == 2
        old = next(item for item in sessions if not item['current'])
        assert client.post('/api/admin/sessions/' + old['session']['id'] + '/revoke').status_code == 403
        result = client.post('/api/admin/sessions/' + old['session']['id'] + '/revoke',
                             headers={'X-Atlas-CSRF': csrf_b})
        assert result.status_code == 200 and result.json()['revoked']
        assert other.get('/api/admin/status').status_code == 401
        assert client.get('/api/admin/status').status_code == 200
        refreshed = client.get('/api/admin/session')
        assert refreshed.status_code == 200
        csrf_new = refreshed.json()['csrfToken']
        assert csrf_new == csrf_b  # Stable across tabs and reloads.
        assert client.post('/api/admin/logout', headers={'X-Atlas-CSRF': csrf_new}).status_code == 200


def test_password_rotation_invalidates_owner_sessions(owner, monkeypatch):
    client, _ = owner
    assert login(client).status_code == 200
    assert client.get('/api/admin/status').status_code == 200
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash('rotated-owner-password-for-the-test', salt=b'z' * 24))
    assert client.get('/api/admin/status').status_code == 401
    assert login(client).status_code == 401
    assert login(client, 'rotated-owner-password-for-the-test').status_code == 200


def test_failed_logins_are_bounded(owner):
    client, _ = owner
    for _ in range(5):
        assert login(client, 'a-wrong-owner-password-that-is-not-the-password').status_code == 401
    assert login(client).status_code == 429


def test_unsafe_owner_login_origin_rejected(owner):
    client, _ = owner
    response = client.post('/api/admin/login', json={'password': PASSWORD},
                           headers={'Origin':'https://malicious.invalid'})
    assert response.status_code == 403
    assert client.get('/api/admin/status').status_code == 401


def test_admin_migration_is_reversible(tmp_path):
    dbfile = tmp_path / 'admin_migration.db'
    env = {**os.environ, 'DATABASE_URL': f'sqlite:///{dbfile}',
           'ATLAS_MONITORING_ENABLED': '0'}
    for command in ('upgrade 0009', 'upgrade head', 'downgrade 0009', 'upgrade head'):
        result = subprocess.run([sys.executable, '-m', 'alembic', *command.split()],
                                env=env, capture_output=True, text=True, timeout=40)
        assert result.returncode == 0, (command, result.stdout, result.stderr)
    from sqlalchemy import inspect
    engine = create_engine(f'sqlite:///{dbfile}')
    try:
        assert 'admin_sessions' in inspect(engine).get_table_names()
    finally:
        engine.dispose()
