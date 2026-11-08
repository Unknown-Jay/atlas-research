"""Migration 0025 smoke on an isolated SQLite schema (PostgreSQL CI still required)."""
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect

from app.database import Base
from app import briefing_collaboration  # noqa: F401 — register model in metadata


def test_collaboration_migration_upgrade_and_downgrade(tmp_path):
    path = Path(__file__).resolve().parents[1] / 'alembic/versions/0025_briefing_collaboration.py'
    spec = importlib.util.spec_from_file_location('atlas_collaboration_migration', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.revision == '0025' and module.down_revision == '0024'
    engine = create_engine(f'sqlite:///{tmp_path / "isolated_migration.sqlite"}')
    old_tables = [table for table in Base.metadata.sorted_tables
                  if table.name not in {'briefing_review_drafts', 'briefing_review_events'}]
    Base.metadata.create_all(engine, tables=old_tables)
    with engine.begin() as connection:
        operations = Operations(MigrationContext.configure(connection))
        with operations.context(operations.get_context()):
            module.upgrade()
        assert {'briefing_review_drafts', 'briefing_review_events'}.issubset(
            set(inspect(connection).get_table_names()))
        with operations.context(operations.get_context()):
            module.downgrade()
        assert not {'briefing_review_drafts', 'briefing_review_events'} & set(inspect(connection).get_table_names())
    engine.dispose()
