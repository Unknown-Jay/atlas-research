"""Isolated 0027 schema migration contract, without touching an Atlas DB."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect, text


def test_0027_create_and_drop_on_disposable_sqlite(monkeypatch):
    from alembic import op as alembic_op
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/0027_provider_usage_daily.py'
    spec = importlib.util.spec_from_file_location('atlas_provider_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == '0027'
    assert module.down_revision == '0026'
    engine = create_engine('sqlite:///:memory:')
    with engine.begin() as conn:
        operations = Operations(MigrationContext.configure(conn))
        monkeypatch.setattr(alembic_op, 'create_table', operations.create_table)
        monkeypatch.setattr(alembic_op, 'drop_table', operations.drop_table)
        module.upgrade()
        assert 'provider_usage_days' in inspect(conn).get_table_names()
        conn.execute(text("INSERT INTO provider_usage_days (provider, day_utc, attempts, updated_at) "
                          "VALUES ('censys', '2026-11-09', 1, '2026-11-09 12:00:00')"))
        assert conn.scalar(text('SELECT attempts FROM provider_usage_days')) == 1
        module.downgrade()
        assert 'provider_usage_days' not in inspect(conn).get_table_names()
