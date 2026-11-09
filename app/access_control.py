"""Opt-in, cookie-authenticated investigation access, independent of the owner portal.

No bearer-token fallback in user mode. Never grant access based only on a UI flag.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import re
import secrets

from fastapi import HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .admin_security import cookie_secure, hash_secret
from .models import AccessUser, AccessSession, ProjectGrant, AuditEvent

ACCESS_COOKIE = 'atlas_access_session'
SESSION_AGE = timedelta(hours=8)
IDLE_TIMEOUT = timedelta(minutes=30)
LAST_SEEN_WRITE_INTERVAL = timedelta(minutes=1)
USER_ROLES = frozenset({'operator', 'analyst', 'viewer'})
GRANT_ROLES = frozenset({'viewer', 'editor'})
USERNAME = re.compile(r'^[a-z][a-z0-9_.-]{2,47}$')
PROJECT_PATH = re.compile(r'^/api/projects/([^/]+)(?:/|$)')
# Read-only graph exploration uses POST for bounded structured query bodies.
# Still require CSRF, but a viewer grant is sufficient to inspect saved evidence.
READ_ONLY_PROJECT_POST_SUFFIXES = frozenset({
    '/graph-intelligence/path', '/graph-intelligence/paths/explore',
    '/entity-resolution/preview', '/visual-workflows/plan',
    '/graph-search/query', '/briefings/preview',
    '/scenarios/preview',
})
# Global endpoints are opt-in; adding a new endpoint requires an access review.
USER_GLOBAL_READ_PATHS = frozenset({
    '/api/audit', '/api/assistant/status', '/api/workflows/catalog',
    '/api/connectors', '/api/monitoring/catalog', '/api/system/background',
    '/api/system/build', '/api/metrics',
})


def access_mode() -> str:
    """Safe transition: legacy is default; user mode requires the owner portal.

    In user mode the shared bearer token cannot authenticate any investigation API.
    """
    mode = os.getenv('ATLAS_ACCESS_MODE', 'legacy').strip().lower()
    if mode not in {'legacy', 'users'}:
        raise RuntimeError('ATLAS_ACCESS_MODE must be legacy or users')
    if mode == 'users':
        from .admin_security import admin_enabled
        if not admin_enabled():
            raise RuntimeError('User access mode requires enabled owner administration')
    return mode


def stamp(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def audit(db: Session, operation: str, username: str, project_id: str = 'system') -> None:
    db.add(AuditEvent(operation=operation, project_id=project_id, details=f'user={username[:48]}'))


def user_view(user: AccessUser) -> dict:
    return {'id': user.id, 'username': user.username, 'role': user.role,
            'enabled': user.enabled, 'createdAt': stamp(user.created_at).isoformat()}


def grant_view(grant: ProjectGrant) -> dict:
    return {'userId': grant.user_id, 'projectId': grant.project_id, 'role': grant.role}


def make_session(db: Session, user: AccessUser, *, mfa_verified: bool = False) -> tuple[str, str, AccessSession]:
    token = secrets.token_hex(32)
    csrf = hmac.new(bytes.fromhex(token), b'atlas-access-csrf-v1', 'sha256').hexdigest()
    now = datetime.now(timezone.utc)
    row = AccessSession(id=hash_secret(token), user_id=user.id,
                        csrf_sha256=hash_secret(csrf),
                        credential_fingerprint=hashlib.sha256(user.password_hash.encode()).hexdigest(),
                        created_at=now, expires_at=now + SESSION_AGE,
                        last_seen_at=now, mfa_verified=mfa_verified)
    db.add(row)
    audit(db, 'user_login', user.username)
    db.commit()
    return token, csrf, row


def set_access_cookie(response: Response, request: Request, token: str) -> None:
    # The same revocable, HttpOnly cookie must reach GET / so the server can
    # authorize the HTML shell before sending any of the investigation UI.
    # Delete the old /api-scoped cookie to avoid ambiguous duplicates on /api.
    response.delete_cookie(ACCESS_COOKIE, secure=cookie_secure(request), samesite='strict', path='/api')
    response.set_cookie(ACCESS_COOKIE, token, max_age=int(SESSION_AGE.total_seconds()),
                        httponly=True, secure=cookie_secure(request), samesite='strict', path='/')


def clear_access_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(ACCESS_COOKIE, secure=cookie_secure(request), samesite='strict', path='/')
    response.delete_cookie(ACCESS_COOKIE, secure=cookie_secure(request), samesite='strict', path='/api')


def access_identity(request: Request, db: Session) -> tuple[AccessUser, AccessSession, str]:
    from .admin_security import require_private_transport
    require_private_transport(request)
    raw = request.cookies.get(ACCESS_COOKIE, '')
    if len(raw) != 64 or not re.fullmatch(r'[0-9a-f]{64}', raw):
        raise HTTPException(401, 'Individual user login required')
    row = db.get(AccessSession, hash_secret(raw))
    now = datetime.now(timezone.utc)
    if (row is None or row.revoked_at is not None or stamp(row.expires_at) <= now or
            (row.last_seen_at is not None and stamp(row.last_seen_at) + IDLE_TIMEOUT <= now)):
        raise HTTPException(401, 'User session expired or revoked')
    user = db.get(AccessUser, row.user_id)
    if user is None or not user.enabled:
        raise HTTPException(401, 'User account is disabled')
    fingerprint = hashlib.sha256(user.password_hash.encode()).hexdigest()
    from .mfa import is_enabled
    if not hmac.compare_digest(fingerprint, row.credential_fingerprint):
        raise HTTPException(401, 'User password has changed; sign in again')
    if is_enabled(db, user.id) and not row.mfa_verified:
        raise HTTPException(401, 'MFA enrollment requires a fresh sign-in')
    if row.last_seen_at is None or stamp(row.last_seen_at) + LAST_SEEN_WRITE_INTERVAL < now:
        row.last_seen_at = now
        db.commit()
    csrf = hmac.new(bytes.fromhex(raw), b'atlas-access-csrf-v1', 'sha256').hexdigest()
    return user, row, csrf


def require_access_csrf(request: Request, row: AccessSession, csrf: str) -> None:
    supplied = request.headers.get('x-atlas-csrf', '')
    if len(supplied) != 64 or not hmac.compare_digest(supplied, csrf) or not hmac.compare_digest(hash_secret(csrf), row.csrf_sha256):
        raise HTTPException(403, 'Valid user CSRF token required')
    origin = request.headers.get('origin')
    if origin is not None:
        expected = f'{request.url.scheme}://{request.headers.get("host", "")}'
        if origin != expected:
            raise HTTPException(403, 'Cross-origin user action rejected')


def grant_for(db: Session, user_id: str, project_id: str) -> ProjectGrant | None:
    return db.get(ProjectGrant, (user_id, project_id))


def accessible_projects(db: Session, user_id: str) -> dict[str, str]:
    rows = db.scalars(select(ProjectGrant).where(ProjectGrant.user_id == user_id)).all()
    return {r.project_id: r.role for r in rows}


def check_project(db: Session, user: AccessUser, project_id: str, *, write: bool = False) -> str:
    grant = grant_for(db, user.id, project_id)
    if grant is None:
        # Do not distinguish non-existent projects from unauthorized ones.
        raise HTTPException(404, 'Project not found')
    if write and (grant.role != 'editor' or user.role == 'viewer'):
        raise HTTPException(403, 'This investigation is read-only for your account')
    return grant.role


def check_user_api(request: Request, db: Session) -> AccessUser:
    """Single authorization gate for all Atlas API project routes in user mode.

    Other project IDs embedded in payloads are separately checked at their endpoint.
    """
    user, row, csrf = access_identity(request, db)
    request.state.access_user_id = user.id
    request.state.access_user_role = user.role
    path = request.url.path
    writing = request.method not in {'GET', 'HEAD', 'OPTIONS'}
    if writing:
        require_access_csrf(request, row, csrf)
    match = PROJECT_PATH.match(path)
    if match:
        readonly_graph_query = request.method == 'POST' and path.endswith(tuple(READ_ONLY_PROJECT_POST_SUFFIXES))
        check_project(db, user, match.group(1), write=writing and not readonly_graph_query)
    elif path == '/api/projects':
        if writing and user.role != 'operator':
            raise HTTPException(403, 'Only operators can create investigations')
    elif path.startswith('/api/transforms/'):
        if path not in {'/api/transforms/catalog', '/api/transforms/hub'} and user.role == 'viewer':
            # Some transforms are GET requests but still contact external providers.
            raise HTTPException(403, 'Viewers cannot launch provider lookups')
    elif path in USER_GLOBAL_READ_PATHS:
        if writing:
            raise HTTPException(403, 'Read-only global API resource')
    else:
        # Fail closed when a new global API is added without a permissions review.
        raise HTTPException(403, 'API resource lacks a user-mode access policy')
    request.state.access_user_id = user.id
    request.state.access_user_role = user.role
    return user


def revoke_user_sessions(db: Session, user_id: str) -> None:
    now = datetime.now(timezone.utc)
    for session in db.scalars(select(AccessSession).where(AccessSession.user_id == user_id,
                                                         AccessSession.revoked_at.is_(None))).all():
        session.revoked_at = now
