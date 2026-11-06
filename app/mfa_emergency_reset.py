"""Local break-glass owner MFA reset. Requires Docker shell access and owner password.

Example: docker compose exec -it web python -m scripts.mfa_emergency_reset
No HTTP endpoint performs this operation. Existing admin sessions are revoked.
"""
from __future__ import annotations

import getpass
import os
import sys
from datetime import datetime, timezone
from sqlalchemy import select

from app.admin_security import audit_event, verify_password, validate_password_hash
from app.database import SessionLocal
from app.models import AdminSession
from app import mfa


def reset_owner_factor(db, password: str) -> None:
    verifier = os.getenv('ATLAS_ADMIN_PASSWORD_HASH', '')
    validate_password_hash(verifier)
    if not verify_password(password, verifier):
        raise ValueError('Owner password verification failed')
    if not mfa.is_enabled(db):
        raise ValueError('Owner MFA is not enabled')
    mfa.clear_factor(db, None)
    for session in db.scalars(select(AdminSession).where(AdminSession.revoked_at.is_(None))).all():
        session.revoked_at = datetime.now(timezone.utc)
    audit_event(db, 'owner_mfa_emergency_reset', 'MFA reset via local operator console; owner sessions revoked')
    db.commit()


def main():
    if not sys.stdin.isatty():
        print('An interactive operator terminal is required.', file=sys.stderr)
        return 2
    print('LOCAL OWNER MFA EMERGENCY RESET — use only if recovery codes and authenticator are unavailable.')
    confirm=input('Type RESET OWNER MFA to proceed: ')
    if confirm != 'RESET OWNER MFA':
        print('Cancelled.')
        return 1
    password=getpass.getpass('Owner password: ')
    try:
        with SessionLocal() as db:
            reset_owner_factor(db,password)
    except (ValueError,RuntimeError) as error:
        print(str(error),file=sys.stderr)
        return 1
    print('Owner MFA cleared and all owner sessions revoked. Re-enroll immediately.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
