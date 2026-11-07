"""v0.32.1 — immutable, case-specific intelligence report templates."""
from alembic import op
import sqlalchemy as sa

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('briefing_report_templates',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('client_request_id', sa.String(64), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('description', sa.String(500), nullable=False),
        sa.Column('sections', sa.JSON(), nullable=False),
        sa.Column('definition_sha256', sa.String(64), nullable=False),
        sa.Column('created_by', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'client_request_id', name='uq_briefing_template_request'))
    op.create_index('ix_briefing_templates_project_created', 'briefing_report_templates',
                    ['project_id', 'created_at'])


def downgrade():
    # DESTRUCTIVE: drops reusable template definitions; keep a verified backup.
    op.drop_index('ix_briefing_templates_project_created', table_name='briefing_report_templates')
    op.drop_table('briefing_report_templates')
