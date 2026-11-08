"""v0.32.3 — revisioned briefing drafts and append-only review events.

Revision ID: 0025
Revises: 0024
"""
from alembic import op
import sqlalchemy as sa

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('briefing_review_drafts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('client_request_id', sa.String(64), nullable=False),
        sa.Column('owner_id', sa.String(36), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(24), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('payload_sha256', sa.String(64), nullable=False),
        sa.Column('preview_sha256', sa.String(64), nullable=False),
        sa.Column('approved_by', sa.String(36), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('published_by', sa.String(36), nullable=True),
        sa.Column('edition_id', sa.String(36), sa.ForeignKey('intelligence_briefings.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('project_id', 'client_request_id', name='uq_briefing_review_create_key'))
    op.create_index('ix_briefing_review_project', 'briefing_review_drafts', ['project_id', 'updated_at'])
    op.create_table('briefing_review_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('draft_id', sa.String(36), sa.ForeignKey('briefing_review_drafts.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(32), nullable=False),
        sa.Column('actor_id', sa.String(36), nullable=False),
        sa.Column('note', sa.String(1500), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_briefing_review_event_timeline', 'briefing_review_events', ['draft_id', 'revision'])


def downgrade():
    # DESTRUCTIVE: removes draft review history; perform only after verified backup.
    op.drop_index('ix_briefing_review_event_timeline', table_name='briefing_review_events')
    op.drop_table('briefing_review_events')
    op.drop_index('ix_briefing_review_project', table_name='briefing_review_drafts')
    op.drop_table('briefing_review_drafts')
