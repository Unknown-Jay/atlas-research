"""Individual Atlas user sessions; provisioning is owner-only in admin_portal."""
from datetime import datetime, timezone
from pathlib import Path
import os
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .admin_security import guard_login, login_allowed, record_failed_login, record_successful_login
from .access_control import (access_mode, access_identity, audit, clear_access_cookie,
                             make_session, require_access_csrf, set_access_cookie, stamp)
from .database import get_db
from .models import AccessUser, AccessSession, MFARecoveryCode
from . import mfa

router = APIRouter()


class AccessLogin(BaseModel):
    username: str = Field(min_length=3, max_length=48)
    password: str = Field(min_length=1, max_length=1024)
    code: str = Field(default="", max_length=64)



STATIC = Path(__file__).resolve().parent / 'static'


@router.get('/account', include_in_schema=False)
def account_page():
    response = FileResponse(STATIC / 'account.html')
    response.headers['Content-Security-Policy'] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    return response


@router.get('/account/app.js', include_in_schema=False)
def account_script():
    return FileResponse(STATIC / 'account.js', media_type='application/javascript')


class FactorCode(BaseModel):
    code: str = Field(min_length=6, max_length=64)



@router.get('/api/access/sessions')
def user_sessions(request: Request, db: Session = Depends(get_db)):
    user, current, csrf = access_identity(request, db)
    rows = db.scalars(select(AccessSession).where(
        AccessSession.user_id == user.id, AccessSession.revoked_at.is_(None))
        .order_by(AccessSession.created_at.desc()).limit(40)).all()
    now = datetime.now(timezone.utc)
    return [{'id': row.id[:16], 'current': row.id == current.id,
             'createdAt': stamp(row.created_at).isoformat(),
             'lastSeenAt': stamp(row.last_seen_at).isoformat() if row.last_seen_at else None,
             'expiresAt': stamp(row.expires_at).isoformat()}
            for row in rows if stamp(row.expires_at) > now]


@router.post('/api/access/sessions/{prefix}/revoke')
def revoke_user_session(prefix: str, request: Request, response: Response,
                        db: Session = Depends(get_db)):
    user, current, csrf = access_identity(request, db)
    require_access_csrf(request, current, csrf)
    if len(prefix) != 16 or any(c not in '0123456789abcdef' for c in prefix):
        raise HTTPException(404, 'Session not found')
    rows = db.scalars(select(AccessSession).where(
        AccessSession.user_id == user.id,
        AccessSession.id.like(prefix + '%')).limit(2)).all()
    if len(rows) != 1:
        raise HTTPException(404, 'Session not found')
    row = rows[0]
    row.revoked_at = datetime.now(timezone.utc)
    audit(db, 'user_session_revoke', user.username)
    db.commit()
    if row.id == current.id:
        clear_access_cookie(response, request)
    return {'revoked': True, 'selfRevoked': row.id == current.id}


@router.get('/api/access/mfa/status')
def user_mfa_status(request: Request, db: Session = Depends(get_db)):
    user, session, csrf = access_identity(request, db)
    enabled = mfa.is_enabled(db, user.id)
    return {'enabled': enabled, 'recoveryCodesRemaining': mfa.remaining_recovery(db, user.id) if enabled else 0}


@router.post('/api/access/mfa/enroll')
def user_mfa_enroll(request: Request, db: Session = Depends(get_db)):
    user, session, csrf = access_identity(request, db)
    require_access_csrf(request, session, csrf)
    result = mfa.start_enrollment(db, user.id, user.username)
    audit(db, 'user_mfa_enroll_start', user.username)
    db.commit()
    return result


@router.post('/api/access/mfa/confirm')
def user_mfa_confirm(payload: FactorCode, request: Request, response: Response,
                     db: Session = Depends(get_db)):
    user, session, csrf = access_identity(request, db)
    require_access_csrf(request, session, csrf)
    codes = mfa.confirm_enrollment(db, user.id, payload.code)
    for row in db.scalars(select(AccessSession).where(
            AccessSession.user_id == user.id, AccessSession.revoked_at.is_(None))).all():
        row.revoked_at = datetime.now(timezone.utc)
    audit(db, 'user_mfa_enabled', user.username)
    db.commit()
    clear_access_cookie(response, request)
    return {'enabled': True, 'recoveryCodes': codes, 'signedOut': True}


@router.post('/api/access/mfa/recovery/regenerate')
def user_mfa_rotate(payload: FactorCode, request: Request, db: Session = Depends(get_db)):
    user, session, csrf = access_identity(request, db)
    require_access_csrf(request, session, csrf)
    if not mfa.is_enabled(db, user.id) or not mfa.verify_factor(db, user.id, payload.code):
        raise HTTPException(401, 'Current authenticator or recovery code required')
    codes = mfa.replace_recovery(db, user.id)
    audit(db, 'user_mfa_recovery_rotate', user.username)
    db.commit()
    return {'recoveryCodes': codes}


@router.post('/api/access/mfa/disable')
def user_mfa_disable(payload: FactorCode, request: Request, response: Response,
                     db: Session = Depends(get_db)):
    user, session, csrf = access_identity(request, db)
    require_access_csrf(request, session, csrf)
    if not mfa.is_enabled(db, user.id) or not mfa.verify_factor(db, user.id, payload.code):
        raise HTTPException(401, 'Current authenticator or recovery code required')
    mfa.clear_factor(db, user.id)
    for existing in db.scalars(select(AccessSession).where(
            AccessSession.user_id == user.id, AccessSession.revoked_at.is_(None))).all():
        existing.revoked_at = datetime.now(timezone.utc)

    audit(db, 'user_mfa_disabled', user.username)
    db.commit()
    clear_access_cookie(response, request)
    return {'enabled': False, 'signedOut': True}


@router.get('/api/access/mode')
def mode():
    return {'mode': access_mode()}


@router.post('/api/access/login')
def login(payload: AccessLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    if access_mode() != 'users':
        raise HTTPException(404, 'Individual logins are disabled')
    guard_login(request)  # same-origin and private transport; owner admin must be enabled
    addr = request.client.host if request.client else 'unknown'
    throttle = 'staff:' + addr
    if not login_allowed(throttle):
        raise HTTPException(429, 'Too many login attempts. Try again later')
    user = db.scalar(select(AccessUser).where(AccessUser.username == payload.username.lower().strip()))
    # Verify a known, strong dummy verifier for absent accounts to limit enumeration timing.
    from .admin_security import verify_password
    verifier = user.password_hash if user else os.environ['ATLAS_ADMIN_PASSWORD_HASH']
    valid = verify_password(payload.password, verifier)
    if user is None or not user.enabled or not valid:
        record_failed_login(throttle)
        audit(db, 'user_login_denied', 'invalid')
        db.commit()
        raise HTTPException(401, 'Invalid user credentials or authenticator code')
    needs_mfa = mfa.is_enabled(db, user.id)
    if needs_mfa and not mfa.verify_factor(db, user.id, payload.code):
        record_failed_login(throttle)
        audit(db, 'user_mfa_denied', user.username)
        db.commit()
        raise HTTPException(401, 'Invalid user credentials or authenticator code')
    record_successful_login(throttle)
    token, csrf, session = make_session(db, user, mfa_verified=needs_mfa)
    set_access_cookie(response, request, token)
    return {'username': user.username, 'role': user.role, 'csrfToken': csrf,
            'expiresAt': stamp(session.expires_at).isoformat()}


@router.get('/api/access/session')
def session(request: Request, db: Session = Depends(get_db)):
    if access_mode() != 'users':
        raise HTTPException(404, 'Individual user access disabled')
    user, row, csrf = access_identity(request, db)
    return {'username': user.username, 'role': user.role, 'csrfToken': csrf,
            'expiresAt': stamp(row.expires_at).isoformat(), 'mfaEnabled': mfa.is_enabled(db, user.id)}


@router.post('/api/access/logout')
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    if access_mode() != 'users':
        raise HTTPException(404, 'Individual user access disabled')
    user, row, csrf = access_identity(request, db)
    require_access_csrf(request, row, csrf)
    row.revoked_at = datetime.now(timezone.utc)
    audit(db, 'user_logout', user.username)
    db.commit()
    clear_access_cookie(response, request)
    return {'loggedOut': True}
