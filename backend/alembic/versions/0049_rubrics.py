"""Marking rubrics (F18): one rubric per phase, made of weighted criteria that add up to 100

Revision ID: 0049
Revises: 0048
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

phase = postgresql.ENUM(name="phase", create_type=False)


def upgrade():
    op.create_table(
        "rubrics",
        sa.Column("phase", phase, primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_table(
        "rubric_criteria",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phase", phase, sa.ForeignKey("rubrics.phase", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500), nullable=False, server_default=""),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.CheckConstraint("weight >= 1 AND weight <= 100", name="ck_rubric_criteria_weight"),
    )
    op.create_index("ix_rubric_criteria_phase", "rubric_criteria", ["phase"])


def downgrade():
    op.drop_index("ix_rubric_criteria_phase", table_name="rubric_criteria")
    op.drop_table("rubric_criteria")
    op.drop_table("rubrics")
