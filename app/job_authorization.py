"""Authorization for asynchronous research, checked at execution/publish time.

The user-mode policy is intentionally fail-closed for work created before a user
was assigned. Legacy installations keep their pre-0.30.5 scheduling behavior.
"""
import os
from sqlalchemy.orm import Session

from .models import AccessUser, ProjectGrant, AuditEvent


def editor_permitted(db: Session, project_id: str, actor_user_id: str | None) -> bool:
    """Check fresh account and grant state, not the initiating HTTP session."""
    # Workers do not receive the owner password hash. They MUST receive the
    # same ATLAS_ACCESS_MODE as the web container from Docker Compose.
    mode = os.getenv('ATLAS_ACCESS_MODE', 'legacy').strip().lower()
    if mode not in ('legacy', 'users'):
        return False  # Unknown mode never authorizes background work.
    if mode == 'legacy':
        return True
    if not actor_user_id:
        return False
    user = db.get(AccessUser, actor_user_id)
    if user is None or not user.enabled or user.role not in ('operator', 'analyst'):
        return False
    grant = db.get(ProjectGrant, (actor_user_id, project_id))
    return bool(grant and grant.role == 'editor')


def audit_stopped(db: Session, project_id: str, category: str) -> None:
    """Store no sensitive identifiers or external provider response bodies."""
    db.add(AuditEvent(operation='background_authorization_revoked',
                      project_id=project_id, details=category))
