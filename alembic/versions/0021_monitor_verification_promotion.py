"""v0.31.6 — analyst verification events and controlled graph promotion proposals."""
from alembic import op
import sqlalchemy as sa

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('monitor_evidence_verifications',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('citation_id', sa.String(36), sa.ForeignKey('monitor_evidence_citations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('assessment', sa.String(20), nullable=False),
        sa.Column('independent_source_url', sa.String(1000), nullable=False),
        sa.Column('note', sa.String(1000), nullable=False),
        sa.Column('citation_sha256', sa.String(64), nullable=False),
        sa.Column('assessed_by', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('citation_id', 'revision', name='uq_monitor_evidence_verification_revision'))
    op.create_index('ix_monitor_verifications_case_citation', 'monitor_evidence_verifications',
                    ['project_id', 'citation_id', 'revision'])
    op.create_table('monitor_graph_promotion_proposals',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('citation_id', sa.String(36), sa.ForeignKey('monitor_evidence_citations.id', ondelete='CASCADE'), nullable=False),
        sa.Column('verification_id', sa.String(36), sa.ForeignKey('monitor_evidence_verifications.id', ondelete='CASCADE'), nullable=False),
        sa.Column('target_entity_id', sa.String(36), nullable=False),
        sa.Column('proposed_assertion', sa.String(1000), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('requested_by', sa.String(36), nullable=False),
        sa.Column('reviewed_by', sa.String(36), nullable=False),
        sa.Column('review_note', sa.String(1000), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('verification_id', name='uq_monitor_graph_proposal_verification'))
    op.create_index('ix_monitor_graph_proposals_case_created', 'monitor_graph_promotion_proposals',
                    ['project_id', 'created_at'])


def downgrade():
    # DESTRUCTIVE: use a verified restore in production, not a routine downgrade.
    op.drop_index('ix_monitor_graph_proposals_case_created', table_name='monitor_graph_promotion_proposals')
    op.drop_table('monitor_graph_promotion_proposals')
    op.drop_index('ix_monitor_verifications_case_citation', table_name='monitor_evidence_verifications')
    op.drop_table('monitor_evidence_verifications')
