"""Phase 5A: the physical site (zones, containers, stock lots), reception sheets,
WEEE treatment (inputs -> output fractions, balance 0 kg) and the daily close."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.commercial import CargoCategory
from app.models.operations import UUIDPK, _fk_user

KG = Numeric(12, 2)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} in (" + ",".join(f"'{v}'" for v in values) + ")"


ZONE_KINDS = ("gate", "scale", "warehouse", "containers", "treatment", "office", "parking", "other")
CONTAINER_TYPES = ("bigbag", "pallet", "skip", "box", "container", "ibc")
LOT_STATUSES = ("available", "reserved", "blocked", "in_treatment", "consumed", "shipped")
# What is still physically on the site.
LOT_ON_SITE = ("available", "reserved", "blocked", "in_treatment")
LOT_SOURCES = ("reception", "treatment", "opening", "split")
DEDUCTION_KINDS = ("wood", "pallets", "packaging", "foil", "cardboard", "plastic", "water", "other")
RECEPTION_STATUSES = ("draft", "finalized", "cancelled")
TREATMENT_KINDS = ("dismantling", "retreatment", "sorting")
TREATMENT_OP_STATUSES = ("open", "closed", "cancelled")


def _fk(table: str, nullable: bool = True, index: bool = False):
    return mapped_column(
        UUIDPK, ForeignKey(f"{table}.id", ondelete="RESTRICT"), nullable=nullable, index=index
    )


class SiteZone(Base):
    __tablename__ = "site_zones"
    __table_args__ = (
        CheckConstraint(_in("kind", ZONE_KINDS), name="ck_zone_kind"),
        CheckConstraint("capacity_kg IS NULL OR capacity_kg > 0", name="ck_zone_capacity"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    capacity_kg: Mapped[Decimal | None] = mapped_column(KG)
    sort: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class StockContainer(Base):
    """A physical container (big-bag, pallet, skip...) with a printable QR code."""

    __tablename__ = "stock_containers"
    __table_args__ = (
        CheckConstraint(_in("ctype", CONTAINER_TYPES), name="ck_container_type"),
        CheckConstraint("tare_kg >= 0", name="ck_container_tare"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    ctype: Mapped[str] = mapped_column(String(10), nullable=False)
    tare_kg: Mapped[Decimal] = mapped_column(KG, default=0, nullable=False)
    zone_id: Mapped[uuid.UUID] = _fk("site_zones", False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StockLot(Base):
    __tablename__ = "stock_lots"
    __table_args__ = (
        CheckConstraint(_in("status", LOT_STATUSES), name="ck_lot_status"),
        CheckConstraint(_in("source", LOT_SOURCES), name="ck_lot_source"),
        CheckConstraint("kg > 0", name="ck_lot_kg_positive"),
        CheckConstraint("pieces IS NULL OR pieces >= 0", name="ck_lot_pieces"),
        Index("ix_lots_status_zone", "status", "zone_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    category_id: Mapped[uuid.UUID] = _fk("cargo_categories", False)
    kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    pieces: Mapped[int | None] = mapped_column(Integer)
    zone_id: Mapped[uuid.UUID] = _fk("site_zones", False)
    container_id: Mapped[uuid.UUID | None] = _fk("stock_containers", index=True)
    status: Mapped[str] = mapped_column(String(14), default="available", nullable=False)
    source: Mapped[str] = mapped_column(String(10), nullable=False)
    reception_id: Mapped[uuid.UUID | None] = _fk("receptions", index=True)
    from_treatment_op_id: Mapped[uuid.UUID | None] = _fk("treatment_ops", index=True)
    in_treatment_op_id: Mapped[uuid.UUID | None] = _fk("treatment_ops")
    parent_lot_id: Mapped[uuid.UUID | None] = _fk("stock_lots")
    # the outgoing transport that took this lot off the site
    shipped_transport_id: Mapped[uuid.UUID | None] = _fk("transports", index=True)
    status_note: Mapped[str | None] = mapped_column(Text)
    # opening stock typed in as an estimate; becomes exact once its zone is counted
    estimated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    category: Mapped[CargoCategory] = relationship(lazy="joined")


class StockCount(Base):
    """A count of one category in one zone: what the app said, what people found."""

    __tablename__ = "stock_counts"
    __table_args__ = (CheckConstraint("counted_kg >= 0", name="ck_count_kg"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    zone_id: Mapped[uuid.UUID] = _fk("site_zones", False)
    category_id: Mapped[uuid.UUID] = _fk("cargo_categories", False)
    system_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    counted_kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    counted_by: Mapped[uuid.UUID] = _fk_user(False)
    counted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class StockMove(Base):
    """History of every lot. Append-only (trigger)."""

    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    lot_id: Mapped[uuid.UUID] = _fk("stock_lots", False, index=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
    user_id: Mapped[uuid.UUID] = _fk_user(False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(14))
    to_status: Mapped[str | None] = mapped_column(String(14))
    from_zone_id: Mapped[uuid.UUID | None] = _fk("site_zones")
    to_zone_id: Mapped[uuid.UUID | None] = _fk("site_zones")
    kg_before: Mapped[Decimal | None] = mapped_column(KG)
    kg_after: Mapped[Decimal | None] = mapped_column(KG)
    ref: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(Text)


class Reception(Base):
    """Reception sheet (fișa de recepție): truck weighing, deductions, lines -> lots."""

    __tablename__ = "receptions"
    __table_args__ = (
        CheckConstraint(_in("status", RECEPTION_STATUSES), name="ck_reception_status"),
        CheckConstraint("gross_kg IS NULL OR gross_kg >= 0", name="ck_reception_gross"),
        CheckConstraint("tare_kg IS NULL OR tare_kg >= 0", name="ck_reception_tare"),
        CheckConstraint(
            "gross_kg IS NULL OR tare_kg IS NULL OR gross_kg >= tare_kg",
            name="ck_reception_gross_ge_tare",
        ),
        CheckConstraint("direction in ('in','out')", name="ck_reception_direction"),
        Index("ix_receptions_day", "day"),
        Index("ix_receptions_direction_status", "direction", "status"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    # in = goods unloaded here (reception); out = a truck loaded here (delivery load sheet)
    direction: Mapped[str] = mapped_column(String(3), default="in", server_default="in")
    # out: the office made the transport documents from this sheet
    docs_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    docs_done_by: Mapped[uuid.UUID | None] = _fk_user()
    partner_id: Mapped[uuid.UUID] = _fk("partners", False)
    # the transport firm that brought the goods (remembered for next time)
    carrier_id: Mapped[uuid.UUID | None] = _fk("partners")
    transport_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), unique=True
    )
    vehicle_plate: Mapped[str | None] = mapped_column(String(20))
    driver_name: Mapped[str | None] = mapped_column(String(120))
    gross_kg: Mapped[Decimal | None] = mapped_column(KG)
    tare_kg: Mapped[Decimal | None] = mapped_column(KG)
    deductions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    ticket_number: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(10), default="draft", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    diff_explanation: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finalized_by: Mapped[uuid.UUID | None] = _fk_user()
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    # SIATD (national waste traceability, AFM): receipt must be confirmed there within a deadline
    siatd_code: Mapped[str | None] = mapped_column(String(40))
    siatd_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    siatd_confirmed_by: Mapped[uuid.UUID | None] = _fk_user()
    siatd_warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class ReceptionLine(Base):
    __tablename__ = "reception_lines"
    __table_args__ = (
        CheckConstraint("kg > 0", name="ck_recline_kg"),
        CheckConstraint("pieces IS NULL OR pieces >= 0", name="ck_recline_pieces"),
        CheckConstraint(
            "container_type IS NULL OR " + _in("container_type", CONTAINER_TYPES),
            name="ck_recline_ctype",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    reception_id: Mapped[uuid.UUID] = _fk("receptions", False, index=True)
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    category_id: Mapped[uuid.UUID] = _fk("cargo_categories", False)
    kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    pieces: Mapped[int | None] = mapped_column(Integer)
    zone_id: Mapped[uuid.UUID | None] = _fk("site_zones")  # out: taken from wherever it is
    container_type: Mapped[str | None] = mapped_column(String(10))
    lot_id: Mapped[uuid.UUID | None] = _fk("stock_lots")
    # out: kg that were not in the app's stock when loaded (stock not counted in yet)
    short_kg: Mapped[Decimal | None] = mapped_column(KG)
    category: Mapped[CargoCategory] = relationship(lazy="joined")


class TreatmentSession(Base):
    """One working day of the treatment hall."""

    __tablename__ = "treatment_sessions"
    __table_args__ = (CheckConstraint("status in ('open','closed')", name="ck_tsession_status"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    day: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(6), default="open", nullable=False)
    opened_by: Mapped[uuid.UUID] = _fk_user(False)
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TreatmentOp(Base):
    __tablename__ = "treatment_ops"
    __table_args__ = (
        CheckConstraint(_in("kind", TREATMENT_KINDS), name="ck_top_kind"),
        CheckConstraint(_in("status", TREATMENT_OP_STATUSES), name="ck_top_status"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    session_id: Mapped[uuid.UUID] = _fk("treatment_sessions", False, index=True)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    zone_id: Mapped[uuid.UUID] = _fk("site_zones", False)
    status: Mapped[str] = mapped_column(String(10), default="open", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    closed_by: Mapped[uuid.UUID | None] = _fk_user()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class TreatmentInput(Base):
    __tablename__ = "treatment_inputs"
    __table_args__ = (CheckConstraint("kg > 0", name="ck_tin_kg"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    op_id: Mapped[uuid.UUID] = _fk("treatment_ops", False, index=True)
    lot_id: Mapped[uuid.UUID] = _fk("stock_lots", False)
    source_lot_id: Mapped[uuid.UUID] = _fk("stock_lots", False)
    kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    pieces: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TreatmentOutput(Base):
    __tablename__ = "treatment_outputs"
    __table_args__ = (
        CheckConstraint("kg > 0", name="ck_tout_kg"),
        CheckConstraint("pieces IS NULL OR pieces >= 0", name="ck_tout_pieces"),
        CheckConstraint(
            "container_type IS NULL OR " + _in("container_type", CONTAINER_TYPES),
            name="ck_tout_ctype",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    op_id: Mapped[uuid.UUID] = _fk("treatment_ops", False, index=True)
    category_id: Mapped[uuid.UUID] = _fk("cargo_categories", False)
    kg: Mapped[Decimal] = mapped_column(KG, nullable=False)
    pieces: Mapped[int | None] = mapped_column(Integer)
    zone_id: Mapped[uuid.UUID] = _fk("site_zones", False)
    container_type: Mapped[str | None] = mapped_column(String(10))
    lot_id: Mapped[uuid.UUID | None] = _fk("stock_lots")
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    category: Mapped[CargoCategory] = relationship(lazy="joined")


class SiteDayClose(Base):
    __tablename__ = "site_day_closes"
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    day: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    closed_by: Mapped[uuid.UUID] = _fk_user(False)
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
