"""Phase 4: gate (visitors, vehicle exceptions), property removals, guard shifts."""

import uuid
from datetime import date, datetime
from decimal import Decimal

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
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.identity import TimestampMixin
from app.models.operations import UUIDPK, _fk_user

# ---------------------------------------------------------------- gate (Module F)

VISIT_PURPOSES = ("delivery", "meeting", "service", "inspection", "interview", "other")
VISIT_AUTH = ("not_required", "pending", "authorized", "refused")
# visitor: anyone from outside (with ID photo); employee: own staff, recorded only when by car;
# truck: a goods vehicle - the guard confirms only the plate and the seal (reception does the rest)
VISIT_KINDS = ("visitor", "employee", "truck")


class Visitor(Base):
    """A person who visits. No biometrics. Since Phase 5B (owner's decision) the guard photographs
    the ID card at entry: the photo is an attachment readable only with `visitor.read_id`,
    deleted with the visitor data after the retention period (default 90 days)."""

    __tablename__ = "visitors"
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    company: Mapped[str | None] = mapped_column(String(160))
    id_document_last4: Mapped[str | None] = mapped_column(String(4))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = _fk_user()
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Visit(Base):
    __tablename__ = "visits"
    __table_args__ = (
        CheckConstraint(
            "purpose in (" + ",".join(f"'{p}'" for p in VISIT_PURPOSES) + ")",
            name="ck_visits_purpose",
        ),
        CheckConstraint(
            "authorization_status in (" + ",".join(f"'{a}'" for a in VISIT_AUTH) + ")",
            name="ck_visits_auth",
        ),
        CheckConstraint("exit_at IS NULL OR exit_at >= entry_at", name="ck_visits_exit_after"),
        CheckConstraint(
            "kind in (" + ",".join(f"'{k}'" for k in VISIT_KINDS) + ")", name="ck_visits_kind"
        ),
        CheckConstraint(
            "(kind = 'visitor' AND visitor_id IS NOT NULL)"
            " OR (kind = 'employee' AND employee_user_id IS NOT NULL"
            " AND vehicle_registration IS NOT NULL)"
            " OR (kind = 'truck' AND vehicle_registration IS NOT NULL)",
            name="ck_visits_who",
        ),
        Index(
            "ix_visits_inside", "entry_at", postgresql_where=text("exit_at IS NULL")
        ),  # "who is inside now"
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    kind: Mapped[str] = mapped_column(
        String(10), default="visitor", server_default="visitor", nullable=False
    )
    visitor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("visitors.id", ondelete="RESTRICT"), index=True
    )
    employee_user_id: Mapped[uuid.UUID | None] = _fk_user()
    # truck: seal number read by the guard at entry and at exit (if the truck has one)
    seal_in: Mapped[str | None] = mapped_column(String(40))
    seal_out: Mapped[str | None] = mapped_column(String(40))
    vehicle_registration: Mapped[str | None] = mapped_column(String(16))
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)
    host_user_id: Mapped[uuid.UUID | None] = _fk_user()
    entry_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entry_client_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    entry_guard_id: Mapped[uuid.UUID] = _fk_user(False)
    exit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_client_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    exit_guard_id: Mapped[uuid.UUID | None] = _fk_user()
    authorization_status: Mapped[str] = mapped_column(String(14), nullable=False)
    authorized_by: Mapped[uuid.UUID | None] = _fk_user()
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class VehicleAccessException(Base):
    """An employee's personal car may enter only with an approved, valid exception."""

    __tablename__ = "vehicle_access_exceptions"
    __table_args__ = (
        CheckConstraint(
            "status in ('pending','approved','rejected','revoked')", name="ck_vae_status"
        ),
        CheckConstraint(
            "approved_by IS NULL OR approved_by <> requested_by", name="ck_vae_not_self"
        ),
        CheckConstraint("valid_to >= valid_from", name="ck_vae_range"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    employee_user_id: Mapped[uuid.UUID] = _fk_user(False)
    vehicle_registration: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(10), default="pending", nullable=False)
    requested_by: Mapped[uuid.UUID] = _fk_user(False)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    approved_by: Mapped[uuid.UUID | None] = _fk_user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------- removals (Module G)

REMOVAL_STATUSES = (
    "draft",
    "pending_approval",
    "approved",
    "rejected",
    "completed",
    "cancelled",
)


class PropertyRemovalRequest(TimestampMixin, Base):
    __tablename__ = "property_removal_requests"
    __table_args__ = (
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in REMOVAL_STATUSES) + ")",
            name="ck_removal_status",
        ),
        CheckConstraint(
            "approved_by IS NULL OR approved_by <> requested_by", name="ck_removal_approver"
        ),
        CheckConstraint(
            "gate_checked_by IS NULL OR gate_checked_by <> requested_by", name="ck_removal_gate"
        ),
        CheckConstraint(
            "status <> 'completed' OR (approved_at IS NOT NULL AND gate_checked_at IS NOT NULL)",
            name="ck_removal_completed",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    requested_by: Mapped[uuid.UUID] = _fk_user(False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    destination: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = _fk_user()
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_comment: Mapped[str | None] = mapped_column(Text)
    gate_checked_by: Mapped[uuid.UUID | None] = _fk_user()
    gate_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gate_notes: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class PropertyRemovalItem(Base):
    __tablename__ = "property_removal_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="ck_removal_item_qty"),)
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK,
        ForeignKey("property_removal_requests.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(8), nullable=False)


# ---------------------------------------------------------------- guard shifts (Module H)

SHIFT_STATUSES = ("planned", "active", "completed", "missed", "cancelled")
LOG_KINDS = ("round", "observation", "gate_event", "handover", "other")


class SecurityPost(Base):
    __tablename__ = "security_posts"
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SecurityShift(Base):
    __tablename__ = "security_shifts"
    __table_args__ = (
        CheckConstraint(
            "status in (" + ",".join(f"'{s}'" for s in SHIFT_STATUSES) + ")",
            name="ck_shift_status",
        ),
        CheckConstraint("planned_end > planned_start", name="ck_shift_range"),
        CheckConstraint(
            "actual_end IS NULL OR actual_end >= actual_start", name="ck_shift_actual_range"
        ),
        Index("ix_shifts_post_start", "post_id", "planned_start"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUIDPK, primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("security_posts.id", ondelete="RESTRICT"), nullable=False
    )
    planned_user_id: Mapped[uuid.UUID] = _fk_user(False)
    planned_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    actual_user_id: Mapped[uuid.UUID | None] = _fk_user()
    actual_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    actual_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(10), default="planned", nullable=False)
    handover_from_shift_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDPK, ForeignKey("security_shifts.id", ondelete="RESTRICT")
    )
    handover_notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _fk_user(False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class SecurityLog(Base):
    """Guard journal. Append-only (enforced by a trigger)."""

    __tablename__ = "security_logs"
    __table_args__ = (
        CheckConstraint(
            "kind in (" + ",".join(f"'{k}'" for k in LOG_KINDS) + ")", name="ck_seclog_kind"
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    shift_id: Mapped[uuid.UUID] = mapped_column(
        UUIDPK, ForeignKey("security_shifts.id", ondelete="RESTRICT"), index=True, nullable=False
    )
    user_id: Mapped[uuid.UUID] = _fk_user(False)
    logged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp(), nullable=False
    )
    client_logged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
