"""v0.30.8: durable analyst-controlled entity merge and unmerge journal."""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('entity_merges',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_id', sa.String(100), nullable=False),
        sa.Column('target_id', sa.String(100), nullable=False),
        sa.Column('actor_user_id', sa.String(36)),
        sa.Column('explanation', sa.String(500), nullable=False),
        sa.Column('before', sa.JSON(), nullable=False),
        sa.Column('post_graph_sha', sa.String(64), nullable=False),
        sa.Column('snapshot_id', sa.String(36), nullable=False),
        sa.Column('applied_version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('undone_at', sa.DateTime(timezone=True)))
    op.create_index('ix_entity_merges_project_created', 'entity_merges', ['project_id', 'created_at'])


def downgrade():
    op.drop_index('ix_entity_merges_project_created', table_name='entity_merges')
    op.drop_table('entity_merges')
