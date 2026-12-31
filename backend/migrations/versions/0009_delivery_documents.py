"""Phase 5C: company settings and delivery documents by destination (aviz, Anexa 3, CMR,
Anexa 7, loading list), with partner details printed on them.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23 09:00:00
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "org_settings",
        sa.Column("key", sa.String(length=40), primary_key=True),
        sa.Column("value", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("updated_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="RESTRICT")),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    for col in (
        sa.Column("address", sa.String(length=300)),
        sa.Column("country", sa.String(length=2), server_default="RO", nullable=False),
        sa.Column("reg_com", sa.String(length=40)),
        sa.Column("env_permit", sa.String(length=120)),
        sa.Column("contact", sa.String(length=200)),
    ):
        op.add_column("partners", col)
    op.add_column("partner_locations", sa.Column("country", sa.String(length=2)))
    op.add_column("partner_locations", sa.Column("recovery_operation", sa.String(length=8)))
    op.add_column("transports", sa.Column("carrier_partner_id", sa.UUID()))
    op.create_foreign_key(
        "fk_transports_carrier_partner",
        "transports",
        "partners",
        ["carrier_partner_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.add_column("transports", sa.Column("recovery_operation", sa.String(length=8)))
    op.create_table(
        "transport_documents",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column(
            "transport_id",
            sa.UUID(),
            sa.ForeignKey("transports.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("number", sa.String(length=30), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "issued_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind in ('aviz','anexa3','cmr','anexa7','loading_list')",
            name="ck_transport_documents_kind",
        ),
        sa.UniqueConstraint(
            "transport_id", "kind", "version", name="uq_transport_documents_version"
        ),
    )
    op.create_index(
        op.f("ix_transport_documents_transport_id"), "transport_documents", ["transport_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_transport_documents_transport_id"), table_name="transport_documents")
    op.drop_table("transport_documents")
    op.drop_column("transports", "recovery_operation")
    op.drop_constraint("fk_transports_carrier_partner", "transports", type_="foreignkey")
    op.drop_column("transports", "carrier_partner_id")
    op.drop_column("partner_locations", "recovery_operation")
    op.drop_column("partner_locations", "country")
    for col in ("contact", "env_permit", "reg_com", "country", "address"):
        op.drop_column("partners", col)
    op.drop_table("org_settings")
