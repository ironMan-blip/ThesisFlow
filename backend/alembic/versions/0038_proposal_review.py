"""proposal review (F13): a decision per version, and section comment threads with replies

Revision ID: 0038
Revises: 0037
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

review_status = postgresql.ENUM("pending", "approved", "changes_requested", "rejected", name="review_status")
proposal_section = postgresql.ENUM(
    "general", "abstract", "problem_statement", "objectives", "methodology", "timeline", "references",
    name="proposal_section",
)


def upgrade():
    review_status.create(op.get_bind())
    proposal_section.create(op.get_bind())
    op.add_column(
        "proposal_versions",
        sa.Column("review_status", postgresql.ENUM(name="review_status", create_type=False), server_default="pending", nullable=False),
    )
    op.add_column("proposal_versions", sa.Column("review_note", sa.Text(), nullable=True))
    op.add_column("proposal_versions", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "feedback_threads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("proposal_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section", postgresql.ENUM(name="proposal_section", create_type=False), nullable=False),
        sa.Column("resolved", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_feedback_threads_version_id", "feedback_threads", ["version_id"])
    op.create_table(
        "feedback_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thread_id", sa.Integer(), sa.ForeignKey("feedback_threads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_feedback_comments_thread_id", "feedback_comments", ["thread_id"])


def downgrade():
    op.drop_index("ix_feedback_comments_thread_id", table_name="feedback_comments")
    op.drop_table("feedback_comments")
    op.drop_index("ix_feedback_threads_version_id", table_name="feedback_threads")
    op.drop_table("feedback_threads")
    op.drop_column("proposal_versions", "reviewed_at")
    op.drop_column("proposal_versions", "review_note")
    op.drop_column("proposal_versions", "review_status")
    proposal_section.drop(op.get_bind())
    review_status.drop(op.get_bind())
