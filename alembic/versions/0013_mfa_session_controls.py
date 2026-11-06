"""Opt-in MFA enrollment, one-time recovery codes, inactivity session controls."""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('owner_mfa',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('secret_enc', sa.String(512)),
        sa.Column('pending_secret_enc', sa.String(512)),
        sa.Column('last_counter', sa.Integer()),
        sa.Column('enabled_at', sa.DateTime(timezone=True)))
    op.create_table('user_mfa',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('access_users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('secret_enc', sa.String(512)),
        sa.Column('pending_secret_enc', sa.String(512)),
        sa.Column('last_counter', sa.Integer()),
        sa.Column('enabled_at', sa.DateTime(timezone=True)))
    op.create_table('mfa_recovery_codes',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('subject_kind', sa.String(8), nullable=False),
        sa.Column('subject_id', sa.String(36), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False, unique=True),
        sa.Column('used_at', sa.DateTime(timezone=True)))
    for name in ('admin_sessions', 'access_sessions'):
        op.add_column(name, sa.Column('last_seen_at', sa.DateTime(timezone=True)))
        op.add_column(name, sa.Column('mfa_verified', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade():
    for name in ('access_sessions', 'admin_sessions'):
        op.drop_column(name, 'mfa_verified')
        op.drop_column(name, 'last_seen_at')
    op.drop_table('mfa_recovery_codes')
    op.drop_table('user_mfa')
    op.drop_table('owner_mfa')
