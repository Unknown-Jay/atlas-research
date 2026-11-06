"""v0.29.3 evidence integrity checkpoints; does not rewrite old records."""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('evidence_checkpoints',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('note', sa.String(240), nullable=False),
        sa.Column('snapshot_sha256', sa.String(64), nullable=False),
        sa.Column('previous_hash', sa.String(64), nullable=False),
        sa.Column('chain_sha256', sa.String(64), nullable=False),
        sa.Column('record_count', sa.Integer(), nullable=False),
        sa.UniqueConstraint('project_id', 'previous_hash', name='uq_evidence_checkpoints_predecessor'))
    op.create_index('ix_evidence_checkpoints_project_id', 'evidence_checkpoints', ['project_id'])


def downgrade():
    op.drop_index('ix_evidence_checkpoints_project_id', table_name='evidence_checkpoints')
    op.drop_table('evidence_checkpoints')
