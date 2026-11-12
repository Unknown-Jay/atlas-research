"""v0.32.1.1: unauthenticated users never receive the Atlas interface HTML."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import security
from app.admin_security import _FAILED, password_hash
from app.database import Base, get_db
from app.main import app
from app.models import AccessUser

OWNER_PASSWORD = 'test-owner-secret-3211-long-enough'
USER_PASSWORD = 'test-analyst-secret-3211-long-enough'
SHARED_TOKEN = 'legacy-token-3211-abcdefghijklmnopqrstuvwxyz'


@pytest.fixture
def portal(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', SHARED_TOKEN)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER_PASSWORD, salt=b'q' * 24))
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "login-portal.db"}',
                           connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        db.add(AccessUser(id=str(uuid.uuid4()), username='analyst3211', role='analyst',
                          password_hash=password_hash(USER_PASSWORD, salt=b'u' * 24), enabled=True))
        db.commit()

    def override_db():
        with factory() as db:
            yield db

    monkeypatch.setattr(security, 'SessionLocal', factory)
    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as client:
            yield client, factory, monkeypatch
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def login(client):
    response = client.post('/api/access/login',
                           json={'username': 'analyst3211', 'password': USER_PASSWORD})
    assert response.status_code == 200, response.text
    return response


def test_guest_only_receives_public_signin(portal):
    client, _, _ = portal
    for path in ('/', '/index.html', '/static/index.html', '/admin', '/admin/app.js', '/account', '/account/app.js',
                 '/docs', '/redoc', '/openapi.json'):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303, (path, response.status_code)
        assert response.headers['location'] == '/login'
        assert 'serverProjects' not in response.text
    response = client.get('/login')
    assert response.status_code == 200
    assert 'id="login-form"' in response.text
    assert 'ATLAS' in response.text and 'RESEARCH' in response.text
    assert 'serverProjects' not in response.text
    assert 'Global AI Network' not in response.text
    assert 'Cyber Intelligence Map' not in response.text
    assert "script-src 'self'" in response.headers['content-security-policy']
    assert 'id="atlas-data-zaps"' not in response.text
    assert 'class="atlas-map"' in response.text
    for asset, content_type in (('/login/app.css', 'text/css'),
                                ('/login/app.js', 'javascript'),
                                ('/login/network.webp', 'image/webp'),
                                ('/login/world.svg', 'image/svg+xml')):
        asset_response = client.get(asset)
        assert asset_response.status_code == 200
        assert content_type in asset_response.headers['content-type']
    script = client.get('/login/app.js').text
    assert 'pointermove' not in script
    assert 'requestAnimationFrame' not in script
    # The login screen must not auto-redirect based only on a session probe:
    # GET / could separately deny that cookie and create an endless loop.
    assert 'sessionCheck()' not in script
    assert script.count("window.location.replace('/')") == 1
    assert client.get('/api/projects').status_code == 401
    assert client.get('/', headers={'Authorization': 'Bearer '+SHARED_TOKEN},
                      follow_redirects=False).status_code == 303


def test_cookie_scope_authenticates_html_and_logout_blocks_it(portal):
    client, _, _ = portal
    assert client.post('/api/access/login',
                       json={'username': 'analyst3211', 'password': 'incorrect'}).status_code == 401
    response = login(client)
    cookies = [v.lower() for k, v in response.headers.multi_items() if k.lower() == 'set-cookie']
    assert any('atlas_access_session=' in v and 'path=/' in v and 'httponly' in v and
               'samesite=strict' in v for v in cookies)
    # Previous /api-scoped cookie must be cleared during the migration.
    assert any('atlas_access_session=' in v and 'path=/api' in v and 'max-age=0' in v for v in cookies)
    assert client.get('/').status_code == 200
    assert client.get('/admin').status_code == 200
    assert client.get('/account').status_code == 200
    csrf = response.json()['csrfToken']
    assert client.post('/api/access/logout').status_code == 403
    assert client.post('/api/access/logout', headers={'X-Atlas-CSRF': csrf}).status_code == 200
    assert client.get('/', follow_redirects=False).headers['location'] == '/login'
    assert client.get('/admin', follow_redirects=False).status_code == 303
    assert client.get('/api/projects').status_code == 401


def test_disabled_account_and_revoked_session_cannot_open_shell(portal):
    client, factory, _ = portal
    login(client)
    with factory() as db:
        user = db.query(AccessUser).filter(AccessUser.username == 'analyst3211').one()
        user.enabled = False
        db.commit()
    assert client.get('/', follow_redirects=False).status_code == 303
    assert client.get('/api/projects').status_code == 401


def test_legacy_mode_keeps_existing_entry_working(portal):
    client, _, monkeypatch = portal
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    assert client.get('/').status_code == 200
    assert client.get('/login', follow_redirects=False).headers['location'] == '/'
