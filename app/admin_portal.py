"""Owner-only operational portal, separate from Atlas's legacy API Bearer token."""
from datetime import datetime, timezone
import uuid
import re
from pathlib import Path
import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .admin_security import (
    COOKIE_NAME, MAX_SESSION_AGE, active_sessions, admin_enabled, audit_event,
    cookie_secure, create_session, ensure_admin_enabled, guard_login,
    login_allowed, record_failed_login, record_successful_login, session_csrf,
    require_csrf, require_owner, session_view, verify_password,
)
from .database import get_db
from .models import AdminSession, AuditEvent, Project, AccessUser, ProjectGrant, UserMFA, MFARecoveryCode
from .version import VERSION
from .access_control import (access_mode, USER_ROLES, GRANT_ROLES, USERNAME, grant_view,
                             user_view, revoke_user_sessions)
from .admin_security import password_hash
from . import mfa

router = APIRouter()
STATIC = Path(__file__).resolve().parent / 'static'


class OwnerLogin(BaseModel):
    password: str = Field(min_length=1, max_length=1024)
    code: str = Field(default="", max_length=64)


@router.get('/admin', include_in_schema=False)
def owner_page():
    ensure_admin_enabled()
    response = FileResponse(STATIC / 'admin.html')
    response.headers['Content-Security-Policy'] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    return response


@router.get('/admin/app.js', include_in_schema=False)
def owner_script():
    ensure_admin_enabled()
    return FileResponse(STATIC / 'admin.js', media_type='application/javascript')


@router.get('/admin/app.css', include_in_schema=False)
def owner_styles():
    ensure_admin_enabled()
    return FileResponse(STATIC / 'admin.css', media_type='text/css')


@router.post('/api/admin/login')
def owner_login(payload: OwnerLogin, request: Request, response: Response,
                db: Session = Depends(get_db)):
    guard_login(request)
    ip = request.client.host if request.client else 'unknown'
    if not login_allowed(ip):
        raise HTTPException(429, 'Too many owner login attempts. Try again later.')
    valid = verify_password(payload.password, os.environ['ATLAS_ADMIN_PASSWORD_HASH'])
    if not valid:
        record_failed_login(ip)
        audit_event(db, 'owner_login_denied', 'Invalid owner authentication attempt')
        db.commit()
        raise HTTPException(401, 'Invalid owner credentials or authenticator code')
    needs_mfa = mfa.is_enabled(db)
    if needs_mfa and not mfa.verify_factor(db, None, payload.code):
        record_failed_login(ip)
        audit_event(db, 'owner_mfa_denied', 'Invalid owner second factor')
        db.commit()
        raise HTTPException(401, 'Invalid owner credentials or authenticator code')
    record_successful_login(ip)
    token, csrf, session = create_session(db, mfa_verified=needs_mfa)
    response.set_cookie(COOKIE_NAME, token, max_age=int(MAX_SESSION_AGE.total_seconds()),
                        httponly=True, secure=cookie_secure(request), samesite='strict',
                        path='/api/admin')
    return {'role': 'owner', 'csrfToken': csrf, 'expiresAt': session.expires_at.isoformat()}


@router.get('/api/admin/session')
def owner_session(request: Request, db: Session = Depends(get_db)):
    session = require_owner(request, db)
    return {'role': 'owner', 'csrfToken': session_csrf(request.cookies[COOKIE_NAME]),
            'expiresAt': session.expires_at.isoformat(), 'mfaEnabled': mfa.is_enabled(db)}


@router.get('/api/admin/status')
def owner_status(request: Request, db: Session = Depends(get_db)):
    require_owner(request, db)
    return {
        'version': VERSION,
        'role': 'owner',
        'authMode': 'separate-owner-session',
        'legacyApiTokenRequired': os.getenv('ATLAS_REQUIRE_TOKEN', '0') == '1',
        'monitoringEnabled': os.getenv('ATLAS_MONITORING_ENABLED', '0') == '1',
        'billableLookupsEnabled': os.getenv('ATLAS_ALLOW_BILLABLE_LOOKUPS', '0') == '1',
        'aiProviderEnabled': os.getenv('ATLAS_AI_PROVIDER', 'off').lower() not in {'off', 'none', ''},
        'secureCookie': cookie_secure(request),
        'projectCount': db.scalar(select(func.count(Project.id))) or 0,
        'multiUserPermissions': access_mode() == 'users',
        'accessMode': access_mode(),
        'ownerMfaEnabled': mfa.is_enabled(db),
        'ownerMfaRecoveryRemaining': mfa.remaining_recovery(db, None) if mfa.is_enabled(db) else 0,
        'userMfaEnrolled': db.scalar(select(func.count(UserMFA.user_id)).where(UserMFA.secret_enc.is_not(None))) or 0,
        'accessDenialEvents': db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.operation == 'access_denied')) or 0,
        'failedSignInEvents': db.scalar(select(func.count(AuditEvent.id)).where(
            AuditEvent.operation.in_(['owner_login_denied','owner_mfa_denied','user_login_denied','user_mfa_denied']))) or 0,
    }


@router.get('/api/admin/sessions')
def list_owner_sessions(request: Request, db: Session = Depends(get_db)):
    current = require_owner(request, db)
    return [{'session': session_view(row), 'current': row.id == current.id}
            for row in active_sessions(db)]


@router.get('/api/admin/audit')
def list_owner_events(request: Request, db: Session = Depends(get_db)):
    require_owner(request, db)
    rows = db.scalars(select(AuditEvent).where(AuditEvent.project_id == 'system')
                      .order_by(AuditEvent.id.desc()).limit(20)).all()
    return [{'operation': e.operation, 'at': e.at.isoformat(), 'details': e.details}
            for e in rows]


@router.post('/api/admin/sessions/{prefix}/revoke')
def revoke_owner_session(prefix: str, request: Request, response: Response,
                         db: Session = Depends(get_db)):
    current = require_owner(request, db)
    require_csrf(request, current)
    if len(prefix) != 16 or any(c not in '0123456789abcdef' for c in prefix):
        raise HTTPException(404, 'Owner session not found')
    rows = db.scalars(select(AdminSession).where(AdminSession.id.like(prefix + '%')).limit(2)).all()
    if len(rows) != 1:
        raise HTTPException(404, 'Owner session not found')
    row = rows[0]
    if row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        audit_event(db, 'owner_revoke', 'Owner session revoked')
        db.commit()
    if row.id == current.id:
        response.delete_cookie(COOKIE_NAME, path='/api/admin', secure=cookie_secure(request), samesite='strict')
    return {'revoked': True, 'selfRevoked': row.id == current.id}


@router.post('/api/admin/logout')
def owner_logout(request: Request, response: Response, db: Session = Depends(get_db)):
    session = require_owner(request, db)
    require_csrf(request, session)
    session.revoked_at = datetime.now(timezone.utc)
    audit_event(db, 'owner_logout', 'Owner session ended')
    db.commit()
    response.delete_cookie(COOKIE_NAME, path='/api/admin', secure=cookie_secure(request), samesite='strict')
    return {'loggedOut': True}



class FactorCode(BaseModel):
    code: str = Field(min_length=6, max_length=64)


@router.get('/api/admin/mfa/status')
def owner_mfa_status(request: Request, db: Session = Depends(get_db)):
    require_owner(request, db)
    enabled = mfa.is_enabled(db)
    return {'enabled': enabled, 'recoveryCodesRemaining': mfa.remaining_recovery(db, None) if enabled else 0}


@router.post('/api/admin/mfa/enroll')
def owner_mfa_enroll(request: Request, db: Session = Depends(get_db)):
    current = require_owner(request, db)
    require_csrf(request, current)
    result = mfa.start_enrollment(db, None, 'Owner')
    audit_event(db, 'owner_mfa_enroll_start', 'Started MFA setup')
    db.commit()
    return result


@router.post('/api/admin/mfa/confirm')
def owner_mfa_confirm(payload: FactorCode, request: Request, response: Response,
                      db: Session = Depends(get_db)):
    current = require_owner(request, db)
    require_csrf(request, current)
    codes = mfa.confirm_enrollment(db, None, payload.code)
    # Revoke ALL password-only sessions, including the enrolling one.
    for row in db.scalars(select(AdminSession).where(AdminSession.revoked_at.is_(None))).all():
        row.revoked_at = datetime.now(timezone.utc)
    audit_event(db, 'owner_mfa_enabled', 'Owner authenticator enabled; previous sessions revoked')
    db.commit()
    response.delete_cookie(COOKIE_NAME, path='/api/admin', secure=cookie_secure(request), samesite='strict')
    return {'enabled': True, 'recoveryCodes': codes, 'signedOut': True}


@router.post('/api/admin/mfa/recovery/regenerate')
def owner_mfa_rotate(payload: FactorCode, request: Request, db: Session = Depends(get_db)):
    current = require_owner(request, db)
    require_csrf(request, current)
    if not mfa.is_enabled(db) or not mfa.verify_factor(db, None, payload.code):
        raise HTTPException(401, 'Current authenticator or recovery code required')
    codes = mfa.replace_recovery(db, None)
    audit_event(db, 'owner_mfa_recovery_rotate', 'Rotated owner recovery codes')
    db.commit()
    return {'recoveryCodes': codes}


@router.post('/api/admin/mfa/disable')
def owner_mfa_disable(payload: FactorCode, request: Request, response: Response,
                      db: Session = Depends(get_db)):
    current = require_owner(request, db)
    require_csrf(request, current)
    if not mfa.is_enabled(db) or not mfa.verify_factor(db, None, payload.code):
        raise HTTPException(401, 'Current authenticator or recovery code required')
    mfa.clear_factor(db, None)
    for session in db.scalars(select(AdminSession).where(AdminSession.revoked_at.is_(None))).all():
        session.revoked_at = datetime.now(timezone.utc)

    audit_event(db, 'owner_mfa_disabled', 'Owner MFA disabled; all sessions revoked')
    db.commit()
    response.delete_cookie(COOKIE_NAME, path='/api/admin', secure=cookie_secure(request), samesite='strict')
    return {'enabled': False, 'signedOut': True}

class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=48)
    password: str = Field(min_length=16, max_length=1024)
    role: str = Field(default='analyst', max_length=16)


class UserRoleChange(BaseModel):
    role: str


class UserStatusChange(BaseModel):
    enabled: bool


class UserPasswordChange(BaseModel):
    password: str = Field(min_length=16, max_length=1024)


class ResetUserMFA(BaseModel):
    password: str = Field(min_length=1, max_length=1024)
    code: str = Field(default='', max_length=64)


@router.post('/api/admin/users/{user_id}/mfa/reset')
def owner_reset_user_mfa(user_id: str, payload: ResetUserMFA, request: Request,
                         db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    # Fresh owner-password proof, plus a second factor if enabled.
    if not verify_password(payload.password, os.environ['ATLAS_ADMIN_PASSWORD_HASH']):
        raise HTTPException(401, 'Owner reauthentication required')
    if mfa.is_enabled(db) and not mfa.verify_factor(db, None, payload.code):
        raise HTTPException(401, 'Owner second factor required')
    user = find_user(db, user_id)
    mfa.clear_factor(db, user_id)
    revoke_user_sessions(db, user_id)
    audit_event(db, 'owner_user_mfa_reset', f'Reset MFA and revoked sessions for {user.username}')
    db.commit()
    return {'reset': True, 'sessionsRevoked': True}


class ProjectRoleChange(BaseModel):
    role: str


def owner_change_guard(request: Request, db: Session):
    owner = require_owner(request, db)
    require_csrf(request, owner)


def find_user(db: Session, user_id: str) -> AccessUser:
    user = db.get(AccessUser, user_id)
    if user is None:
        raise HTTPException(404, 'User account not found')
    return user


@router.get('/api/admin/users')
def owner_users(request: Request, db: Session = Depends(get_db)):
    require_owner(request, db)
    users = db.scalars(select(AccessUser).order_by(AccessUser.username).limit(200)).all()
    grants = db.scalars(select(ProjectGrant)).all()
    mfa_users = set(db.scalars(select(UserMFA.user_id).where(UserMFA.secret_enc.is_not(None))).all())
    granted = {}
    for grant in grants:
        granted.setdefault(grant.user_id, []).append(grant_view(grant))
    return [{**user_view(user), 'mfaEnabled': user.id in mfa_users,
             'grants': granted.get(user.id, [])} for user in users]


@router.get('/api/admin/projects')
def owner_projects(request: Request, db: Session = Depends(get_db)):
    require_owner(request, db)
    projects = db.scalars(select(Project).order_by(Project.title).limit(1000)).all()
    return [{'id': p.id, 'title': p.title} for p in projects]


@router.post('/api/admin/users', status_code=201)
def owner_create_user(payload: NewUser, request: Request, db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    username = payload.username.lower().strip()
    if not USERNAME.fullmatch(username):
        raise HTTPException(422, 'Username must be 3–48 lowercase letters, digits, dots, underscores, or hyphens; start with a letter')
    if payload.role not in USER_ROLES:
        raise HTTPException(422, 'Unsupported account role')
    if db.scalar(select(AccessUser.id).where(AccessUser.username == username)) is not None:
        raise HTTPException(409, 'Username already exists')
    user = AccessUser(id=str(uuid.uuid4()), username=username, password_hash=password_hash(payload.password),
                      role=payload.role, enabled=True, created_at=datetime.now(timezone.utc))
    db.add(user)
    audit_event(db, 'owner_user_create', f'Created account {username}')
    db.commit()
    return user_view(user)


@router.post('/api/admin/users/{user_id}/role')
def owner_role(user_id: str, payload: UserRoleChange, request: Request, db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    if payload.role not in USER_ROLES:
        raise HTTPException(422, 'Unsupported account role')
    user = find_user(db, user_id)
    user.role = payload.role
    revoke_user_sessions(db, user_id)
    audit_event(db, 'owner_user_role', f'Changed {user.username} to {user.role}')
    db.commit()
    return user_view(user)


@router.post('/api/admin/users/{user_id}/status')
def owner_status_user(user_id: str, payload: UserStatusChange, request: Request, db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    user = find_user(db, user_id)
    user.enabled = payload.enabled
    revoke_user_sessions(db, user_id)
    audit_event(db, 'owner_user_status', f'{"Enabled" if payload.enabled else "Disabled"} {user.username}')
    db.commit()
    return user_view(user)


@router.post('/api/admin/users/{user_id}/password')
def owner_reset_user_password(user_id: str, payload: UserPasswordChange,
                              request: Request, db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    user = find_user(db, user_id)
    user.password_hash = password_hash(payload.password)
    revoke_user_sessions(db, user_id)
    audit_event(db, 'owner_user_password', f'Reset password for {user.username}')
    db.commit()
    return {'reset': True, 'sessionsRevoked': True}


@router.put('/api/admin/users/{user_id}/projects/{project_id}')
def owner_grant_project(user_id: str, project_id: str, payload: ProjectRoleChange,
                        request: Request, db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    user = find_user(db, user_id)
    if payload.role not in GRANT_ROLES:
        raise HTTPException(422, 'Unsupported project role')
    if db.get(Project, project_id) is None:
        raise HTTPException(404, 'Investigation not found')
    grant = db.get(ProjectGrant, (user_id, project_id))
    if grant is None:
        grant = ProjectGrant(user_id=user_id, project_id=project_id, role=payload.role)
        db.add(grant)
    else:
        grant.role = payload.role
    audit_event(db, 'owner_project_grant', f'Granted {payload.role} to {user.username} for project {project_id}')
    db.commit()
    return grant_view(grant)


@router.delete('/api/admin/users/{user_id}/projects/{project_id}')
def owner_revoke_project(user_id: str, project_id: str, request: Request, db: Session = Depends(get_db)):
    owner_change_guard(request, db)
    user = find_user(db, user_id)
    grant = db.get(ProjectGrant, (user_id, project_id))
    if grant is None:
        raise HTTPException(404, 'Grant not found')
    db.delete(grant)
    audit_event(db, 'owner_project_revoke', f'Revoked {user.username} access to project {project_id}')
    db.commit()
    return {'revoked': True}
