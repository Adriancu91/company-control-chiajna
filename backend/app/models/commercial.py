"""Phase 3: cargo lines, weighings (Module C) and commercial prices (Module D)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.identity import TimestampMixin

UUIDPK = UUID(as_uuid=True)
KG = Numeric(12, 2)


def _fk_user(nullable: bool = True):
    return mapped_column(UUIDPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=nullable)


class CargoCategory(TimestampMixin, Base):
    __tablename__ = "cargo_categories"
    __table_args__ = (
        CheckConstraint("default_unit in ('kg','t','buc')", name="ck_cat_unit"),
        CheckConstraint("kind in ('equipment','component','fraction','other')", name="ck_cat_kind"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name_ro: Mapped[str] = mapped_column(String(100), nullable=False)
    name_en: Mapped[str] = mapped_column(String(100), nullable=False)
    waste_code: Mapped[str | None] = mapped_column(String(16))
    product_code: Mapped[str | None] = mapped_column(String(32))
    # optional reference lot written on documents (e.g. the supplier's lot)
    ref_lot: Mapped[str | None] = mapped_column(String(40))
    default_unit: Mapped[str] = mapped_column(String(4), default="kg", nullable=False)
    # equipment (whole WEEE), component, fraction (treatment output), other
    kind: Mapped[str] = mapped_column(
        String(10), default="other", server_default="other", nullable=False
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


CARGO_STATUSES = ("draft", "submitted", "approved")


class CargoItem(TimestampMixin, Base):
    __tablename__ = "cargo_items"
    __table_args__ = (
        CheckConstraint("tare_weight >= 0", name="ck_cargo_tare_positive"),
        CheckConstraint("gross_weight >= tare_weight", name="ck_cargo_gross_ge_tare"),
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in CARGO_STATUSES) + ")",
            name="ck_cargo_status",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    transport_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("cargo_categories.id", ondelete="RESTRICT"), nullable=False
    )
    description: Mapped[str | None] = mapped_column(String(300))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    unit: Mapped[str] = mapped_column(String(4), default="kg", nullable=False)
    gross_weight: Mapped[Decimal | None] = mapped_column(KG)
    tare_weight: Mapped[Decimal | None] = mapped_column(KG)
    net_weight: Mapped[Decimal | None] = mapped_column(
        KG, Computed("gross_weight - tare_weight", persisted=True)
    )
    ticket_number: Mapped[str | None] = mapped_column(String(40))
    ticket_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("attachments.id", ondelete="RESTRICT")
    )
    responsible_user_id: Mapped[uuid.UUID] = _fk_user(False)
    status: Mapped[str] = mapped_column(String(12), default="draft", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    category: Mapped[CargoCategory] = relationship(lazy="joined")


class WeighingRecord(Base):
    """Every weight ever entered, append-only. Phase 3 has manual entries only:
    no scale integration is simulated (`source='scale'` is reserved for a real device)."""

    __tablename__ = "weighing_records"
    __table_args__ = (
        CheckConstraint("kind in ('gross','tare')", name="ck_weighing_kind"),
        CheckConstraint("source in ('manual','scale')", name="ck_weighing_source"),
        CheckConstraint("weight_kg >= 0", name="ck_weighing_positive"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    cargo_item_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("cargo_items.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(6), nullable=False)
    weight_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    source: Mapped[str] = mapped_column(String(8), default="manual", nullable=False)
    scale_device_id: Mapped[str | None] = mapped_column(String(64))
    ticket_number: Mapped[str | None] = mapped_column(String(40))
    ticket_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("attachments.id", ondelete="RESTRICT")
    )
    recorded_by: Mapped[uuid.UUID] = _fk_user(False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )


# ---------------------------------------------------------------- prices

PRICE_STATUSES = ("draft", "pending_approval", "approved", "rejected", "superseded")


class CommercialPrice(TimestampMixin, Base):
    """The price "sheet" for one partner and one cargo category."""

    __tablename__ = "commercial_prices"
    __table_args__ = (UniqueConstraint("partner_id", "category_id", name="uq_price_sheet"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    partner_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("partners.id", ondelete="RESTRICT"), nullable=False
    )
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("cargo_categories.id", ondelete="RESTRICT"), nullable=False
    )
    versions: Mapped[list["PriceVersion"]] = relationship(
        lazy="selectin", order_by="PriceVersion.version_no"
    )


class PriceVersion(Base):
    """Never updated after approval (DB trigger); a change is a new version."""

    __tablename__ = "price_versions"
    __table_args__ = (
        UniqueConstraint("commercial_price_id", "version_no", name="uq_price_version_no"),
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in PRICE_STATUSES) + ")",
            name="ck_price_status",
        ),
        CheckConstraint("price > 0", name="ck_price_positive"),
        CheckConstraint("unit in ('kg','t','buc')", name="ck_price_unit"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="ck_price_period"),
        CheckConstraint(
            "approved_by IS NULL OR approved_by <> negotiator_user_id", name="ck_price_not_self"
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    commercial_price_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("commercial_prices.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="RON", nullable=False)
    unit: Mapped[str] = mapped_column(String(4), default="kg", nullable=False)
    negotiated_at: Mapped[date] = mapped_column(Date, nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    negotiator_user_id: Mapped[uuid.UUID] = _fk_user(False)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False)
    approved_by: Mapped[uuid.UUID | None] = _fk_user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


SNAPSHOT_FLAGS = ("ok", "missing", "expired", "unapproved")


class TransportPriceSnapshot(Base):
    """The price applied to a cargo line, frozen when computed."""

    __tablename__ = "transport_price_snapshots"
    __table_args__ = (
        CheckConstraint(
            "flag in (" + ",".join(f"'{s}'" for s in SNAPSHOT_FLAGS) + ")",
            name="ck_snapshot_flag",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    transport_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    cargo_item_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("cargo_items.id", ondelete="RESTRICT"), nullable=False
    )
    price_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("price_versions.id", ondelete="RESTRICT")
    )
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 4))
    currency: Mapped[str | None] = mapped_column(String(3))
    unit: Mapped[str | None] = mapped_column(String(4))
    net_weight: Mapped[Decimal | None] = mapped_column(KG)
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    flag: Mapped[str] = mapped_column(String(12), nullable=False)
    computed_by: Mapped[uuid.UUID | None] = _fk_user()
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
