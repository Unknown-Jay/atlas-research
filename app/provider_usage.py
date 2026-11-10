"""v0.34.2.3 — conservative, DB-backed provider request-attempt accounting.

A reservation is committed BEFORE the external operation, and is never refunded:
a failed attempt might have consumed upstream credits. These are request-attempt
counts, NOT provider-reported credits, money, or a contractual billing limit.

Configured hard limits are deployment-wide (all cases and worker processes) per
UTC day and provider. Unconfigured providers are counted, but not capped.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import os
import re

from fastapi import HTTPException
from sqlalchemy import Date, DateTime, Integer, String, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base, SessionLocal


class ProviderUsageDay(Base):
    __tablename__ = 'provider_usage_days'

    provider: Mapped[str] = mapped_column(String(64), primary_key=True)
    day_utc: Mapped[date] = mapped_column(Date, primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


_PROVIDER = re.compile(r'[a-z][a-z0-9_-]{0,63}\Z')
_MAX_CONFIGURED = 100000


def _utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_limits(raw: str) -> dict[str, int]:
    """Fail closed on malformed/ambiguous deployment configuration."""
    if not isinstance(raw, str) or len(raw) > 2048:
        raise ValueError('Provider daily limit configuration is too long')
    result: dict[str, int] = {}
    for segment in raw.split(','):
        segment = segment.strip()
        if not segment:
            continue
        if segment.count('=') != 1:
            raise ValueError('Use provider=integer for each provider daily limit')
        provider, value = (part.strip().lower() for part in segment.split('='))
        if (not _PROVIDER.fullmatch(provider) or provider in result
                or not value.isascii() or not value.isdecimal()):
            raise ValueError('Invalid or duplicate provider daily limit')
        limit = int(value)
        if limit > _MAX_CONFIGURED:
            raise ValueError('Provider daily limit exceeds the permitted maximum')
        result[provider] = limit
    return result


def tracking_enabled() -> bool:
    # Explicitly opt-in, keeping legacy stand-alone transforms and test runners
    # compatible until the new 0027 schema has been migrated. Any supplied
    # hard-limit configuration automatically activates the guard.
    return (os.getenv('ATLAS_PROVIDER_USAGE_ENABLED', '0') == '1' or
            bool(os.getenv('ATLAS_PROVIDER_DAILY_LIMITS', '').strip()))


def configured_limits() -> dict[str, int]:
    try:
        return parse_limits(os.getenv('ATLAS_PROVIDER_DAILY_LIMITS', ''))
    except ValueError as exc:
        raise HTTPException(503, 'Invalid Atlas provider daily-limit configuration') from exc


def _insert_empty(db, provider: str, day: date, now: datetime) -> None:
    bind = db.get_bind()
    if bind.dialect.name == 'postgresql':
        from sqlalchemy.dialects.postgresql import insert
    elif bind.dialect.name == 'sqlite':
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise HTTPException(503, 'Provider quota ledger requires PostgreSQL or SQLite')
    stmt = insert(ProviderUsageDay).values(
        provider=provider, day_utc=day, attempts=0, updated_at=now,
    ).on_conflict_do_nothing(index_elements=['provider', 'day_utc'])
    db.execute(stmt)


class QuotaExhausted(HTTPException):
    def __init__(self, provider: str):
        super().__init__(429, f'Atlas daily request limit reached for {provider}')


def reserve(provider: str, *, moment: datetime | None = None) -> dict:
    """Atomically reserve one *attempt*, before a provider is contacted.

    No network requests are performed here. Concurrent consumers cannot exceed
    the configured hard limit (one conditional SQL UPDATE per reservation).
    """
    if not isinstance(provider, str) or not _PROVIDER.fullmatch(provider):
        raise HTTPException(422, 'Unknown provider accounting identity')
    limits = configured_limits()
    if not tracking_enabled():
        return {'provider': provider, 'enabled': False, 'attempts': None, 'limit': None,
                'remaining': None, 'notice': 'Provider accounting is not enabled'}
    limit = limits.get(provider)
    now = (moment if moment is not None else _utc()).astimezone(timezone.utc)
    day = now.date()
    if limit == 0:
        raise QuotaExhausted(provider)
    try:
        with SessionLocal() as db:
            with db.begin():
                _insert_empty(db, provider, day, now)
                stmt = update(ProviderUsageDay).where(
                    ProviderUsageDay.provider == provider,
                    ProviderUsageDay.day_utc == day,
                )
                if limit is not None:
                    stmt = stmt.where(ProviderUsageDay.attempts < limit)
                stmt = stmt.values(attempts=ProviderUsageDay.attempts + 1,
                                   updated_at=now)
                changed = db.execute(stmt)
                if changed.rowcount != 1:
                    raise QuotaExhausted(provider)
                current = db.scalar(select(ProviderUsageDay.attempts).where(
                    ProviderUsageDay.provider == provider, ProviderUsageDay.day_utc == day,
                ))
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(503, 'Provider request-accounting database unavailable; check migration 0027') from exc
    return {'provider': provider, 'dayUtc': day.isoformat(), 'attempts': int(current),
            'limit': limit, 'remaining': None if limit is None else max(0, limit - int(current))}


def summary(*, providers: set[str] | None = None, moment: datetime | None = None) -> dict:
    """No credentials or project-identifying information is returned."""
    limits = configured_limits()
    day = (moment if moment is not None else _utc()).astimezone(timezone.utc).date()
    if not tracking_enabled():
        return {'enabled': False, 'dayUtc': day.isoformat(), 'providers': [],
                'notice': 'Provider request accounting is disabled; activate after migration 0027'}
    try:
        with SessionLocal() as db:
            query = select(ProviderUsageDay.provider, ProviderUsageDay.attempts).where(
                ProviderUsageDay.day_utc == day)
            if providers is not None:
                query = query.where(ProviderUsageDay.provider.in_(sorted(providers)))
            rows = dict(db.execute(query).all())
    except SQLAlchemyError as exc:
        raise HTTPException(503, 'Provider request-accounting database unavailable; check migration 0027') from exc
    names = (set(limits) | set(rows)) if providers is None else (set(providers) | (set(limits) & set(providers)))
    usage = []
    for name in sorted(names):
        count, cap = int(rows.get(name, 0)), limits.get(name)
        usage.append({'provider': name, 'attempts': count, 'limit': cap,
                      'remaining': None if cap is None else max(0, cap - count),
                      'blocked': cap is not None and count >= cap})
    return {'enabled': True, 'dayUtc': day.isoformat(), 'scope': 'global deployment-wide',
            'unit': 'attempted provider operations (not credits or money)',
            'configured': bool(limits), 'providers': usage,
            'notice': ('Reservations are made before each lookup, including unsuccessful attempts. '
                       'Atlas does not query provider billing balances or guarantee against vendor charges. '
                       'Providers without an explicit limit are counted but not capped.')}
