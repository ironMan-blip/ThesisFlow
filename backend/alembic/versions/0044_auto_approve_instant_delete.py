"""sign-ups are approved by their email code; the coordinator's account deletes run at once

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade():
    # Requests that verified their email and waited for the coordinator are approved now, as new ones are.
    op.execute("UPDATE users SET approved = true WHERE NOT approved AND email_verified_at IS NOT NULL")
    # Only the owner asks for a (delayed) deletion now; the coordinator's deletes don't wait.
    op.drop_column("users", "deletion_requested_by_id")


def downgrade():
    op.add_column("users", sa.Column(
        "deletion_requested_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL", name="users_deletion_requested_by_id_fkey"),
    ))
    op.execute("UPDATE users SET deletion_requested_by_id = id WHERE deletion_requested_at IS NOT NULL")
