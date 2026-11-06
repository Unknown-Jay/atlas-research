"""Owner-provisioned account access: fail-closed project scoping and revocation."""
import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import security
from app.admin_security import _FAILED, password_hash
from app.database import Base, get_db
from app.main import app
from app.models import AccessUser, Project, ProjectGrant, AccessSession

OWNER_PASSWORD = 'test-owner-password-that-is-distinct'
API_TOKEN = 'legacy-bearer-token-abcdefghijklmnopqrstuvwxyz'
OP_PASSWORD = 'test-operator-password-long-enough'
VIEW_PASSWORD = 'test-viewer-password-long-enough'


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', API_TOKEN)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER_PASSWORD, salt=b'a' * 24))
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    monkeypatch.setenv('ATLAS_AI_PROVIDER', 'off')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "access.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(security, 'SessionLocal', factory)

    def db_override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as owner:
            yield owner, factory, monkeypatch
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def ologin(client):
    login = client.post('/api/admin/login', json={'password': OWNER_PASSWORD})
    assert login.status_code == 200, login.text
    return {'X-Atlas-CSRF': login.json()['csrfToken']}


def new_account(owner, headers, username, role, password):
    r = owner.post('/api/admin/users', json={'username': username, 'role': role, 'password': password}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()['id']


def staff_login(client, username, password):
    result = client.post('/api/access/login', json={'username': username, 'password': password})
    assert result.status_code == 200, result.text
    return {'X-Atlas-CSRF': result.json()['csrfToken']}


def create_project(owner, name):
    r = owner.post('/api/projects', json={'title': name}, headers={'Authorization': 'Bearer '+API_TOKEN})
    assert r.status_code == 201, r.text
    return r.json()['id']


def grant(owner, headers, user_id, project_id, role):
    r = owner.put(f'/api/admin/users/{user_id}/projects/{project_id}', json={'role': role}, headers=headers)
    assert r.status_code == 200, r.text


def test_legacy_works_and_admin_can_preprovision(env):
    owner, db_factory, monkeypatch = env
    assert owner.get('/api/access/mode').json()['mode'] == 'legacy'
    pid = create_project(owner, 'Existing investigation')
    h = ologin(owner)
    user_id = new_account(owner, h, 'analyst01', 'analyst', OP_PASSWORD)
    grant(owner, h, user_id, pid, 'editor')
    assert owner.get('/api/admin/users').status_code == 200
    assert owner.get('/api/admin/projects').status_code == 200
    assert owner.post('/api/access/login', json={'username':'analyst01','password':OP_PASSWORD}).status_code == 404
    with db_factory() as db:
        assert db.get(ProjectGrant, (user_id, pid)).role == 'editor'


def test_user_mode_login_grants_csrf_and_shared_token_bypass_blocked(env):
    owner, factory, monkeypatch = env
    first = create_project(owner, 'A')
    second = create_project(owner, 'B')
    h = ologin(owner)
    operator = new_account(owner, h, 'operator01', 'operator', OP_PASSWORD)
    viewer = new_account(owner, h, 'viewer01', 'viewer', VIEW_PASSWORD)
    grant(owner, h, operator, first, 'editor')
    grant(owner, h, viewer, first, 'viewer')
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    assert owner.get('/api/access/mode').json()['mode'] == 'users'
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        assert client.get('/api/projects', headers={'Authorization':'Bearer '+API_TOKEN}).status_code == 401
        assert client.get('/api/audit', headers={'Authorization':'Bearer '+API_TOKEN}).status_code == 401
        assert client.get('/api/projects/'+second).status_code == 401
        assert client.post('/api/access/login', json={'username':'viewer01','password':'wrong'}).status_code == 401
        csrf = staff_login(client, 'viewer01', VIEW_PASSWORD)
        assert client.get('/api/access/session').json()['role'] == 'viewer'
        ids = [p['id'] for p in client.get('/api/projects').json()]
        assert ids == [first]
        assert client.get('/api/projects/'+first).status_code == 200
        assert client.get('/api/projects/'+second).status_code == 404
        assert client.get('/api/projects/'+second, headers={'Authorization':'Bearer '+API_TOKEN}).status_code == 404
        assert client.put('/api/projects/'+first, json={}, headers=csrf).status_code == 403
        assert client.post('/api/projects', json={'title': 'Not allowed'}, headers=csrf).status_code == 403
        assert client.get('/api/transforms/dns?name=example.com&record=A').status_code == 403
        assert client.get('/api/audit').status_code == 200
        assert all(event['projectId'] == first for event in client.get('/api/audit').json())
        assert client.post('/api/access/logout').status_code == 403
        assert client.post('/api/access/logout', headers=csrf).status_code == 200
        assert client.get('/api/projects').status_code == 401
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        csrf = staff_login(client, 'operator01', OP_PASSWORD)
        assert client.post('/api/projects', json={'title':'Bad CSRF'}).status_code == 403
        result = client.post('/api/projects', json={'title':'New investigation'}, headers=csrf)
        assert result.status_code == 201, result.text
        assert result.json()['id'] in [p['id'] for p in client.get('/api/projects').json()]
        assert client.get('/api/projects/'+second).status_code == 404
        # Read-only comparison must check the second investigation too.
        compare = client.post(f'/api/projects/{first}/investigation/compare', headers=csrf,
                              json={'targetProjectId':second})
        assert compare.status_code == 404, compare.text
        assert client.get('/api/admin/status').status_code == 401
        # Disabling the account invalidates an existing session immediately.
        disabled = owner.post(f'/api/admin/users/{operator}/status',json={'enabled':False},headers=h)
        assert disabled.status_code == 200
        assert client.get('/api/projects').status_code == 401
        assert client.post('/api/access/login',json={'username':'operator01','password':OP_PASSWORD}).status_code == 401


def test_immediate_revocation_role_and_password_rotation(env):
    owner, db_factory, monkeypatch = env
    first = create_project(owner, 'A')
    h = ologin(owner)
    user_id = new_account(owner, h, 'analyst02', 'analyst', OP_PASSWORD)
    grant(owner, h, user_id, first, 'editor')
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        csrf = staff_login(client, 'analyst02', OP_PASSWORD)
        assert client.get('/api/projects/'+first).status_code == 200
        assert client.post('/api/projects', json={'title':'Not operator'}, headers=csrf).status_code == 403
        assert owner.delete(f'/api/admin/users/{user_id}/projects/{first}', headers=h).status_code == 200
        assert client.get('/api/projects/'+first).status_code == 404
        grant(owner, h, user_id, first, 'viewer')
        assert client.get('/api/projects/'+first).status_code == 200
        assert client.post(f'/api/projects/{first}/snapshots', headers=csrf, json={}).status_code == 403
        grant(owner, h, user_id, first, 'editor')
        assert client.get('/api/projects/'+first).status_code == 200
        assert owner.post(f'/api/admin/users/{user_id}/role', json={'role':'viewer'},headers=h).status_code == 200
        assert client.get('/api/projects').status_code == 401
        new_csrf = staff_login(client,'analyst02',OP_PASSWORD)
        assert client.post('/api/projects',json={'title':'No'},headers=new_csrf).status_code == 403
        changed = owner.post(f'/api/admin/users/{user_id}/password',json={'password': VIEW_PASSWORD},headers=h)
        assert changed.status_code == 200
        assert client.get('/api/projects').status_code == 401
        assert client.post('/api/access/login',json={'username':'analyst02','password':OP_PASSWORD}).status_code == 401
        staff_login(client,'analyst02',VIEW_PASSWORD)
        assert client.get('/api/projects/'+first).status_code == 200


def test_owner_controls_require_owner_csrf_even_if_legacy_token_present(env):
    owner, _, monkeypatch = env
    assert owner.get('/api/admin/users', headers={'Authorization':'Bearer '+API_TOKEN}).status_code == 401
    h = ologin(owner)
    no_csrf = owner.post('/api/admin/users', json={'username':'testuser', 'role':'analyst','password': OP_PASSWORD})
    assert no_csrf.status_code == 403
    assert owner.post('/api/admin/users',json={'username':'testuser','role':'root','password':OP_PASSWORD},headers=h).status_code == 422
    assert owner.post('/api/admin/users',json={'username':'a b','role':'analyst','password':OP_PASSWORD},headers=h).status_code == 422
    user = new_account(owner,h,'testuser','analyst',OP_PASSWORD)
    assert owner.post('/api/admin/users',json={'username':'testuser','role':'analyst','password':OP_PASSWORD},headers=h).status_code == 409
    assert owner.put(f'/api/admin/users/{user}/projects/random',json={'role':'editor'},headers=h).status_code == 404
    assert owner.put(f'/api/admin/users/{user}/projects/random',json={'role':'owner'},headers=h).status_code == 422


def test_access_mode_requires_owner_portal(env):
    owner, _, monkeypatch = env
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED','0')
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    with pytest.raises(RuntimeError, match='owner administration'):
        from app.access_control import access_mode
        access_mode()


def test_access_migration_upgrade_and_downgrade(tmp_path):
    dbfile = tmp_path / 'access_migration.db'
    env = {**os.environ, 'DATABASE_URL':f'sqlite:///{dbfile}', 'ATLAS_MONITORING_ENABLED':'0'}
    for command in ('upgrade 0010','upgrade head','downgrade 0010','upgrade head'):
        run = subprocess.run([sys.executable,'-m','alembic',*command.split()],
                             env=env, capture_output=True, text=True, timeout=45)
        assert run.returncode == 0, (command,run.stdout,run.stderr)
    from sqlalchemy import inspect
    eng = create_engine(f'sqlite:///{dbfile}')
    try:
        assert {'access_users','access_sessions','project_grants'} <= set(inspect(eng).get_table_names())
    finally:
        eng.dispose()


def test_read_only_path_exploration_viewer_access_and_case_isolation(env):
    """Graph path POSTs require CSRF but do not require editor privileges."""
    owner, factory, monkeypatch = env
    permitted = create_project(owner, 'Allowed research')
    forbidden = create_project(owner, 'Private research')
    graph = {'version': 1, 'title': 'Allowed research',
             'nodes': [{'id': n, 'type': 'Domain', 'label': n} for n in ('a', 'b')],
             'edges': [{'id': 'e', 'source': 'a', 'target': 'b', 'label': 'links to',
                        'confidence': 'Documented', 'citation': 'Source A'}]}
    assert owner.put(f'/api/projects/{permitted}', json=graph,
                     headers={'Authorization': 'Bearer ' + API_TOKEN}).status_code == 200
    owner_csrf = ologin(owner)
    uid = new_account(owner, owner_csrf, 'viewroutes', 'viewer', VIEW_PASSWORD)
    grant(owner, owner_csrf, uid, permitted, 'viewer')
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'users')
    with TestClient(app, base_url='http://127.0.0.1:8000') as client:
        payload = {'sourceId': 'a', 'targetId': 'b'}
        endpoint = f'/api/projects/{permitted}/graph-intelligence/paths/explore'
        old_path = f'/api/projects/{permitted}/graph-intelligence/path'
        blocked = f'/api/projects/{forbidden}/graph-intelligence/paths/explore'
        assert client.post(endpoint, json=payload,
                           headers={'Authorization': 'Bearer ' + API_TOKEN}).status_code == 401
        user_csrf = staff_login(client, 'viewroutes', VIEW_PASSWORD)
        assert client.post(endpoint, json=payload).status_code == 403  # CSRF is mandatory
        response = client.post(endpoint, json=payload, headers=user_csrf)
        assert response.status_code == 200, response.text
        assert response.json()['paths'][0]['steps'][0]['citation'] == 'Source A'
        assert client.post(old_path, json=payload, headers=user_csrf).status_code == 200
        assert client.post(blocked, json=payload, headers=user_csrf).status_code == 404
        assert client.put(f'/api/projects/{permitted}', json=graph, headers=user_csrf).status_code == 403
        assert client.get(f'/api/projects/{permitted}').json()['version'] == 2
        assert owner.delete(f'/api/admin/users/{uid}/projects/{permitted}',headers=owner_csrf).status_code == 200
        assert client.post(endpoint, json=payload, headers=user_csrf).status_code == 404


def test_entity_resolution_previews_allow_viewers_but_merge_requires_editor(env):
    """A POST-based read preview requires CSRF, but does not grant edit capability."""
    owner, factory, monkeypatch = env
    pid = create_project(owner, 'Entity resolution permissions')
    graph = {'title':'Entity resolution permissions','version':1,'nodes':[
        {'id':'d1','type':'Domain','label':'EXAMPLE.ORG'},
        {'id':'d2','type':'Domain','label':'example.org.'}],
        'edges':[],'history':[]}
    assert owner.put(f'/api/projects/{pid}',json=graph,headers={'Authorization':'Bearer '+API_TOKEN}).status_code==200
    admin_csrf=ologin(owner)
    viewer_id=new_account(owner,admin_csrf,'resviewer','viewer',VIEW_PASSWORD)
    editor_id=new_account(owner,admin_csrf,'reseditor','analyst',OP_PASSWORD)
    grant(owner,admin_csrf,viewer_id,pid,'viewer')
    grant(owner,admin_csrf,editor_id,pid,'editor')
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    endpoint=f'/api/projects/{pid}/entity-resolution/'
    with TestClient(app,base_url='http://127.0.0.1:8000') as reader:
        assert reader.get(endpoint+'suggestions').status_code==401
        csrf=staff_login(reader,'resviewer',VIEW_PASSWORD)
        assert reader.get(endpoint+'suggestions').json()['total']==1
        pair={'sourceId':'d2','targetId':'d1','projectVersion':2}
        assert reader.post(endpoint+'preview',json=pair).status_code==403
        preview=reader.post(endpoint+'preview',json=pair,headers=csrf)
        assert preview.status_code==200, preview.text
        approval={**pair,'previewToken':preview.json()['previewToken'],
                  'reason':'Reviewed identical public infrastructure identifiers','confirmed':True}
        assert reader.post(endpoint+'merge',json=approval,headers=csrf).status_code==403
        assert reader.get(endpoint+'history').status_code==200
    with TestClient(app,base_url='http://127.0.0.1:8000') as editor:
        csrf=staff_login(editor,'reseditor',OP_PASSWORD)
        preview=editor.post(endpoint+'preview',json=pair,headers=csrf)
        assert preview.status_code==200
        approval={**pair,'previewToken':preview.json()['previewToken'],
                  'reason':'Reviewed identical public infrastructure identifiers','confirmed':True}
        result=editor.post(endpoint+'merge',json=approval,headers=csrf)
        assert result.status_code==200,result.text
        assert len(editor.get(f'/api/projects/{pid}').json()['nodes'])==1
        assert editor.post(endpoint+f"merges/{result.json()['mergeId']}/undo",
            json={'projectVersion':3,'confirmed':True},headers=csrf).status_code==200
        assert len(editor.get(f'/api/projects/{pid}').json()['nodes'])==2
    with TestClient(app,base_url='http://127.0.0.1:8000') as reader:
        csrf=staff_login(reader,'resviewer',VIEW_PASSWORD)
        assert reader.post(endpoint+f"merges/{result.json()['mergeId']}/undo",
            json={'projectVersion':4,'confirmed':True},headers=csrf).status_code==403
