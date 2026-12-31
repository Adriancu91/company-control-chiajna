"""Existing stock brought in gradually: estimated opening lots and stock counts.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-23 16:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "stock_lots",
        sa.Column("estimated", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "stock_counts",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("zone_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("system_kg", sa.Numeric(12, 2), nullable=False),
        sa.Column("counted_kg", sa.Numeric(12, 2), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("counted_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "counted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("counted_kg >= 0", name="ck_count_kg"),
        sa.ForeignKeyConstraint(["zone_id"], ["site_zones.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["category_id"], ["cargo_categories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["counted_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_stock_counts_counted_at", "stock_counts", ["counted_at"])


def downgrade() -> None:
    op.drop_index("ix_stock_counts_counted_at", table_name="stock_counts")
    op.drop_table("stock_counts")
    op.drop_column("stock_lots", "estimated")
