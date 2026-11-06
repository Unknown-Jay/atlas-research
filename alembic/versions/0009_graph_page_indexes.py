"""Graph paging indexes and stable ordinal scans; no evidence data changes."""
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('nodes', 'edges', 'transform_runs'):
        op.create_index(f'ix_{table}_project_ordinal_id', table,
                        ['project_id', 'ordinal', 'id'])


def downgrade():
    for table in ('transform_runs', 'edges', 'nodes'):
        op.drop_index(f'ix_{table}_project_ordinal_id', table_name=table)
