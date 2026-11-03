"""Add minimal server audit trail.

Revision ID: 0002
Revises: 0001
"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("audit_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operation", sa.String(40), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("details", sa.String(200), nullable=False))
    op.create_index("idx_audit_project", "audit_events", ["project_id"])


def downgrade():
    op.drop_index("idx_audit_project", table_name="audit_events")
    op.drop_table("audit_events")
