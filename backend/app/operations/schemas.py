import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- master data


class LocationIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    address: str | None = Field(default=None, max_length=300)


class LocationOut(LocationIn):
    id: uuid.UUID
    active: bool


class PartnerIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    tax_id: str | None = Field(default=None, max_length=32)
    type: Literal["recycler", "supplier", "other"] = "recycler"
    city: str | None = Field(default=None, max_length=100)
    locations: list[LocationIn] = Field(default_factory=list, max_length=20)


class PartnerOut(BaseModel):
    id: uuid.UUID
    name: str
    tax_id: str | None
    type: str
    city: str | None
    active: bool
    locations: list[LocationOut]


class VehicleIn(BaseModel):
    registration: str = Field(min_length=4, max_length=16)
    kind: Literal["truck", "trailer", "van"]
    owner: Literal["company", "partner", "third_party"] = "company"


class VehicleOut(BaseModel):
    id: uuid.UUID
    registration: str
    kind: str
    owner: str
    active: bool


class PersonOut(BaseModel):
    id: uuid.UUID
    full_name: str
    roles: list[str]


class TransportOptions(BaseModel):
    partners: list[PartnerOut]
    vehicles: list[VehicleOut]
    drivers: list[PersonOut]
    delivery_reps: list[PersonOut]
    responsibles: list[PersonOut]


# ---------------------------------------------------------------- attachments


class AttachmentOut(BaseModel):
    id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    purpose: str
    mime_type: str
    size_bytes: int
    sha256: str
    original_filename: str | None
    uploaded_by: uuid.UUID
    uploaded_by_name: str | None = None
    uploaded_at: datetime
    client_captured_at: datetime | None


# ---------------------------------------------------------------- transports


class TransportCreate(BaseModel):
    scheduled_at: datetime
    direction: Literal["outgoing", "incoming"] = "outgoing"
    transport_type: str | None = Field(default=None, max_length=40)
    partner_id: uuid.UUID | None = None
    destination_location_id: uuid.UUID | None = None
    truck_vehicle_id: uuid.UUID | None = None
    trailer_vehicle_id: uuid.UUID | None = None
    driver_user_id: uuid.UUID | None = None
    responsible_user_id: uuid.UUID | None = None
    delivery_rep_user_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class TransportUpdate(TransportCreate):
    version: int


class Reason(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = Field(default=None, max_length=1000)


class SealCreate(BaseModel):
    seal_number: str = Field(min_length=3, max_length=40)
    photo_attachment_id: uuid.UUID


class SealCheck(BaseModel):
    observed_number: str = Field(min_length=1, max_length=40)
    integrity: Literal["intact", "damaged"]
    photo_attachment_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class GateExit(BaseModel):
    registration: str = Field(min_length=4, max_length=16)


class DeliveryAnnounce(BaseModel):
    expected_arrival_at: datetime | None = None


class DestinationCheck(BaseModel):
    observed_seal_number: str = Field(min_length=1, max_length=40)
    integrity: Literal["intact", "damaged"]
    photo_attachment_id: uuid.UUID
    quantities_ok: bool
    notes: str | None = Field(default=None, max_length=1000)


class Ref(BaseModel):
    id: uuid.UUID
    name: str


class SealVerificationOut(BaseModel):
    stage: str
    verified_by: Ref
    verified_at: datetime
    observed_number: str | None
    number_matches: bool
    integrity: str
    photo_attachment_id: uuid.UUID | None
    notes: str | None


class SealOut(BaseModel):
    id: uuid.UUID
    seal_number: str | None  # hidden from people who must read it physically
    status: str
    installed_by: Ref
    installed_at: datetime
    photo_attachment_id: uuid.UUID
    verifications: list[SealVerificationOut]


class HistoryOut(BaseModel):
    from_status: str | None
    to_status: str
    changed_by: Ref | None
    changed_at: datetime
    reason: str | None


class ApprovalOut(BaseModel):
    id: uuid.UUID
    approval_type: str
    requested_by: Ref | None
    requested_at: datetime
    decided_by: Ref | None
    decided_at: datetime | None
    decision: str
    comment: str | None


class DeliveryOut(BaseModel):
    announced_at: datetime
    announced_by: Ref
    expected_arrival_at: datetime | None
    arrived_at: datetime | None
    verification: "DeliveryVerificationOut | None"


class DeliveryVerificationOut(BaseModel):
    verified_by: Ref
    verified_at: datetime
    seal_ok: bool
    quantities_ok: bool
    result: str
    notes: str | None


class IncidentRef(BaseModel):
    id: uuid.UUID
    code: str
    category: str
    status: str


class TransportSummary(BaseModel):
    id: uuid.UUID
    code: str
    status: str
    direction: str
    scheduled_at: datetime
    partner: str | None
    destination: str | None
    truck: str | None
    trailer: str | None
    driver: Ref | None
    delivery_rep: Ref | None
    responsible: Ref | None
    open_incidents: int
    version: int


class TransportDetail(TransportSummary):
    transport_type: str | None
    partner_id: uuid.UUID | None
    destination_location_id: uuid.UUID | None
    truck_vehicle_id: uuid.UUID | None
    trailer_vehicle_id: uuid.UUID | None
    notes: str | None
    created_by: Ref
    created_at: datetime
    estimated_value: Decimal | None = None
    currency: str | None = None
    seals: list[SealOut]
    history: list[HistoryOut]
    approvals: list[ApprovalOut]
    attachments: list[AttachmentOut]
    delivery: DeliveryOut | None
    incidents: list[IncidentRef]
    actions: list[str]


# ---------------------------------------------------------------- incidents


class IncidentCreate(BaseModel):
    category: Literal[
        "seal_mismatch",
        "seal_damaged",
        "weight_discrepancy",
        "missing_documents",
        "unauthorized_visitor",
        "unauthorized_vehicle",
        "unapproved_removal",
        "missing_delivery_verification",
        "missing_shift",
        "other",
    ] = "other"
    severity: Literal["low", "medium", "high"] = "medium"
    description: str = Field(min_length=5, max_length=4000)
    transport_id: uuid.UUID | None = None


class IncidentClose(BaseModel):
    resolution_notes: str = Field(min_length=5, max_length=4000)
    version: int


class IncidentHistoryOut(BaseModel):
    from_status: str | None
    to_status: str
    changed_by: Ref | None
    changed_at: datetime
    note: str | None


class IncidentOut(BaseModel):
    id: uuid.UUID
    code: str
    category: str
    severity: str
    description: str
    status: str
    auto_generated: bool
    source_entity_type: str | None
    source_entity_id: uuid.UUID | None
    source_code: str | None
    reported_by: Ref
    created_at: datetime
    resolution_notes: str | None
    closed_by: Ref | None
    closed_at: datetime | None
    history: list[IncidentHistoryOut] = Field(default_factory=list)
    attachments: list[AttachmentOut] = Field(default_factory=list)
    can_close: bool = False
    version: int


DeliveryOut.model_rebuild()
