"""v0.31.3 — persisted monitoring alert priority and analyst triage."""
from alembic import op
import sqlalchemy as sa

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade():
    # batch_alter_table supports the project's SQLite test migrations as well as PostgreSQL.
    with op.batch_alter_table('monitor_notifications') as batch:
        batch.add_column(sa.Column('priority', sa.String(12), nullable=False, server_default='medium'))
        batch.add_column(sa.Column('review_note', sa.String(500), nullable=False, server_default=''))
        batch.add_column(sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column('reviewed_by', sa.String(36), nullable=False, server_default=''))


def downgrade():
    with op.batch_alter_table('monitor_notifications') as batch:
        batch.drop_column('reviewed_by')
        batch.drop_column('reviewed_at')
        batch.drop_column('review_note')
        batch.drop_column('priority')
