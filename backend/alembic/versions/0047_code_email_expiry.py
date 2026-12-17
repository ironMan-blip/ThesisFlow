"""code emails expire: an unsent sign-up or reset code is dropped once the code stops working

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("email_outbox", sa.Column("expires_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("email_outbox", "expires_at")
