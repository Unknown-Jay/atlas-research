"""Durable background jobs; revision 0007 (v0.22)."""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('service_heartbeats',
        sa.Column('role', sa.String(20), primary_key=True),
        sa.Column('instance_id', sa.String(64), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('background_jobs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('target_id', sa.String(36), nullable=False),
        sa.Column('trigger', sa.String(16), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('lease_owner', sa.String(64), nullable=True),
        sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_background_jobs_project_id', 'background_jobs', ['project_id'])
    op.create_index('ix_background_jobs_status_available', 'background_jobs', ['status', 'available_at'])
    op.create_index('ix_background_jobs_kind_target', 'background_jobs', ['kind','target_id'])


def downgrade():
    op.drop_index('ix_background_jobs_kind_target', table_name='background_jobs')
    op.drop_index('ix_background_jobs_status_available', table_name='background_jobs')
    op.drop_index('ix_background_jobs_project_id', table_name='background_jobs')
    op.drop_table('background_jobs')
    op.drop_table('service_heartbeats')
