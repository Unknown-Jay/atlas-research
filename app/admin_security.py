"""Owner-only administration on a separate password and server-side cookie session.

This module deliberately does not grant project-level RBAC: legacy API Bearer
credentials remain single-operator credentials for the rest of Atlas.
"""
from __future__ import annotations

from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets
import time

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AdminSession, AuditEvent

COOKIE_NAME = 'atlas_admin_session'
HASH_ALGORITHM = 'pbkdf2_sha256'
HASH_ITERATIONS = 600_000
MAX_SESSION_AGE = timedelta(hours=2)
IDLE_TIMEOUT = timedelta(minutes=30)
LAST_SEEN_WRITE_INTERVAL = timedelta(minutes=1)
FAILED_ATTEMPT_WINDOW = 15 * 60
MAX_FAILED_ATTEMPTS = 5
_FAILED: dict[str, deque[float]] = defaultdict(deque)


def password_hash(password: str, *, salt: bytes | None = None) -> str:
    """Generate a portable password verifier; never persist the raw password."""
    if len(password) < 16 or len(password) > 1024:
        raise ValueError('Owner password must be between 16 and 1024 characters')
    salt = salt if salt is not None else secrets.token_bytes(24)
    if len(salt) < 16:
        raise ValueError('Password salt is too short')
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, HASH_ITERATIONS)
    return f'{HASH_ALGORITHM}:{HASH_ITERATIONS}:{salt.hex()}:{digest.hex()}'


def validate_password_hash(encoded: str) -> tuple[int, bytes, bytes]:
    try:
        algorithm, rounds, salt, digest = encoded.split(':')
        if algorithm != HASH_ALGORITHM or int(rounds) != HASH_ITERATIONS:
            raise ValueError('Unsupported password hash')
        salt_bytes, digest_bytes = bytes.fromhex(salt), bytes.fromhex(digest)
        if len(salt_bytes) < 16 or len(digest_bytes) != 32:
            raise ValueError('Invalid password hash length')
        return int(rounds), salt_bytes, digest_bytes
    except (TypeError, ValueError) as exc:
        raise ValueError('ATLAS_ADMIN_PASSWORD_HASH must be generated with scripts.admin_password') from exc


def verify_password(password: str, encoded: str) -> bool:
    rounds, salt, expected = validate_password_hash(encoded)
    derived = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, rounds)
    return hmac.compare_digest(expected, derived)


def admin_enabled() -> bool:
    enabled = os.getenv('ATLAS_ADMIN_ENABLED', '0')
    if enabled not in {'0', '1'}:
        raise RuntimeError('ATLAS_ADMIN_ENABLED must be 0 or 1')
    if enabled == '1':
        encoded = os.getenv('ATLAS_ADMIN_PASSWORD_HASH', '')
        try:
            validate_password_hash(encoded)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        if os.getenv('ATLAS_REQUIRE_TOKEN', '0') != '1':
            raise RuntimeError('Owner portal requires ATLAS_REQUIRE_TOKEN=1')
    return enabled == '1'


def ensure_admin_enabled() -> None:
    if not admin_enabled():
        raise HTTPException(404, 'Owner portal is disabled')


def require_private_transport(request: Request) -> None:
    """Prevent remote plaintext-password or cookie transmission by default."""
    if request.url.scheme == 'https':
        return
    if request.url.hostname in {'127.0.0.1', 'localhost'}:
        return
    raise HTTPException(403, 'Owner login requires HTTPS (or localhost)')


def cookie_secure(request: Request) -> bool:
    return request.url.scheme == 'https' or os.getenv('ATLAS_ADMIN_COOKIE_SECURE', '0') == '1'


def hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode('ascii')).hexdigest()


def session_csrf(raw_session_token: str) -> str:
    """Stable, session-bound CSRF secret; supports multiple owner browser tabs."""
    return hmac.new(bytes.fromhex(raw_session_token), b'atlas-owner-csrf-v1', 'sha256').hexdigest()


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def require_owner(request: Request, db: Session) -> AdminSession:
    ensure_admin_enabled()
    require_private_transport(request)
    token = request.cookies.get(COOKIE_NAME, '')
    if len(token) != 64:
        raise HTTPException(401, 'Owner login required')
    row = db.get(AdminSession, hash_secret(token))
    fingerprint = hashlib.sha256(os.environ['ATLAS_ADMIN_PASSWORD_HASH'].encode()).hexdigest()
    now = datetime.now(timezone.utc)
    from .mfa import is_enabled
    if (row is None or row.revoked_at is not None or
            _utc(row.expires_at) <= now or
            (row.last_seen_at is not None and _utc(row.last_seen_at) + IDLE_TIMEOUT <= now) or
            (is_enabled(db) and not row.mfa_verified) or
            not hmac.compare_digest(row.credential_fingerprint, fingerprint)):
        raise HTTPException(401, 'Owner session expired or revoked')
    if row.last_seen_at is None or _utc(row.last_seen_at) + LAST_SEEN_WRITE_INTERVAL < now:
        row.last_seen_at = now
        db.commit()
    return row


def require_csrf(request: Request, session: AdminSession) -> None:
    supplied = request.headers.get('x-atlas-csrf', '')
    if len(supplied) < 24 or not hmac.compare_digest(hash_secret(supplied), session.csrf_sha256):
        raise HTTPException(403, 'Valid owner CSRF token required')
    origin = request.headers.get('origin')
    if origin is not None:
        expected = f'{request.url.scheme}://{request.headers.get("host", "")}'
        if origin != expected:
            raise HTTPException(403, 'Cross-origin owner action rejected')


def guard_login(request: Request) -> None:
    ensure_admin_enabled()
    require_private_transport(request)
    origin = request.headers.get('origin')
    if origin is not None:
        expected = f'{request.url.scheme}://{request.headers.get("host", "")}'
        if origin != expected:
            raise HTTPException(403, 'Cross-origin owner login rejected')


def login_allowed(client_host: str) -> bool:
    now = time.monotonic()
    failures = _FAILED[client_host]
    while failures and failures[0] < now - FAILED_ATTEMPT_WINDOW:
        failures.popleft()
    return len(failures) < MAX_FAILED_ATTEMPTS


def record_failed_login(client_host: str) -> None:
    if login_allowed(client_host):
        _FAILED[client_host].append(time.monotonic())


def record_successful_login(client_host: str) -> None:
    _FAILED.pop(client_host, None)


def create_session(db: Session, *, mfa_verified: bool = False) -> tuple[str, str, AdminSession]:
    token = secrets.token_hex(32)
    csrf = session_csrf(token)
    now = datetime.now(timezone.utc)
    fingerprint = hashlib.sha256(os.environ['ATLAS_ADMIN_PASSWORD_HASH'].encode()).hexdigest()
    row = AdminSession(id=hash_secret(token), csrf_sha256=hash_secret(csrf),
                       credential_fingerprint=fingerprint,
                       created_at=now, expires_at=now + MAX_SESSION_AGE,
                       last_seen_at=now, mfa_verified=mfa_verified)
    db.add(row)
    audit_event(db, 'owner_login', 'Owner session created')
    db.commit()
    return token, csrf, row


def audit_event(db: Session, operation: str, detail: str) -> None:
    db.add(AuditEvent(operation=operation, project_id='system', details=detail))


def session_view(row: AdminSession) -> dict:
    return {'id': row.id[:16], 'createdAt': _utc(row.created_at).isoformat(),
            'lastSeenAt': _utc(row.last_seen_at).isoformat() if row.last_seen_at else None,
            'expiresAt': _utc(row.expires_at).isoformat(),
            'revoked': row.revoked_at is not None or _utc(row.expires_at) <= datetime.now(timezone.utc)}


def active_sessions(db: Session) -> list[AdminSession]:
    return db.scalars(select(AdminSession).where(AdminSession.revoked_at.is_(None),
                AdminSession.expires_at > datetime.now(timezone.utc))
                .order_by(AdminSession.created_at.desc()).limit(40)).all()
