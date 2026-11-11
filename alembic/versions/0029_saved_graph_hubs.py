"""Add named annotations to saved graph views."""

from alembic import op
import sqlalchemy as sa

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'saved_graph_hubs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('view_id', sa.String(36), sa.ForeignKey('saved_graph_views.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(60), nullable=False),
        sa.Column('node_ids', sa.JSON(), nullable=False),
        sa.Column('label_size', sa.Integer(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
    )
    op.create_index('ix_saved_graph_hubs_view_id', 'saved_graph_hubs', ['view_id'])


def downgrade():
    op.drop_table('saved_graph_hubs')
