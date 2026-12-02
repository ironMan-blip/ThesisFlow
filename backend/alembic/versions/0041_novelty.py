"""weekly novelty-clash checks and alerts (F9)

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

run_status = postgresql.ENUM("queued", "running", "ok", "partial", "failed", name="novelty_run_status")


def upgrade():
    run_status.create(op.get_bind())
    op.create_table(
        "novelty_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("trigger", sa.String(10), nullable=False),
        sa.Column("status", postgresql.ENUM(name="novelty_run_status", create_type=False), nullable=False),
        sa.Column("requested_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("since", sa.Date()),
        sa.Column("theses_checked", sa.Integer(), server_default="0", nullable=False),
        sa.Column("papers_seen", sa.Integer(), server_default="0", nullable=False),
        sa.Column("alerts_created", sa.Integer(), server_default="0", nullable=False),
        sa.Column("failures", sa.Integer(), server_default="0", nullable=False),
        sa.Column("detail", sa.String(300), server_default="", nullable=False),
    )
    op.create_table(
        "novelty_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thesis_id", sa.Integer(), sa.ForeignKey("theses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("novelty_runs.id", ondelete="SET NULL")),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("source_id", sa.String(255), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("authors", sa.String(300), server_default="", nullable=False),
        sa.Column("published_on", sa.Date()),
        sa.Column("url", sa.String(500), server_default="", nullable=False),
        sa.Column("summary", sa.String(800), server_default="", nullable=False),
        sa.Column("similarity", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("student_seen_at", sa.DateTime(timezone=True)),
        sa.Column("supervisor_seen_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("thesis_id", "source", "source_id", name="uq_novelty_alerts_paper"),
    )
    op.create_index("ix_novelty_alerts_thesis_id", "novelty_alerts", ["thesis_id"])


def downgrade():
    op.drop_index("ix_novelty_alerts_thesis_id", table_name="novelty_alerts")
    op.drop_table("novelty_alerts")
    op.drop_table("novelty_runs")
    run_status.drop(op.get_bind())
