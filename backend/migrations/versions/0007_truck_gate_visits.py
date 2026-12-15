"""Phase 5B: goods trucks at the gate (plate + seal only)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-15 17:50:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

WHO_V6 = (
    "(kind = 'visitor' AND visitor_id IS NOT NULL)"
    " OR (kind = 'employee' AND employee_user_id IS NOT NULL"
    " AND vehicle_registration IS NOT NULL)"
)


def upgrade() -> None:
    op.add_column("visits", sa.Column("seal_in", sa.String(length=40)))
    op.add_column("visits", sa.Column("seal_out", sa.String(length=40)))
    op.drop_constraint("ck_visits_who", "visits", type_="check")
    op.drop_constraint("ck_visits_kind", "visits", type_="check")
    op.create_check_constraint(
        "ck_visits_kind", "visits", "kind in ('visitor','employee','truck')"
    )
    op.create_check_constraint(
        "ck_visits_who",
        "visits",
        WHO_V6 + " OR (kind = 'truck' AND vehicle_registration IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM visits WHERE kind = 'truck'")
    op.drop_constraint("ck_visits_who", "visits", type_="check")
    op.drop_constraint("ck_visits_kind", "visits", type_="check")
    op.create_check_constraint("ck_visits_kind", "visits", "kind in ('visitor','employee')")
    op.create_check_constraint("ck_visits_who", "visits", WHO_V6)
    op.drop_column("visits", "seal_out")
    op.drop_column("visits", "seal_in")
