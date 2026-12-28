"""Phase 4 API schemas: gate, property removals, guard shifts."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.operations.schemas import AttachmentOut, IncidentRef, Ref

Purpose = Literal["delivery", "meeting", "service", "inspection", "interview", "other"]

# ---------------------------------------------------------------- gate


class VisitorOut(BaseModel):
    id: uuid.UUID
    full_name: str
    company: str | None
    id_document_last4: str | None
    last_visit_at: datetime | None = None
    anonymized: bool = False


class VisitIn(BaseModel):
    # visitor: anyone from outside; employee: own staff, recorded only when they come by car
    kind: Literal["visitor", "employee", "truck"] = "visitor"
    employee_user_id: uuid.UUID | None = None
    seal_number: str | None = Field(default=None, max_length=40)
    visitor_id: uuid.UUID | None = None
    full_name: str | None = Field(default=None, min_length=3, max_length=160)
    company: str | None = Field(default=None, max_length=160)
    id_document_last4: str | None = Field(default=None, pattern=r"^[0-9A-Za-z]{4}$")
    purpose: Purpose = "other"
    host_user_id: uuid.UUID | None = None
    vehicle_registration: str | None = Field(default=None, max_length=16)
    notes: str | None = Field(default=None, max_length=2000)
    client_at: datetime | None = None

    @model_validator(mode="after")
    def _visitor_given(self) -> "VisitIn":
        if self.kind == "employee":
            if self.employee_user_id is None or not (self.vehicle_registration or "").strip():
                raise ValueError("an employee is recorded with the car registration")
        elif self.kind == "truck":
            if not (self.vehicle_registration or "").strip():
                raise ValueError("a truck is recorded with its registration")
        elif self.visitor_id is None and not self.full_name:
            raise ValueError("visitor_id or full_name is required")
        return self


class VisitExit(BaseModel):
    client_at: datetime | None = None
    # trucks: the seal read at the gate on the way out (if any)
    seal_number: str | None = Field(default=None, max_length=40)


class VisitDecision(BaseModel):
    decision: Literal["authorized", "refused"]
    comment: str | None = Field(default=None, max_length=2000)


class VisitOut(BaseModel):
    id: uuid.UUID
    code: str
    kind: str = "visitor"
    visitor: VisitorOut | None
    employee: Ref | None = None
    seal_in: str | None = None
    seal_out: str | None = None
    # display name: the visitor's or the employee's
    name: str = ""
    purpose: str
    host: Ref | None
    vehicle_registration: str | None
    entry_at: datetime
    entry_client_at: datetime | None
    entry_guard: Ref
    exit_at: datetime | None
    exit_client_at: datetime | None
    exit_guard: Ref | None
    authorization_status: str
    authorized_by: Ref | None
    authorized_at: datetime | None
    notes: str | None
    can_authorize: bool = False
    can_exit: bool = False
    incidents: list[IncidentRef] = Field(default_factory=list)
    # gate photos (ID card only as metadata: its content needs visitor.read_id)
    photos: list[AttachmentOut] = Field(default_factory=list)
    can_view_id: bool = False
    version: int


class VisitOptions(BaseModel):
    hosts: list[Ref]
    purposes: list[str]
    purposes_without_authorization: list[str]


class VehicleCheck(BaseModel):
    registration: str
    result: Literal["company_vehicle", "exception", "none"]
    detail: str | None = None
    valid_to: date | None = None


class VehicleExceptionIn(BaseModel):
    employee_user_id: uuid.UUID | None = None
    vehicle_registration: str = Field(min_length=4, max_length=16)
    reason: str = Field(min_length=5, max_length=2000)
    valid_from: date
    valid_to: date

    @model_validator(mode="after")
    def _range(self) -> "VehicleExceptionIn":
        if self.valid_to < self.valid_from:
            raise ValueError("valid_to must not be before valid_from")
        return self


class VehicleExceptionDecision(BaseModel):
    decision: Literal["approved", "rejected", "revoked"]
    comment: str | None = Field(default=None, max_length=2000)


class VehicleExceptionOut(BaseModel):
    id: uuid.UUID
    employee: Ref
    vehicle_registration: str
    reason: str
    valid_from: date
    valid_to: date
    status: str
    requested_by: Ref
    requested_at: datetime
    approved_by: Ref | None
    approved_at: datetime | None
    decision_comment: str | None
    can_decide: bool = False


# ---------------------------------------------------------------- removals


class RemovalItemIn(BaseModel):
    description: str = Field(min_length=2, max_length=300)
    quantity: Decimal = Field(gt=0, max_digits=12, decimal_places=3)
    unit: Literal["buc", "kg", "m", "l", "set"] = "buc"


class RemovalIn(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)
    destination: str | None = Field(default=None, max_length=200)
    items: list[RemovalItemIn] = Field(min_length=1, max_length=50)


class RemovalUpdate(RemovalIn):
    version: int


class RemovalDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=2000)
    version: int


class RemovalGateCheck(BaseModel):
    matches: bool
    notes: str | None = Field(default=None, max_length=2000)
    gate_photo_id: uuid.UUID | None = None
    version: int

    @model_validator(mode="after")
    def _notes_on_mismatch(self) -> "RemovalGateCheck":
        if not self.matches and not (self.notes and len(self.notes.strip()) >= 5):
            raise ValueError("describe what does not match")
        return self


class RemovalVersion(BaseModel):
    version: int


class RemovalItemOut(BaseModel):
    id: uuid.UUID
    description: str
    quantity: Decimal
    unit: str


class RemovalOut(BaseModel):
    id: uuid.UUID
    code: str
    status: str
    reason: str
    destination: str | None
    requested_by: Ref
    created_at: datetime
    submitted_at: datetime | None
    approved_by: Ref | None
    approved_at: datetime | None
    decision_comment: str | None
    gate_checked_by: Ref | None
    gate_checked_at: datetime | None
    gate_notes: str | None
    items: list[RemovalItemOut] = Field(default_factory=list)
    attachments: list[AttachmentOut] = Field(default_factory=list)
    incidents: list[IncidentRef] = Field(default_factory=list)
    actions: list[str] = Field(default_factory=list)
    version: int


# ---------------------------------------------------------------- shifts


class PostOut(BaseModel):
    id: uuid.UUID
    name: str
    active: bool


class PostIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


class ShiftIn(BaseModel):
    post_id: uuid.UUID
    planned_user_id: uuid.UUID
    planned_start: datetime
    planned_end: datetime

    @model_validator(mode="after")
    def _range(self) -> "ShiftIn":
        if self.planned_end <= self.planned_start:
            raise ValueError("planned_end must be after planned_start")
        if (self.planned_end - self.planned_start).total_seconds() > 16 * 3600:
            raise ValueError("a shift may last at most 16 hours")
        return self


class ShiftStart(BaseModel):
    handover_ack: bool = False


class ShiftEnd(BaseModel):
    handover_notes: str = Field(min_length=3, max_length=4000)
    version: int


class LogIn(BaseModel):
    kind: Literal["round", "observation", "gate_event", "other"]
    text: str = Field(min_length=2, max_length=4000)
    client_at: datetime | None = None


class LogOut(BaseModel):
    id: int
    kind: str
    text: str
    user: Ref
    logged_at: datetime
    client_logged_at: datetime | None


class ShiftOut(BaseModel):
    id: uuid.UUID
    post: PostOut
    planned_user: Ref
    planned_start: datetime
    planned_end: datetime
    actual_user: Ref | None
    actual_start: datetime | None
    actual_end: datetime | None
    status: str
    handover_notes: str | None
    previous_handover: str | None = None
    previous_guard: Ref | None = None
    logs: list[LogOut] = Field(default_factory=list)
    incidents: list[IncidentRef] = Field(default_factory=list)
    can_start: bool = False
    can_end: bool = False
    can_log: bool = False
    can_cancel: bool = False
    version: int


class GapOut(BaseModel):
    post: PostOut
    start: datetime
    end: datetime
    hours: float


class CoverageDay(BaseModel):
    day: date
    planned_hours: float
    actual_hours: float


class CoverageOut(BaseModel):
    start: datetime
    end: datetime
    total_hours: float
    planned_hours: float
    actual_hours: float
    planned_pct: float
    actual_pct: float
    days: list[CoverageDay]
    gaps: list[GapOut]


class ShiftOptions(BaseModel):
    posts: list[PostOut]
    guards: list[Ref]
