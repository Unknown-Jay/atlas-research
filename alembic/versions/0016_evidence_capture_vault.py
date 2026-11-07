"""v0.31.1: immutable analyst-supplied evidence capture vault."""
from alembic import op
import sqlalchemy as sa

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('evidence_captures',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('source_id', sa.String(36), nullable=False),
        sa.Column('entity_refs', sa.JSON(), nullable=False),
        sa.Column('title', sa.String(160), nullable=False),
        sa.Column('source_url', sa.String(1000), nullable=False),
        sa.Column('citation', sa.String(600), nullable=False),
        sa.Column('notes', sa.String(1200), nullable=False),
        sa.Column('observed_at', sa.String(50), nullable=False),
        sa.Column('actor_user_id', sa.String(36), nullable=False),
        sa.Column('collection_method', sa.String(24), nullable=False),
        sa.Column('original_filename', sa.String(120), nullable=False),
        sa.Column('media_type', sa.String(40), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('content_bytes', sa.Integer(), nullable=False),
        sa.Column('content_sha256', sa.String(64), nullable=False),
        sa.Column('metadata_sha256', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_evidence_captures_project_created', 'evidence_captures', ['project_id', 'created_at'])


def downgrade():
    op.drop_index('ix_evidence_captures_project_created', table_name='evidence_captures')
    op.drop_table('evidence_captures')
