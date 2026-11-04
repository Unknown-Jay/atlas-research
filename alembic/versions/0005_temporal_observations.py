"""Dated and explicitly geolocated case observations.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('temporal_observations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('kind', sa.String(35), nullable=False),
        sa.Column('start_at', sa.String(40), nullable=False),
        sa.Column('end_at', sa.String(40), nullable=False),
        sa.Column('location_label', sa.String(160), nullable=False),
        sa.Column('latitude', sa.Float(), nullable=True),
        sa.Column('longitude', sa.Float(), nullable=True),
        sa.Column('entity_ids', sa.JSON(), nullable=False),
        sa.Column('confidence', sa.String(20), nullable=False),
        sa.Column('citation', sa.String(600), nullable=False),
        sa.Column('source_url', sa.String(1000), nullable=False),
        sa.Column('notes', sa.String(2000), nullable=False),
        sa.Column('recorded_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_temporal_observations_project_id', 'temporal_observations', ['project_id'])


def downgrade():
    op.drop_index('ix_temporal_observations_project_id', table_name='temporal_observations')
    op.drop_table('temporal_observations')
