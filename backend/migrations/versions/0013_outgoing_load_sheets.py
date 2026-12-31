"""Outgoing load sheets: the same sheet as a reception, in the other direction.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-28 14:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "receptions",
        sa.Column("direction", sa.String(3), server_default="in", nullable=False),
    )
    op.create_check_constraint("ck_reception_direction", "receptions", "direction in ('in','out')")
    op.add_column(
        "receptions", sa.Column("docs_done_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "receptions", sa.Column("docs_done_by", postgresql.UUID(as_uuid=True), nullable=True)
    )
    op.create_foreign_key(
        "fk_receptions_docs_done_by_users",
        "receptions",
        "users",
        ["docs_done_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_receptions_direction_status", "receptions", ["direction", "status"])
    op.alter_column("reception_lines", "zone_id", existing_type=postgresql.UUID(), nullable=True)
    op.add_column("reception_lines", sa.Column("short_kg", sa.Numeric(12, 2), nullable=True))


def downgrade() -> None:
    op.drop_column("reception_lines", "short_kg")
    op.execute("DELETE FROM reception_lines WHERE zone_id IS NULL")
    op.alter_column("reception_lines", "zone_id", existing_type=postgresql.UUID(), nullable=False)
    op.drop_index("ix_receptions_direction_status", table_name="receptions")
    op.drop_constraint("fk_receptions_docs_done_by_users", "receptions", type_="foreignkey")
    op.drop_column("receptions", "docs_done_by")
    op.drop_column("receptions", "docs_done_at")
    op.drop_constraint("ck_reception_direction", "receptions", type_="check")
    op.drop_column("receptions", "direction")
