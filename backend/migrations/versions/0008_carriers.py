"""Phase 5B: carriers (transport firms) are remembered like suppliers; a reception sheet
names the carrier that brought the goods.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-15 22:10:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_partners_type", "partners", type_="check")
    op.create_check_constraint(
        "ck_partners_type", "partners", "type in ('recycler','supplier','carrier','other')"
    )
    op.add_column("receptions", sa.Column("carrier_id", sa.UUID()))
    op.create_foreign_key(
        "fk_receptions_carrier",
        "receptions",
        "partners",
        ["carrier_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint("fk_receptions_carrier", "receptions", type_="foreignkey")
    op.drop_column("receptions", "carrier_id")
    op.execute("UPDATE partners SET type = 'other' WHERE type = 'carrier'")
    op.drop_constraint("ck_partners_type", "partners", type_="check")
    op.create_check_constraint(
        "ck_partners_type", "partners", "type in ('recycler','supplier','other')"
    )
