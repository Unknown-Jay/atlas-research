"""MFA negative-access tests. Uses disposable SQLite; no live provider calls."""
from datetime import datetime, timedelta, timezone
import os
import subprocess
import sys

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import security
from app.admin_security import _FAILED, password_hash
from app.database import Base, get_db
from app.main import app
from app.mfa import matching_counter, totp, decrypt, is_enabled, record_for
from app.models import AccessSession, AdminSession, MFARecoveryCode

OWNER_PASS = 'valid-owner-mfa-test-password-123456'
USER_PASS = 'valid-analyst-mfa-test-password-456789'
TOKEN = 'valid-unrelated-bearer-token-for-mfa-tests'


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv('ATLAS_REQUIRE_TOKEN', '1')
    monkeypatch.setenv('ATLAS_API_TOKEN', TOKEN)
    monkeypatch.setenv('ATLAS_ADMIN_ENABLED', '1')
    monkeypatch.setenv('ATLAS_ADMIN_PASSWORD_HASH', password_hash(OWNER_PASS, salt=b'e' * 24))
    monkeypatch.setenv('ATLAS_MFA_ENCRYPTION_KEY', Fernet.generate_key().decode())
    monkeypatch.setenv('ATLAS_ACCESS_MODE', 'legacy')
    monkeypatch.setenv('ATLAS_MONITORING_ENABLED', '0')
    _FAILED.clear()
    engine = create_engine(f'sqlite:///{tmp_path / "mfa.db"}', connect_args={'check_same_thread': False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(security, 'SessionLocal', factory)
    def db_override():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = db_override
    try:
        with TestClient(app, base_url='http://127.0.0.1:8000') as client:
            yield client, factory, monkeypatch
    finally:
        app.dependency_overrides.clear()
        _FAILED.clear()
        engine.dispose()


def owner_login(client, code=''):
    return client.post('/api/admin/login', json={'password': OWNER_PASS, 'code': code})


def owner_enrollment(client):
    signed_in = owner_login(client)
    assert signed_in.status_code == 200
    headers = {'X-Atlas-CSRF': signed_in.json()['csrfToken']}
    started = client.post('/api/admin/mfa/enroll', headers=headers)
    assert started.status_code == 200, started.text
    secret = started.json()['secret']
    assert 'otpauth://' in started.json()['provisioningUri']
    code = totp(secret, int(__import__('time').time() // 30))
    confirmed = client.post('/api/admin/mfa/confirm', headers=headers, json={'code': code})
    assert confirmed.status_code == 200, confirmed.text
    return secret, confirmed.json()['recoveryCodes']


def test_owner_mfa_requires_code_revokes_password_only_and_recovery_one_use(env):
    client, factory, monkeypatch = env
    assert client.get('/api/admin/mfa/status').status_code == 401
    secret, recovery = owner_enrollment(client)
    assert len(recovery) == 10 and all(len(code) == 24 for code in recovery)
    with factory() as db:
        record = record_for(db, user_id=None)
        assert record.secret_enc != secret
        assert decrypt(record.secret_enc) == secret
        assert is_enabled(db)
        assert len(db.scalars(select(MFARecoveryCode)).all()) == 10
    assert client.get('/api/admin/status').status_code == 401
    assert owner_login(client).status_code == 401
    assert owner_login(client, '123456').status_code == 401
    signed_in = owner_login(client, recovery[0]);assert signed_in.status_code == 200
    assert owner_login(client, recovery[0]).status_code == 401
    assert client.get('/api/admin/mfa/status').json()['recoveryCodesRemaining'] == 9
    csrf = signed_in.json()['csrfToken']
    assert client.post('/api/admin/mfa/recovery/regenerate', json={'code': recovery[1]}).status_code == 403
    rotate = client.post('/api/admin/mfa/recovery/regenerate', headers={'X-Atlas-CSRF':csrf},json={'code':recovery[1]})
    assert rotate.status_code == 200
    assert len(rotate.json()['recoveryCodes']) == 10
    assert owner_login(client, recovery[2]).status_code == 401
    assert client.get('/api/admin/status', headers={'Authorization':'Bearer '+TOKEN}).status_code == 200  # still signed in with owner session
    assert client.get('/api/projects', headers={'Authorization':'Bearer '+TOKEN}).status_code == 200  # legacy API unchanged
    # Disabling MFA requires another unused factor and revokes owner sessions.
    disabled = client.post('/api/admin/mfa/disable', headers={'X-Atlas-CSRF':csrf},
                           json={'code':rotate.json()['recoveryCodes'][0]})
    assert disabled.status_code == 200 and disabled.json()['signedOut']
    assert client.get('/api/admin/status').status_code == 401
    assert owner_login(client).status_code == 200


def test_owner_idle_expiry_and_enrollment_requires_key(env):
    client, factory, monkeypatch = env
    token = owner_login(client).json()['csrfToken']
    with factory() as db:
        row = db.scalars(select(AdminSession)).one()
        row.last_seen_at = datetime.now(timezone.utc) - timedelta(minutes=31)
        db.commit()
    assert client.get('/api/admin/status').status_code == 401
    client.cookies.clear()
    csrf = owner_login(client).json()['csrfToken']
    monkeypatch.delenv('ATLAS_MFA_ENCRYPTION_KEY')
    with pytest.raises(RuntimeError, match='ATLAS_MFA_ENCRYPTION_KEY'):
        client.post('/api/admin/mfa/enroll', headers={'X-Atlas-CSRF':csrf})


def test_user_mfa_enrollment_negative_access_and_session_expiry(env):
    owner, factory, monkeypatch = env
    hdr={'X-Atlas-CSRF':owner_login(owner).json()['csrfToken']}
    created = owner.post('/api/admin/users', headers=hdr, json={
        'username':'researcher', 'password':USER_PASS, 'role':'analyst'})
    assert created.status_code == 201, created.text
    user_id = created.json()['id']
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    with TestClient(app, base_url='http://127.0.0.1:8000') as user:
        login = user.post('/api/access/login', json={'username':'researcher','password':USER_PASS})
        assert login.status_code == 200
        csrf = login.json()['csrfToken']
        assert user.get('/account').status_code == 200
        assert user.get('/api/access/mfa/status').json()['enabled'] is False
        enroll=user.post('/api/access/mfa/enroll', headers={'X-Atlas-CSRF':csrf})
        assert enroll.status_code == 200
        secret=enroll.json()['secret']
        assert user.post('/api/access/mfa/confirm', json={'code': '123456'}).status_code == 403
        code=totp(secret, int(__import__('time').time() // 30))
        confirm=user.post('/api/access/mfa/confirm',headers={'X-Atlas-CSRF':csrf}, json={'code':code})
        assert confirm.status_code == 200, confirm.text
        recovery=confirm.json()['recoveryCodes']
        assert user.get('/api/access/session').status_code == 401
        assert user.post('/api/access/login',json={'username':'researcher','password':USER_PASS}).status_code == 401
        assert user.post('/api/access/login',json={'username':'researcher','password':USER_PASS,'code':'654321'}).status_code == 401
        logged=user.post('/api/access/login',json={'username':'researcher','password':USER_PASS,'code':recovery[0]})
        assert logged.status_code == 200
        assert user.post('/api/access/login',json={'username':'researcher','password':USER_PASS,'code':recovery[0]}).status_code == 401
        # A normal staff session does not grant owner-admin privileges.
        assert user.get('/api/admin/status').status_code == 401
        with factory() as db:
            for row in db.scalars(select(AccessSession).where(AccessSession.user_id==user_id)).all():
                if row.revoked_at is None:
                    row.last_seen_at=datetime.now(timezone.utc)-timedelta(minutes=31)
            db.commit()
        assert user.get('/api/access/session').status_code == 401


def test_totp_validation_known_rfc_vector_and_replay_rules():
    # RFC 6238 SHA-1 uses 8 digits. The last six digits of test vector 94287082.
    secret='GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'
    assert totp(secret, 59//30) == '287082'
    assert matching_counter(secret, '287082', now=59) == 1
    assert matching_counter(secret, '287082', now=5000) is None
    assert matching_counter(secret, 'a287082', now=59) is None


def test_mfa_database_migration_upgrade_and_downgrade(tmp_path):
    dbfile=tmp_path/'migration.db'
    env={**os.environ, 'DATABASE_URL':f'sqlite:///{dbfile}'}
    for operation in ('upgrade 0012','upgrade 0013','downgrade 0012','upgrade 0013'):
        result=subprocess.run([sys.executable,'-m','alembic',*operation.split()],
                env=env,capture_output=True,text=True,timeout=45)
        assert result.returncode==0, (operation,result.stderr)


def test_owner_console_emergency_reset_requires_owner_password(env):
    from app.mfa_emergency_reset import reset_owner_factor
    from app.models import AuditEvent
    client, factory, monkeypatch = env
    secret, recovery = owner_enrollment(client)
    with factory() as db:
        with pytest.raises(ValueError, match='password'):
            reset_owner_factor(db, 'not-owner-password')
        assert is_enabled(db)
        reset_owner_factor(db, OWNER_PASS)
        assert not is_enabled(db)
        assert db.scalar(select(AuditEvent).where(
            AuditEvent.operation == 'owner_mfa_emergency_reset')) is not None
    assert owner_login(client).status_code == 200


def test_owner_can_reset_user_mfa_with_fresh_credential(env):
    client, factory, monkeypatch = env
    csrf = owner_login(client).json()['csrfToken']
    h={'X-Atlas-CSRF':csrf}
    user_id=client.post('/api/admin/users',headers=h,
        json={'username':'resettable','password':USER_PASS,'role':'viewer'}).json()['id']
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    with TestClient(app,base_url='http://127.0.0.1:8000') as user:
        login=user.post('/api/access/login',json={'username':'resettable','password':USER_PASS})
        assert login.status_code==200
        h_user={'X-Atlas-CSRF':login.json()['csrfToken']}
        secret=user.post('/api/access/mfa/enroll',headers=h_user).json()['secret']
        codes=user.post('/api/access/mfa/confirm',headers=h_user,
             json={'code':totp(secret,int(__import__('time').time()//30))}).json()['recoveryCodes']
        assert user.post('/api/access/login',json={'username':'resettable','password':USER_PASS}).status_code==401
        assert client.post(f'/api/admin/users/{user_id}/mfa/reset',
            json={'password':OWNER_PASS}).status_code==403
        assert client.post(f'/api/admin/users/{user_id}/mfa/reset',headers=h,
            json={'password':'wrong'}).status_code==401
        r=client.post(f'/api/admin/users/{user_id}/mfa/reset',headers=h,
            json={'password':OWNER_PASS})
        assert r.status_code==200 and r.json()['sessionsRevoked']
        assert user.post('/api/access/login',json={'username':'resettable','password':USER_PASS}).status_code==200
        with factory() as db:
            assert not is_enabled(db, user_id)


def test_staff_session_revoke_is_scoped_to_own_account(env):
    client, factory, monkeypatch = env
    h={'X-Atlas-CSRF':owner_login(client).json()['csrfToken']}
    for name in ('readerone','readertwo'):
        assert client.post('/api/admin/users',headers=h,
            json={'username':name,'password':USER_PASS,'role':'viewer'}).status_code==201
    monkeypatch.setenv('ATLAS_ACCESS_MODE','users')
    with TestClient(app,base_url='http://127.0.0.1:8000') as first, \
         TestClient(app,base_url='http://127.0.0.1:8000') as other:
        a=first.post('/api/access/login',json={'username':'readerone','password':USER_PASS}).json()
        b=other.post('/api/access/login',json={'username':'readertwo','password':USER_PASS}).json()
        first_sessions=first.get('/api/access/sessions').json()
        other_sessions=other.get('/api/access/sessions').json()
        assert len(first_sessions)==len(other_sessions)==1
        other_prefix=other_sessions[0]['id']
        assert first.post(f'/api/access/sessions/{other_prefix}/revoke',
            headers={'X-Atlas-CSRF':a['csrfToken']}).status_code==404
        assert first.post(f'/api/access/sessions/{first_sessions[0]["id"]}/revoke').status_code==403
        done=first.post(f'/api/access/sessions/{first_sessions[0]["id"]}/revoke',
            headers={'X-Atlas-CSRF':a['csrfToken']})
        assert done.status_code==200 and done.json()['selfRevoked']
        assert first.get('/api/access/session').status_code==401
        assert other.get('/api/access/session').status_code==200


def test_local_preflight_validates_mfa_storage_key():
    from scripts.local_preflight import validate
    base={'POSTGRES_PASSWORD':'p'*30,'ATLAS_API_TOKEN':'t'*30}
    assert validate(base)==[]
    base['ATLAS_MFA_ENCRYPTION_KEY']='incorrect'
    with pytest.raises(ValueError, match='ATLAS_MFA_ENCRYPTION_KEY'):
        validate(base)
    base['ATLAS_MFA_ENCRYPTION_KEY']=Fernet.generate_key().decode()
    assert any('Authenticator enrollment' in item for item in validate(base))
