"""Public-source monitoring and persistent change history.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('research_monitors',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('entity_id', sa.String(100), nullable=False),
        sa.Column('subject_label', sa.String(130), nullable=False),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('interval_minutes', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('last_hash', sa.String(64), nullable=False),
        sa.Column('last_snapshot', sa.JSON(), nullable=True),
        sa.Column('last_checked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('running_since', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_due_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.String(200), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_research_monitors_project_id', 'research_monitors', ['project_id'])
    op.create_table('monitor_checks',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('monitor_id', sa.String(36), sa.ForeignKey('research_monitors.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('baseline', sa.Boolean(), nullable=False),
        sa.Column('change', sa.JSON(), nullable=False),
        sa.Column('source_url', sa.String(1000), nullable=False),
        sa.Column('error', sa.String(200), nullable=False))
    op.create_index('ix_monitor_checks_project_id', 'monitor_checks', ['project_id'])
    op.create_index('ix_monitor_checks_monitor_id', 'monitor_checks', ['monitor_id'])
    op.create_table('monitor_notifications',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('monitor_id', sa.String(36), sa.ForeignKey('research_monitors.id', ondelete='CASCADE'), nullable=False),
        sa.Column('check_id', sa.String(36), sa.ForeignKey('monitor_checks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('read', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_monitor_notifications_project_id', 'monitor_notifications', ['project_id'])


def downgrade():
    op.drop_index('ix_monitor_notifications_project_id', table_name='monitor_notifications')
    op.drop_table('monitor_notifications')
    op.drop_index('ix_monitor_checks_monitor_id', table_name='monitor_checks')
    op.drop_index('ix_monitor_checks_project_id', table_name='monitor_checks')
    op.drop_table('monitor_checks')
    op.drop_index('ix_research_monitors_project_id', table_name='research_monitors')
    op.drop_table('research_monitors')
