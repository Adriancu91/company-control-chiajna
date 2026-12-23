"""Phase 2: master data, transports, seals, approvals, deliveries, incidents, attachments."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.identity import TimestampMixin

UUIDPK = UUID(as_uuid=True)


def _fk_user(nullable: bool = True):
    return mapped_column(UUIDPK, ForeignKey("users.id", ondelete="RESTRICT"), nullable=nullable)


# ---------------------------------------------------------------- master data


class Partner(TimestampMixin, Base):
    __tablename__ = "partners"
    __table_args__ = (
        CheckConstraint(
            "type in ('recycler','supplier','carrier','other')", name="ck_partners_type"
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    tax_id: Mapped[str | None] = mapped_column(String(32))
    type: Mapped[str] = mapped_column(String(16), default="recycler", nullable=False)
    city: Mapped[str | None] = mapped_column(String(100))
    # details printed on delivery documents (aviz, Anexa 3, CMR, Anexa 7)
    address: Mapped[str | None] = mapped_column(String(300))
    country: Mapped[str] = mapped_column(
        String(2), default="RO", server_default="RO", nullable=False
    )
    reg_com: Mapped[str | None] = mapped_column(String(40))
    env_permit: Mapped[str | None] = mapped_column(String(120))
    contact: Mapped[str | None] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[uuid.UUID | None] = _fk_user()
    locations: Mapped[list["PartnerLocation"]] = relationship(
        back_populates="partner", lazy="selectin", order_by="PartnerLocation.name"
    )


class PartnerLocation(TimestampMixin, Base):
    __tablename__ = "partner_locations"
    __table_args__ = (UniqueConstraint("partner_id", "name", name="uq_partner_locations_name"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    partner_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("partners.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    address: Mapped[str | None] = mapped_column(String(300))
    # empty: same country as the partner; a delivery abroad needs CMR + Anexa 7
    country: Mapped[str | None] = mapped_column(String(2))
    recovery_operation: Mapped[str | None] = mapped_column(String(8))
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    partner: Mapped[Partner] = relationship(back_populates="locations")


class Vehicle(TimestampMixin, Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        CheckConstraint("kind in ('truck','trailer','van')", name="ck_vehicles_kind"),
        CheckConstraint("owner in ('company','partner','third_party')", name="ck_vehicles_owner"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    registration: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    owner: Mapped[str] = mapped_column(String(16), default="company", nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class CodeCounter(Base):
    """Readable yearly codes (TR-2027-0001, INC-2027-0001), allocated under a row lock."""

    __tablename__ = "code_counters"
    prefix: Mapped[str] = mapped_column(String(8), primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


# ---------------------------------------------------------------- files


class Attachment(Base):
    __tablename__ = "attachments"
    __table_args__ = (Index("ix_attachments_entity", "entity_type", "entity_id"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUIDPK, nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_backend: Mapped[str] = mapped_column(String(8), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    client_sha256: Mapped[str | None] = mapped_column(String(64))
    uploaded_by: Mapped[uuid.UUID] = _fk_user(False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    client_captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------------------------------------------------------------- transports

TRANSPORT_STATUSES = (
    "draft",
    "pending_documentation",
    "pending_price_approval",
    "pending_seal_verification",
    "pending_departure_approval",
    "approved_for_departure",
    "in_transit",
    "arrived",
    "reception_verification",
    "completed",
    "incident_reported",
    "cancelled",
)


class Transport(TimestampMixin, Base):
    __tablename__ = "transports"
    __table_args__ = (
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in TRANSPORT_STATUSES) + ")",
            name="ck_transports_status",
        ),
        CheckConstraint("direction in ('outgoing','incoming')", name="ck_transports_direction"),
        Index("ix_transports_status_scheduled", "status", "scheduled_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    direction: Mapped[str] = mapped_column(String(10), default="outgoing", nullable=False)
    transport_type: Mapped[str | None] = mapped_column(String(40))
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    partner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("partners.id", ondelete="RESTRICT"), index=True
    )
    destination_location_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("partner_locations.id", ondelete="RESTRICT")
    )
    truck_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("vehicles.id", ondelete="RESTRICT")
    )
    trailer_vehicle_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("vehicles.id", ondelete="RESTRICT")
    )
    driver_user_id: Mapped[uuid.UUID | None] = _fk_user()
    responsible_user_id: Mapped[uuid.UUID | None] = _fk_user()
    delivery_rep_user_id: Mapped[uuid.UUID | None] = _fk_user()
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    # carrier when not our own trucks, and the recovery operation at destination (R4, R12...)
    carrier_partner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("partners.id", ondelete="RESTRICT")
    )
    recovery_operation: Mapped[str | None] = mapped_column(String(8))
    estimated_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    currency: Mapped[str | None] = mapped_column(String(3))
    notes: Mapped[str | None] = mapped_column(Text)
    documentation_submitted_by: Mapped[uuid.UUID | None] = _fk_user()
    # Set when the documentation is approved; the price check may still hold the transport.
    documentation_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    partner: Mapped[Partner | None] = relationship(foreign_keys=[partner_id], lazy="joined")
    destination: Mapped[PartnerLocation | None] = relationship(lazy="joined")
    truck: Mapped[Vehicle | None] = relationship(foreign_keys=[truck_vehicle_id], lazy="joined")
    trailer: Mapped[Vehicle | None] = relationship(foreign_keys=[trailer_vehicle_id], lazy="joined")
    seals: Mapped[list["Seal"]] = relationship(
        back_populates="transport", lazy="selectin", order_by="Seal.created_at"
    )


class TransportStatusHistory(Base):
    __tablename__ = "transport_status_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    transport_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by: Mapped[uuid.UUID | None] = _fk_user()
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
    reason: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- seals

SEAL_STATUSES = (
    "installed",
    "verified_origin",
    "verified_destination",
    "mismatch",
    "damaged",
    "replaced",
)


class Seal(TimestampMixin, Base):
    __tablename__ = "seals"
    __table_args__ = (
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in SEAL_STATUSES) + ")",
            name="ck_seals_status",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    transport_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    # A seal number can never be reused anywhere in the system.
    seal_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    installed_by: Mapped[uuid.UUID] = _fk_user(False)
    installed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    photo_attachment_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("attachments.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(24), default="installed", nullable=False)
    transport: Mapped[Transport] = relationship(back_populates="seals")
    verifications: Mapped[list["SealVerification"]] = relationship(
        lazy="selectin", order_by="SealVerification.verified_at"
    )


class SealVerification(Base):
    __tablename__ = "seal_verifications"
    __table_args__ = (
        CheckConstraint("stage in ('origin','destination')", name="ck_seal_verif_stage"),
        CheckConstraint("integrity in ('intact','damaged')", name="ck_seal_verif_integrity"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    seal_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("seals.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    stage: Mapped[str] = mapped_column(String(12), nullable=False)
    verified_by: Mapped[uuid.UUID] = _fk_user(False)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
    observed_number: Mapped[str] = mapped_column(String(40), nullable=False)
    number_matches: Mapped[bool] = mapped_column(Boolean, nullable=False)
    integrity: Mapped[str] = mapped_column(String(8), nullable=False)
    photo_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("attachments.id", ondelete="RESTRICT")
    )
    notes: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- approvals


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(
            "approval_type in ('documentation','price','departure','property_removal',"
            "'incident_closure','visitor_exception')",
            name="ck_approvals_type",
        ),
        CheckConstraint("decision in ('pending','approved','rejected')", name="ck_approvals_dec"),
        CheckConstraint(
            "decided_by IS NULL OR decided_by <> requested_by", name="ck_approvals_not_self"
        ),
        Index("ix_approvals_entity", "entity_type", "entity_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUIDPK, nullable=False)
    approval_type: Mapped[str] = mapped_column(String(24), nullable=False)
    requested_by: Mapped[uuid.UUID | None] = _fk_user()
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    decided_by: Mapped[uuid.UUID | None] = _fk_user()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str] = mapped_column(String(10), default="pending", nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- deliveries


class Delivery(Base):
    __tablename__ = "deliveries"
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    transport_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    announced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    announced_by: Mapped[uuid.UUID] = _fk_user(False)
    expected_arrival_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_confirmed_by: Mapped[uuid.UUID | None] = _fk_user()


class DeliveryVerification(Base):
    __tablename__ = "delivery_verifications"
    __table_args__ = (
        CheckConstraint("result in ('confirmed','discrepancy')", name="ck_delivery_verif_result"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    delivery_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("deliveries.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    verified_by: Mapped[uuid.UUID] = _fk_user(False)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
    seal_ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    quantities_ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Phase 3: weight received at destination vs. net weight loaded at origin (kg).
    received_net_weight: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    expected_net_weight: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    difference_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    difference_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    ticket_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("attachments.id", ondelete="RESTRICT")
    )
    notes: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str] = mapped_column(String(12), nullable=False)


# ---------------------------------------------------------------- incidents

INCIDENT_CATEGORIES = (
    "seal_mismatch",
    "seal_damaged",
    "weight_discrepancy",
    "missing_documents",
    "unauthorized_visitor",
    "unauthorized_vehicle",
    "unapproved_removal",
    "missing_delivery_verification",
    "missing_shift",
    "stock_shortage",
    "other",
)
INCIDENT_STATUSES = ("open", "under_investigation", "awaiting_approval", "resolved", "closed")


class Incident(TimestampMixin, Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(
            "category in (" + ",".join(f"'{c}'" for c in INCIDENT_CATEGORIES) + ")",
            name="ck_incidents_category",
        ),
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in INCIDENT_STATUSES) + ")",
            name="ck_incidents_status",
        ),
        CheckConstraint("severity in ('low','medium','high')", name="ck_incidents_severity"),
        Index("ix_incidents_source", "source_entity_type", "source_entity_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(8), default="high", nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source_entity_type: Mapped[str | None] = mapped_column(String(32))
    source_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUIDPK)
    auto_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # NULL = raised by the system (scheduled checks), not by a person.
    reported_by: Mapped[uuid.UUID | None] = _fk_user()
    responsible_user_id: Mapped[uuid.UUID | None] = _fk_user()
    # Phase 4: investigation workflow (investigator != reporter/responsible).
    investigator_user_id: Mapped[uuid.UUID | None] = _fk_user()
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False, index=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    closed_by: Mapped[uuid.UUID | None] = _fk_user()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class IncidentStatusHistory(Base):
    __tablename__ = "incident_status_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("incidents.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str] = mapped_column(String(24), nullable=False)
    changed_by: Mapped[uuid.UUID | None] = _fk_user()
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- offline sync


class IdempotencyKey(Base):
    """Replays of a queued offline request return the first response instead of acting twice."""

    __tablename__ = "idempotency_keys"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ---------------------------------------------------------------- settings and delivery documents


class OrgSetting(Base):
    """Company and work point details (name, tax ID, permits...), entered on the server by an
    administrator: real company data never lives in the code."""

    __tablename__ = "org_settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = _fk_user()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


DOCUMENT_KINDS = ("aviz", "anexa3", "cmr", "anexa7", "loading_list")


class TransportDocument(Base):
    """One issue of a delivery document. The number stays the same for a transport and kind;
    each reissue is a new version with the data frozen at that moment (reprints are identical)."""

    __tablename__ = "transport_documents"
    __table_args__ = (
        CheckConstraint(
            "kind in (" + ",".join(f"'{k}'" for k in DOCUMENT_KINDS) + ")",
            name="ck_transport_documents_kind",
        ),
        UniqueConstraint("transport_id", "kind", "version", name="uq_transport_documents_version"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    transport_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("transports.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    number: Mapped[str] = mapped_column(String(30), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    issued_by: Mapped[uuid.UUID] = _fk_user(False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
