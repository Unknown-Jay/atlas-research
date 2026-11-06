"""Opt-in individual users, revocable sessions, and explicit project access grants."""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('access_users',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('username', sa.String(48), nullable=False),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('password_hash', sa.String(180), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('username', name='uq_access_users_username'))
    op.create_table('access_sessions',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('access_users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('csrf_sha256', sa.String(64), nullable=False),
        sa.Column('credential_fingerprint', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True)))
    op.create_index('ix_access_sessions_user_id', 'access_sessions', ['user_id'])
    op.create_index('ix_access_sessions_expires_at', 'access_sessions', ['expires_at'])
    op.create_table('project_grants',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('access_users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('role', sa.String(16), nullable=False))


def downgrade():
    op.drop_table('project_grants')
    op.drop_index('ix_access_sessions_expires_at', table_name='access_sessions')
    op.drop_index('ix_access_sessions_user_id', table_name='access_sessions')
    op.drop_table('access_sessions')
    op.drop_table('access_users')
