"""Owner-only operational portal, separate from Atlas's legacy API Bearer token."""
from datetime import datetime, timezone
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
from .models import AdminSession, AuditEvent, Project
from .version import VERSION

router = APIRouter()
STATIC = Path(__file__).resolve().parent / 'static'


class OwnerLogin(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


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
    if not verify_password(payload.password, os.environ['ATLAS_ADMIN_PASSWORD_HASH']):
        record_failed_login(ip)
        raise HTTPException(401, 'Incorrect owner credentials')
    record_successful_login(ip)
    token, csrf, session = create_session(db)
    response.set_cookie(COOKIE_NAME, token, max_age=int(MAX_SESSION_AGE.total_seconds()),
                        httponly=True, secure=cookie_secure(request), samesite='strict',
                        path='/api/admin')
    return {'role': 'owner', 'csrfToken': csrf, 'expiresAt': session.expires_at.isoformat()}


@router.get('/api/admin/session')
def owner_session(request: Request, db: Session = Depends(get_db)):
    session = require_owner(request, db)
    return {'role': 'owner', 'csrfToken': session_csrf(request.cookies[COOKIE_NAME]),
            'expiresAt': session.expires_at.isoformat()}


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
        'multiUserPermissions': False,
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
