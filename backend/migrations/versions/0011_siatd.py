"""SIATD (national waste traceability) confirmation on reception sheets.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-23 15:30:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("receptions", sa.Column("siatd_code", sa.String(40), nullable=True))
    op.add_column(
        "receptions", sa.Column("siatd_confirmed_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "receptions",
        sa.Column("siatd_confirmed_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "receptions", sa.Column("siatd_warned_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_foreign_key(
        "fk_receptions_siatd_confirmed_by_users",
        "receptions",
        "users",
        ["siatd_confirmed_by"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_receptions_siatd_confirmed_by_users", "receptions", type_="foreignkey")
    for c in ("siatd_warned_at", "siatd_confirmed_by", "siatd_confirmed_at", "siatd_code"):
        op.drop_column("receptions", c)
