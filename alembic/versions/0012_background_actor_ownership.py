"""Retain research initiator for permission rechecks during asynchronous execution."""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    # Nullable for work created before the release. In users mode, missing
    # ownership is deliberately not permission to run scheduled lookups.
    op.add_column('workflow_runs', sa.Column('actor_user_id', sa.String(36), nullable=True))
    op.add_column('research_monitors', sa.Column('actor_user_id', sa.String(36), nullable=True))


def downgrade():
    op.drop_column('research_monitors', 'actor_user_id')
    op.drop_column('workflow_runs', 'actor_user_id')
