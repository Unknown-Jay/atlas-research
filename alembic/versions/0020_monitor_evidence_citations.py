"""v0.31.5 — preserve immutable reviewed monitor-change citations."""
from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('monitor_evidence_citations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        # Source identifiers are deliberately not cascading FKs: evidence survives monitor deletion.
        sa.Column('notification_id', sa.String(36), nullable=False),
        sa.Column('monitor_id', sa.String(36), nullable=False),
        sa.Column('check_id', sa.String(36), nullable=False),
        sa.Column('review_event_id', sa.String(36), nullable=False),
        sa.Column('review_revision', sa.Integer(), nullable=False),
        sa.Column('captured_by', sa.String(36), nullable=False),
        sa.Column('analyst_note', sa.String(500), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('snapshot_sha256', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'notification_id', 'review_revision',
                            name='uq_monitor_evidence_review'))
    op.create_index('ix_monitor_evidence_case_created', 'monitor_evidence_citations',
                    ['project_id', 'created_at'])


def downgrade():
    # DESTRUCTIVE: all captured citations are lost; restore from a verified backup instead.
    op.drop_index('ix_monitor_evidence_case_created', table_name='monitor_evidence_citations')
    op.drop_table('monitor_evidence_citations')
