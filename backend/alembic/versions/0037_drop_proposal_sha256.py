"""drop proposal_versions.sha256: written on every upload, never read (re-uploads are new versions, SRS F11)

Revision ID: 0037
Revises: 0036
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column("proposal_versions", "sha256")


def downgrade():
    op.add_column("proposal_versions", sa.Column("sha256", sa.String(64), nullable=True))
