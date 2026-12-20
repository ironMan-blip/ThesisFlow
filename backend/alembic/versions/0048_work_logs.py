"""Weekly work log (F17): the hours and work each thesis member logs per week

Revision ID: 0048
Revises: 0047
Create Date: 2026-11-17
"""
import sqlalchemy as sa
from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "work_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thesis_id", sa.Integer(), sa.ForeignKey("theses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("hours", sa.Float(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("thesis_id", "student_id", "week_start"),
        sa.CheckConstraint("hours > 0 AND hours <= 100", name="ck_work_logs_hours"),
    )
    op.create_index("ix_work_logs_thesis_id", "work_logs", ["thesis_id"])


def downgrade():
    op.drop_index("ix_work_logs_thesis_id", table_name="work_logs")
    op.drop_table("work_logs")
