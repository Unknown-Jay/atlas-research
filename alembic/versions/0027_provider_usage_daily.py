"""v0.34.2.3 — deployment-wide daily provider attempt counters.

Revision ID: 0027
Revises: 0026
"""
from alembic import op
import sqlalchemy as sa

revision = '0027'
down_revision = '0026'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('provider_usage_days',
        sa.Column('provider', sa.String(64), nullable=False),
        sa.Column('day_utc', sa.Date(), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('provider', 'day_utc'))


def downgrade():
    # Destructive: removes accounting history. Restore a verified backup instead.
    op.drop_table('provider_usage_days')
