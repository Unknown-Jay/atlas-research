"""v0.32.0 — append-only, source-frozen intelligence briefing editions."""
from alembic import op
import sqlalchemy as sa

revision = '0023'
down_revision = '0022'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('intelligence_briefings',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('client_request_id', sa.String(64), nullable=False),
        sa.Column('title', sa.String(140), nullable=False),
        sa.Column('project_version', sa.Integer(), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('snapshot_sha256', sa.String(64), nullable=False),
        sa.Column('issued_by', sa.String(36), nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'client_request_id', name='uq_intel_briefing_request'))
    op.create_index('ix_intel_briefings_case_issued', 'intelligence_briefings', ['project_id', 'issued_at'])


def downgrade():
    # DESTRUCTIVE: drops immutable briefing editions; restore from a verified backup.
    op.drop_index('ix_intel_briefings_case_issued', table_name='intelligence_briefings')
    op.drop_table('intelligence_briefings')
