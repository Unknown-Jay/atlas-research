"""v0.31.0: saved visual transform workflows and read-only execution history."""
from alembic import op
import sqlalchemy as sa

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('visual_workflows',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(100), nullable=False),
        sa.Column('seed_type', sa.String(40), nullable=False),
        sa.Column('steps', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('actor_user_id', sa.String(36)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_visual_workflows_project_id', 'visual_workflows', ['project_id'])
    op.create_table('visual_workflow_runs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('workflow_id', sa.String(36), sa.ForeignKey('visual_workflows.id', ondelete='CASCADE'), nullable=False),
        sa.Column('actor_user_id', sa.String(36)),
        sa.Column('workflow_version', sa.Integer(), nullable=False),
        sa.Column('project_version', sa.Integer(), nullable=False),
        sa.Column('seed_id', sa.String(100), nullable=False),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_visual_workflow_runs_project_id', 'visual_workflow_runs', ['project_id'])
    op.create_index('ix_visual_workflow_runs_workflow_id', 'visual_workflow_runs', ['workflow_id'])


def downgrade():
    op.drop_index('ix_visual_workflow_runs_workflow_id', table_name='visual_workflow_runs')
    op.drop_index('ix_visual_workflow_runs_project_id', table_name='visual_workflow_runs')
    op.drop_table('visual_workflow_runs')
    op.drop_index('ix_visual_workflows_project_id', table_name='visual_workflows')
    op.drop_table('visual_workflows')
