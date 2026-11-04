"""Case snapshots, collections, and source register.

Revision ID: 0004
Revises: 0003
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('case_snapshots',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(150), nullable=False),
        sa.Column('note', sa.String(1000), nullable=False),
        sa.Column('graph_version', sa.Integer(), nullable=False),
        sa.Column('graph', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_case_snapshots_project_id', 'case_snapshots', ['project_id'])
    op.create_table('case_collections',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(150), nullable=False),
        sa.Column('entity_ids', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_case_collections_project_id', 'case_collections', ['project_id'])
    op.create_table('case_sources',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('url', sa.String(1000), nullable=False),
        sa.Column('citation', sa.String(600), nullable=False),
        sa.Column('notes', sa.String(2000), nullable=False),
        sa.Column('entity_ids', sa.JSON(), nullable=False),
        sa.Column('observed_at', sa.String(50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_case_sources_project_id', 'case_sources', ['project_id'])


def downgrade():
    for name in ('case_sources', 'case_collections', 'case_snapshots'):
        op.drop_index('ix_' + name + '_project_id', table_name=name)
        op.drop_table(name)
