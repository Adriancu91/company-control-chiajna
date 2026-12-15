"""Phase 5B: category product code / reference lot, shipped lots, employee car visits

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-15 17:14:49
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

OLD_CATS = (
    "'seal_mismatch','seal_damaged','weight_discrepancy','missing_documents',"
    "'unauthorized_visitor','unauthorized_vehicle','unapproved_removal',"
    "'missing_delivery_verification','missing_shift'"
)


def upgrade() -> None:
    # a delivery that leaves with more than the stock shows raises a stock_shortage incident
    op.drop_constraint("ck_incidents_category", "incidents", type_="check")
    op.create_check_constraint(
        "ck_incidents_category", "incidents", f"category in ({OLD_CATS},'stock_shortage','other')"
    )
    op.add_column("cargo_categories", sa.Column("product_code", sa.String(length=32)))
    op.add_column("cargo_categories", sa.Column("ref_lot", sa.String(length=40)))

    op.add_column("stock_lots", sa.Column("shipped_transport_id", sa.UUID()))
    op.create_index(
        op.f("ix_stock_lots_shipped_transport_id"), "stock_lots", ["shipped_transport_id"]
    )
    op.create_foreign_key(
        "fk_stock_lots_shipped_transport",
        "stock_lots",
        "transports",
        ["shipped_transport_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.add_column(
        "visits",
        sa.Column("kind", sa.String(length=10), server_default="visitor", nullable=False),
    )
    op.add_column("visits", sa.Column("employee_user_id", sa.UUID()))
    op.alter_column("visits", "visitor_id", existing_type=sa.UUID(), nullable=True)
    op.create_foreign_key(
        "fk_visits_employee_user",
        "visits",
        "users",
        ["employee_user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint("ck_visits_kind", "visits", "kind in ('visitor','employee')")
    op.create_check_constraint(
        "ck_visits_who",
        "visits",
        "(kind = 'visitor' AND visitor_id IS NOT NULL)"
        " OR (kind = 'employee' AND employee_user_id IS NOT NULL"
        " AND vehicle_registration IS NOT NULL)",
    )


def downgrade() -> None:
    op.execute("UPDATE incidents SET category = 'other' WHERE category = 'stock_shortage'")
    op.drop_constraint("ck_incidents_category", "incidents", type_="check")
    op.create_check_constraint(
        "ck_incidents_category", "incidents", f"category in ({OLD_CATS},'other')"
    )
    op.drop_constraint("ck_visits_who", "visits", type_="check")
    op.drop_constraint("ck_visits_kind", "visits", type_="check")
    op.drop_constraint("fk_visits_employee_user", "visits", type_="foreignkey")
    op.execute("DELETE FROM visits WHERE visitor_id IS NULL")
    op.alter_column("visits", "visitor_id", existing_type=sa.UUID(), nullable=False)
    op.drop_column("visits", "employee_user_id")
    op.drop_column("visits", "kind")
    op.drop_constraint("fk_stock_lots_shipped_transport", "stock_lots", type_="foreignkey")
    op.drop_index(op.f("ix_stock_lots_shipped_transport_id"), table_name="stock_lots")
    op.drop_column("stock_lots", "shipped_transport_id")
    op.drop_column("cargo_categories", "ref_lot")
    op.drop_column("cargo_categories", "product_code")
