"""sign-up email verification codes, and text for direct emails

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("verification_code_hash", sa.String(64)))
    op.add_column("users", sa.Column("verification_sent_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("verification_attempts", sa.Integer(), server_default="0", nullable=False))
    # Every account and waiting request so far counts as verified: it keeps its place, and its review window.
    op.execute("UPDATE users SET email_verified_at = created_at")
    op.add_column("email_outbox", sa.Column("body", sa.Text()))


def downgrade():
    # Requests still waiting for their code can't exist without these columns.
    op.execute("DELETE FROM users WHERE email_verified_at IS NULL AND NOT approved")
    op.drop_column("email_outbox", "body")
    op.drop_column("users", "verification_attempts")
    op.drop_column("users", "verification_sent_at")
    op.drop_column("users", "verification_code_hash")
    op.drop_column("users", "email_verified_at")
