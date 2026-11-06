"""Individual Atlas user sessions; provisioning is owner-only in admin_portal."""
from datetime import datetime, timezone
import os
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .admin_security import guard_login, login_allowed, record_failed_login, record_successful_login
from .access_control import (access_mode, access_identity, audit, clear_access_cookie,
                             make_session, require_access_csrf, set_access_cookie, stamp)
from .database import get_db
from .models import AccessUser

router = APIRouter()


class AccessLogin(BaseModel):
    username: str = Field(min_length=3, max_length=48)
    password: str = Field(min_length=1, max_length=1024)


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
        raise HTTPException(401, 'Invalid user credentials')
    record_successful_login(throttle)
    token, csrf, session = make_session(db, user)
    set_access_cookie(response, request, token)
    return {'username': user.username, 'role': user.role, 'csrfToken': csrf,
            'expiresAt': stamp(session.expires_at).isoformat()}


@router.get('/api/access/session')
def session(request: Request, db: Session = Depends(get_db)):
    if access_mode() != 'users':
        raise HTTPException(404, 'Individual user access disabled')
    user, row, csrf = access_identity(request, db)
    return {'username': user.username, 'role': user.role, 'csrfToken': csrf,
            'expiresAt': stamp(row.expires_at).isoformat()}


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
