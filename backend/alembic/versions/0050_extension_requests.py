"""Deadline extension requests (F15): a group asks, the supervisor gives an opinion, the coordinator decides

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-20
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

phase = postgresql.ENUM(name="phase", create_type=False)
state = postgresql.ENUM("supervisor", "coordinator", "approved", "rejected", "lapsed", name="extension_state")


def upgrade():
    state.create(op.get_bind())
    op.create_table(
        "extension_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("thesis_id", sa.Integer(), sa.ForeignKey("theses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("semester_id", sa.Integer(), sa.ForeignKey("semesters.id", ondelete="CASCADE"), nullable=False),
        sa.Column("phase", phase, nullable=False),
        sa.Column("requested_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("state", postgresql.ENUM(name="extension_state", create_type=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("supervisor_supports", sa.Boolean()),
        sa.Column("supervisor_note", sa.String(500), nullable=False, server_default=""),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("new_due_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_extension_requests_thesis_id", "extension_requests", ["thesis_id"])
    op.create_index(
        "uq_extension_requests_open", "extension_requests", ["thesis_id"], unique=True,
        postgresql_where=sa.text("state IN ('supervisor', 'coordinator')"),
    )


def downgrade():
    op.drop_index("uq_extension_requests_open", table_name="extension_requests")
    op.drop_index("ix_extension_requests_thesis_id", table_name="extension_requests")
    op.drop_table("extension_requests")
    state.drop(op.get_bind())
