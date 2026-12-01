"""ranked supervisor requests, supervisor limits and the allocation log (F8)

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-29
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

request_state = postgresql.ENUM("waiting", "asked", "accepted", "declined", "expired", "skipped", name="request_state")


def upgrade():
    request_state.create(op.get_bind())
    op.create_table(
        "supervisor_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thesis_id", sa.Integer(), sa.ForeignKey("theses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supervisor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("rank", sa.Integer(), nullable=False),
        sa.Column("state", postgresql.ENUM(name="request_state", create_type=False), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True)),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("note", sa.String(40), server_default="", nullable=False),
        sa.UniqueConstraint("thesis_id", "rank", name="uq_supervisor_requests_thesis_rank"),
        sa.UniqueConstraint("thesis_id", "supervisor_id", name="uq_supervisor_requests_thesis_supervisor"),
    )
    op.create_index("ix_supervisor_requests_thesis_id", "supervisor_requests", ["thesis_id"])
    op.create_index("ix_supervisor_requests_supervisor_id", "supervisor_requests", ["supervisor_id"])
    op.create_table(
        "faculty_profiles",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("max_groups", sa.Integer()),
    )
    op.create_table(
        "supervision_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("default_limit", sa.Integer(), nullable=False),
    )
    op.create_table(
        "allocation_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thesis_id", sa.Integer(), sa.ForeignKey("theses.id", ondelete="SET NULL")),
        sa.Column("group_name", sa.String(60), server_default="", nullable=False),
        sa.Column("supervisor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("event", sa.String(20), nullable=False),
        sa.Column("detail", sa.String(120), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_allocation_events_thesis_id", "allocation_events", ["thesis_id"])


def downgrade():
    op.drop_index("ix_allocation_events_thesis_id", table_name="allocation_events")
    op.drop_table("allocation_events")
    op.drop_table("supervision_settings")
    op.drop_table("faculty_profiles")
    op.drop_index("ix_supervisor_requests_supervisor_id", table_name="supervisor_requests")
    op.drop_index("ix_supervisor_requests_thesis_id", table_name="supervisor_requests")
    op.drop_table("supervisor_requests")
    request_state.drop(op.get_bind())
