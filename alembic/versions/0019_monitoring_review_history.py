"""v0.31.4 — append-only monitoring review events and optimistic revisions."""
from alembic import op
import sqlalchemy as sa

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('monitor_notifications') as batch:
        batch.add_column(sa.Column('review_revision', sa.Integer(), nullable=False, server_default='0'))
    op.create_table('monitor_review_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('notification_id', sa.String(36), sa.ForeignKey('monitor_notifications.id', ondelete='CASCADE'), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(24), nullable=False),
        sa.Column('note', sa.String(500), nullable=False, server_default=''),
        sa.Column('reviewer_id', sa.String(36), nullable=False),
        sa.Column('from_reviewed', sa.Boolean(), nullable=False),
        sa.Column('to_reviewed', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('notification_id', 'revision', name='uq_monitor_review_event_revision'))
    op.create_index('ix_monitor_review_events_case_alert_rev', 'monitor_review_events',
                    ['project_id', 'notification_id', 'revision'])


def downgrade():
    op.drop_index('ix_monitor_review_events_case_alert_rev', table_name='monitor_review_events')
    op.drop_table('monitor_review_events')
    with op.batch_alter_table('monitor_notifications') as batch:
        batch.drop_column('review_revision')
