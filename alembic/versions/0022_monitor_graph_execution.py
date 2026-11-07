"""v0.31.7 — durable explicit execution journal for reviewed graph evidence references."""
from alembic import op
import sqlalchemy as sa

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('monitor_graph_executions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('proposal_id', sa.String(36), sa.ForeignKey('monitor_graph_promotion_proposals.id', ondelete='CASCADE'), nullable=False),
        sa.Column('verification_id', sa.String(36), nullable=False),
        sa.Column('citation_id', sa.String(36), nullable=False),
        sa.Column('target_entity_id', sa.String(100), nullable=False),
        sa.Column('evidence_node_id', sa.String(100), nullable=False),
        sa.Column('reference_edge_id', sa.String(100), nullable=False),
        sa.Column('artifacts_sha256', sa.String(64), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('graph_version_before', sa.Integer(), nullable=False),
        sa.Column('graph_version_after', sa.Integer(), nullable=False),
        sa.Column('executed_by', sa.String(36), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('undone_by', sa.String(36), nullable=False, server_default=''),
        sa.Column('undone_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('undo_reason', sa.String(1000), nullable=False, server_default=''),
        sa.Column('undo_graph_version', sa.Integer(), nullable=True),
        sa.UniqueConstraint('proposal_id', name='uq_monitor_graph_execution_proposal'))
    op.create_index('ix_monitor_graph_exec_case_created', 'monitor_graph_executions', ['project_id', 'created_at'])


def downgrade():
    # DESTRUCTIVE: this discards the execution/undo journal; restore from verified backup.
    op.drop_index('ix_monitor_graph_exec_case_created', table_name='monitor_graph_executions')
    op.drop_table('monitor_graph_executions')
