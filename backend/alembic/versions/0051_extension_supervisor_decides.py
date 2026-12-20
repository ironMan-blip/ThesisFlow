"""Deadline extensions (F15): the supervisor's decision is final; the coordinator step and opinion flag go

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-20
"""
import sqlalchemy as sa
from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def _swap_state(labels: str, open_where: str) -> None:
    op.drop_index("uq_extension_requests_open", table_name="extension_requests")
    op.execute("ALTER TYPE extension_state RENAME TO extension_state_old")
    op.execute(f"CREATE TYPE extension_state AS ENUM ({labels})")
    op.execute("ALTER TABLE extension_requests ALTER COLUMN state TYPE extension_state USING state::text::extension_state")
    op.execute("DROP TYPE extension_state_old")
    op.create_index(
        "uq_extension_requests_open", "extension_requests", ["thesis_id"], unique=True, postgresql_where=sa.text(open_where),
    )


def upgrade():
    # A request waiting for the coordinator goes back to its supervisor, whose decision is now the final one.
    op.execute("UPDATE extension_requests SET state = 'supervisor', supervisor_note = '' WHERE state = 'coordinator'")
    op.drop_column("extension_requests", "supervisor_supports")
    _swap_state("'supervisor', 'approved', 'rejected', 'lapsed'", "state = 'supervisor'")


def downgrade():
    op.add_column("extension_requests", sa.Column("supervisor_supports", sa.Boolean()))
    op.execute("UPDATE extension_requests SET supervisor_supports = (state = 'approved') WHERE state IN ('approved', 'rejected')")
    _swap_state(
        "'supervisor', 'coordinator', 'approved', 'rejected', 'lapsed'", "state IN ('supervisor', 'coordinator')"
    )
