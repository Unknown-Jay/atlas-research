"""Docker role-specific liveness probe for the external worker and scheduler.

The worker and scheduler do not expose HTTP. Their database heartbeat is the
contract: a running but wedged event loop must eventually fail this probe.
Never use this module as an auto-recovery/mutation endpoint. The Docker command
runs *inside* the relevant service, which already has database credentials.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone

from .database import SessionLocal
from .models import ServiceHeartbeat

# Deliberately aligned with the read-only operations dashboard.
MAX_AGE_SECONDS = 180
MAX_CLOCK_LEAD_SECONDS = 30
ROLES = ('worker', 'scheduler')


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def heartbeat_is_current(
    updated_at: datetime | None, *, now: datetime | None = None,
) -> bool:
    """Reject absent, stale, and implausibly future-dated heartbeats."""
    current = _utc(now) if now is not None else datetime.now(timezone.utc)
    observed = _utc(updated_at)
    return (
        observed is not None
        and current - timedelta(seconds=MAX_AGE_SECONDS) <= observed
        <= current + timedelta(seconds=MAX_CLOCK_LEAD_SECONDS)
    )


def check_role(role: str, *, now: datetime | None = None, session_factory=None) -> bool:
    """Read-only probe; database exceptions fail closed at CLI boundary."""
    if role not in ROLES:
        raise ValueError('Unsupported Atlas background service role')
    factory = session_factory or SessionLocal
    with factory() as db:
        row = db.get(ServiceHeartbeat, role)
        return heartbeat_is_current(row.updated_at if row is not None else None, now=now)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Probe an Atlas background-service heartbeat')
    parser.add_argument('--role', choices=ROLES, required=True)
    args = parser.parse_args(argv)
    try:
        alive = check_role(args.role)
    except Exception:
        # Never expose a connection string, credentials, or database content in
        # Docker health logs. Operators can inspect normal service logs separately.
        print('Atlas background heartbeat unavailable')
        return 1
    if not alive:
        print(f'Atlas {args.role} heartbeat missing, stale, or clock-skewed')
        return 1
    print(f'Atlas {args.role} heartbeat current')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
