"""supervisors' research interests and cached papers for supervisor suggestions (F10)

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("faculty_profiles", sa.Column("interests", sa.Text(), server_default="", nullable=False))
    op.add_column("faculty_profiles", sa.Column("openalex_author", sa.String(40)))
    op.add_column("faculty_profiles", sa.Column("synced_at", sa.DateTime(timezone=True)))
    op.add_column("faculty_profiles", sa.Column("sync_attempted_at", sa.DateTime(timezone=True)))
    op.add_column("faculty_profiles", sa.Column("sync_status", sa.String(10), server_default="none", nullable=False))
    op.add_column("faculty_profiles", sa.Column("sync_note", sa.String(120), server_default="", nullable=False))
    op.create_table(
        "faculty_papers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("faculty_id", sa.Integer(), sa.ForeignKey("faculty_profiles.user_id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_id", sa.String(255), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("abstract", sa.String(2000), server_default="", nullable=False),
        sa.Column("year", sa.Integer()),
        sa.Column("url", sa.String(500), server_default="", nullable=False),
        sa.UniqueConstraint("faculty_id", "source_id", name="uq_faculty_papers_paper"),
    )
    op.create_index("ix_faculty_papers_faculty_id", "faculty_papers", ["faculty_id"])


def downgrade():
    op.drop_index("ix_faculty_papers_faculty_id", table_name="faculty_papers")
    op.drop_table("faculty_papers")
    for column in ("sync_note", "sync_status", "sync_attempted_at", "synced_at", "openalex_author", "interests"):
        op.drop_column("faculty_profiles", column)
