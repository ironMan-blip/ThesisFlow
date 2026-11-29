"""thesis expenses and the budget cap (F7)

Revision ID: 0036
Revises: 0035
Create Date: 2026-11-28
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

expense_category = postgresql.ENUM("gpu_cloud", "dataset", "hardware", "printing", "other", name="expense_category")
expense_status = postgresql.ENUM("pending", "approved", "rejected", name="expense_status")


def upgrade():
    expense_category.create(op.get_bind())
    expense_status.create(op.get_bind())
    op.create_table(
        "budgets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cap", sa.Integer(), nullable=False),
    )
    op.create_table(
        "expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thesis_id", sa.Integer(), sa.ForeignKey("theses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("submitted_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("category", postgresql.ENUM(name="expense_category", create_type=False), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("spent_on", sa.Date(), nullable=False),
        sa.Column("status", postgresql.ENUM(name="expense_status", create_type=False), nullable=False),
        sa.Column("decided_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decision_note", sa.String(300), server_default="", nullable=False),
        sa.Column("receipt_name", sa.String(255)),
        sa.Column("receipt_stored", sa.String(64)),
        sa.Column("receipt_type", sa.String(40)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_expenses_thesis_id", "expenses", ["thesis_id"])


def downgrade():
    op.drop_index("ix_expenses_thesis_id", table_name="expenses")
    op.drop_table("expenses")
    op.drop_table("budgets")
    expense_status.drop(op.get_bind())
    expense_category.drop(op.get_bind())
