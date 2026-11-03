"""Initial relational graph schema.

Revision ID: 0001
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("projects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True)))
    op.create_table("nodes",
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(40), nullable=False),
        sa.Column("label", sa.String(130), nullable=False),
        sa.Column("x", sa.Float()), sa.Column("y", sa.Float()),
        sa.Column("description", sa.Text()), sa.Column("citation", sa.String(600)),
        sa.Column("url", sa.String(1000)), sa.Column("external_id", sa.String(80)))
    op.create_table("edges",
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(100), nullable=False),
        sa.Column("target", sa.String(100), nullable=False),
        sa.Column("label", sa.String(130), nullable=False),
        sa.Column("confidence", sa.String(20)), sa.Column("citation", sa.String(600)),
        sa.Column("url", sa.String(1000)), sa.Column("notes", sa.Text()),
        sa.Column("provider", sa.String(60)), sa.Column("observed_at", sa.String(40)))
    op.create_table("transform_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("subject", sa.String(130), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("at", sa.String(40), nullable=False))


def downgrade():
    for table in ("transform_runs", "edges", "nodes", "projects"):
        op.drop_table(table)
