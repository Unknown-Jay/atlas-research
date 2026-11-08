"""v0.33.2 additive migration lifecycle on an isolated empty database."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text


def test_monitor_digests_0026_migration_upgrade_downgrade():
    migration_path = Path(__file__).resolve().parents[1] / 'alembic/versions/0026_monitor_policies_digests.py'
    spec = spec_from_file_location('atlas_0026_test', migration_path)
    assert spec and spec.loader
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.revision == '0026' and migration.down_revision == '0025'
    engine = create_engine('sqlite://')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE projects (id VARCHAR(36) PRIMARY KEY)'))
        migration.op = Operations(MigrationContext.configure(conn))
        migration.upgrade()
        assert {'monitor_digest_policies', 'monitor_digest_editions'} <= set(inspect(conn).get_table_names())
        indexes = {row['name'] for row in inspect(conn).get_indexes('monitor_digest_editions')}
        assert 'ix_monitor_digest_edition_case_created' in indexes
        migration.downgrade()
        assert 'monitor_digest_policies' not in inspect(conn).get_table_names()
        assert 'monitor_digest_editions' not in inspect(conn).get_table_names()
    engine.dispose()
