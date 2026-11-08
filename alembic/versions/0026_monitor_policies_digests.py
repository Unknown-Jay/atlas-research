"""v0.33.2 — investigation monitoring policies and immutable digest editions."""
from alembic import op
import sqlalchemy as sa

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('monitor_digest_policies',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('minimum_priority', sa.String(12), nullable=False),
        sa.Column('include_reviewed', sa.Boolean(), nullable=False),
        sa.Column('lookback_days', sa.Integer(), nullable=False),
        sa.Column('max_items', sa.Integer(), nullable=False),
        sa.Column('updated_by', sa.String(36), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('monitor_digest_editions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('idempotency_key', sa.String(80), nullable=False),
        sa.Column('policy_revision', sa.Integer(), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('snapshot_sha256', sa.String(64), nullable=False),
        sa.Column('issued_by', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'idempotency_key', name='uq_monitor_digest_request'),
        sa.UniqueConstraint('project_id', 'snapshot_sha256', name='uq_monitor_digest_snapshot'))
    op.create_index('ix_monitor_digest_edition_case_created', 'monitor_digest_editions',
                    ['project_id', 'created_at'])


def downgrade():
    # DESTRUCTIVE: loses issued digest snapshots; use verified backup/restore instead.
    op.drop_index('ix_monitor_digest_edition_case_created', table_name='monitor_digest_editions')
    op.drop_table('monitor_digest_editions')
    op.drop_table('monitor_digest_policies')
