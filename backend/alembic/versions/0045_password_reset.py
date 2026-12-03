"""forgot-password codes

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("reset_code_hash", sa.String(64)))
    op.add_column("users", sa.Column("reset_sent_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("reset_attempts", sa.Integer(), server_default="0", nullable=False))


def downgrade():
    op.drop_column("users", "reset_attempts")
    op.drop_column("users", "reset_sent_at")
    op.drop_column("users", "reset_code_hash")
