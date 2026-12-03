"""email outbox rows without a notification, for a rejected sign-up (F14)

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

CHECK = "email_outbox_recipient_check"


def upgrade():
    op.alter_column("email_outbox", "notification_id", nullable=True)
    op.add_column("email_outbox", sa.Column("to_email", sa.String(255)))
    op.add_column("email_outbox", sa.Column("to_name", sa.String(200)))
    op.add_column("email_outbox", sa.Column("subject", sa.String(200)))
    op.create_check_constraint(CHECK, "email_outbox", "notification_id IS NOT NULL OR (to_email IS NOT NULL AND subject IS NOT NULL)")


def downgrade():
    op.execute("DELETE FROM email_outbox WHERE notification_id IS NULL")
    op.drop_constraint(CHECK, "email_outbox", type_="check")
    op.drop_column("email_outbox", "subject")
    op.drop_column("email_outbox", "to_name")
    op.drop_column("email_outbox", "to_email")
    op.alter_column("email_outbox", "notification_id", nullable=False)
