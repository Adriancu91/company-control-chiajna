"""Schemas for Phase 5A: site zones, containers, stock lots, receptions, treatment, day close."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.operations.schemas import Ref

ZoneKind = Literal[
    "gate", "scale", "warehouse", "containers", "treatment", "office", "parking", "other"
]
ContainerType = Literal["bigbag", "pallet", "skip", "box", "container", "ibc"]
LotStatus = Literal["available", "reserved", "blocked", "in_treatment", "consumed", "shipped"]
DeductionKind = Literal[
    "wood", "pallets", "packaging", "foil", "cardboard", "plastic", "water", "other"
]
TreatmentKind = Literal["dismantling", "retreatment", "sorting"]


class ZoneIn(BaseModel):
    code: str = Field(min_length=1, max_length=20, pattern=r"^[A-Z0-9_-]+$")
    name: str = Field(min_length=1, max_length=100)
    kind: ZoneKind
    capacity_kg: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    sort: int = 0
    active: bool = True


class ZoneOut(ZoneIn):
    id: uuid.UUID
    lots: int = 0
    kg: Decimal = Decimal(0)
    containers: int = 0


class ContainerIn(BaseModel):
    ctype: ContainerType
    tare_kg: Decimal = Field(default=Decimal(0), ge=0, max_digits=12, decimal_places=2)
    zone_id: uuid.UUID


class ContainerOut(BaseModel):
    id: uuid.UUID
    code: str
    ctype: str
    tare_kg: Decimal
    zone: Ref
    active: bool
    lots: int
    kg: Decimal


class CategoryRef(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    kind: str
    waste_code: str | None = None
    product_code: str | None = None
    ref_lot: str | None = None


class LotOut(BaseModel):
    id: uuid.UUID
    code: str
    category: CategoryRef
    kg: Decimal
    pieces: int | None
    zone: Ref
    container: Ref | None
    status: str
    source: str
    source_code: str | None
    parent: Ref | None
    status_note: str | None
    estimated: bool = False
    created_at: datetime
    created_by: Ref
    version: int


class MoveOut(BaseModel):
    at: datetime
    user: Ref
    action: str
    from_status: str | None
    to_status: str | None
    from_zone: str | None
    to_zone: str | None
    kg_before: Decimal | None
    kg_after: Decimal | None
    ref: str | None
    reason: str | None


class LotDetail(LotOut):
    moves: list[MoveOut]
    children: list[Ref]


class LotAction(BaseModel):
    action: Literal["move", "reserve", "release", "block", "unblock"]
    zone_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)
    version: int


class StockGroup(BaseModel):
    category: CategoryRef
    kg: Decimal
    lots: int
    available_kg: Decimal
    reserved_kg: Decimal
    blocked_kg: Decimal
    in_treatment_kg: Decimal


class OriginLine(BaseModel):
    """Where part of a category's stock came from: one purchase (reception) or one treatment."""

    source: str  # reception | treatment | opening
    label: str | None  # supplier, or the kind of treatment
    code: str | None  # reception sheet or treatment operation number
    doc_id: uuid.UUID | None
    day: date | None
    input_lots: list[str]  # for a treatment: the lots that went in
    kg: Decimal
    lots: list[Ref]


class CategoryOrigin(BaseModel):
    category: CategoryRef
    kg: Decimal
    lines: list[OriginLine]


class StockSummary(BaseModel):
    total_kg: Decimal  # usable: available + reserved
    lots: int
    # out of stock until resolved: blocked lots and lots in an unfinished treatment
    blocked_kg: Decimal = Decimal(0)
    blocked_lots: int = 0
    estimated_kg: Decimal = Decimal(0)  # opening stock not counted yet
    by_kind: dict[str, Decimal]
    groups: list[StockGroup]
    zones: list[ZoneOut]


class StockDay(BaseModel):
    day: date
    kg: Decimal  # usable stock at the end of the day (now, for today)


class StockMoveLine(BaseModel):
    """One line of the movements tab: what happened to which lot."""

    id: int
    at: datetime
    who: str
    action: str
    to_status: str | None
    lot_id: uuid.UUID
    lot_code: str
    category: str
    kg_before: Decimal | None
    kg: Decimal  # kg the lot had after this movement
    ref: str | None


# ---------------------------------------------------------------- receptions


class Deduction(BaseModel):
    kind: DeductionKind
    kg: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class ReceptionLineIn(BaseModel):
    category_id: uuid.UUID
    kg: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    pieces: int | None = Field(default=None, ge=0)
    zone_id: uuid.UUID | None = None  # required when goods come in; out takes the oldest lots
    container_type: ContainerType | None = None


class ReceptionIn(BaseModel):
    direction: Literal["in", "out"] = "in"
    partner_id: uuid.UUID
    carrier_id: uuid.UUID | None = None
    transport_id: uuid.UUID | None = None
    vehicle_plate: str | None = Field(default=None, max_length=20)
    driver_name: str | None = Field(default=None, max_length=120)
    gross_kg: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    tare_kg: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    ticket_number: str | None = Field(default=None, max_length=40)
    deductions: list[Deduction] = Field(default_factory=list, max_length=20)
    lines: list[ReceptionLineIn] = Field(default_factory=list, max_length=100)
    notes: str | None = Field(default=None, max_length=2000)


class ReceptionUpdate(ReceptionIn):
    version: int


class ReceptionFinalize(BaseModel):
    version: int
    diff_explanation: str | None = Field(default=None, max_length=2000)


class ReceptionCancel(BaseModel):
    version: int
    reason: str = Field(min_length=3, max_length=1000)


class ReceptionLineOut(BaseModel):
    id: uuid.UUID
    line_no: int
    category: CategoryRef
    kg: Decimal
    pieces: int | None
    zone: Ref | None
    container_type: str | None
    lot: Ref | None
    short_kg: Decimal | None = None


class WeighCheck(BaseModel):
    truck_net_kg: Decimal | None
    lines_kg: Decimal
    deductions_kg: Decimal
    diff_kg: Decimal | None
    limit_kg: Decimal | None
    ok: bool


class ReceptionOut(BaseModel):
    id: uuid.UUID
    code: str
    day: date
    status: str
    partner: Ref
    carrier: Ref | None = None
    transport: Ref | None
    vehicle_plate: str | None
    driver_name: str | None
    gross_kg: Decimal | None
    tare_kg: Decimal | None
    ticket_number: str | None
    deductions: list[Deduction]
    lines: list[ReceptionLineOut]
    notes: str | None
    diff_explanation: str | None
    check: WeighCheck
    blocking: list[str]
    warnings: list[str] = []
    created_by: Ref
    created_at: datetime
    finalized_by: Ref | None
    finalized_at: datetime | None
    cancel_reason: str | None
    attachments: list[Any]
    incidents: list[Any]
    actions: list[str]
    siatd: Any = None
    direction: str = "in"
    docs_done_at: datetime | None = None
    docs_done_by: Ref | None = None
    photos_missing: list[str] = Field(default_factory=list)
    version: int


class RecentVehicle(BaseModel):
    """A truck that came before: plate, driver and carrier are offered again."""

    plate: str
    driver_name: str | None
    carrier_id: uuid.UUID | None
    partner_id: uuid.UUID


class ReceptionOptions(BaseModel):
    partners: list[Ref]
    carriers: list[Ref] = Field(default_factory=list)
    recent_vehicles: list[RecentVehicle] = Field(default_factory=list)
    transports: list[Ref]
    categories: list[CategoryRef]
    zones: list[Ref]
    default_zone_id: uuid.UUID | None
    stock_kg: dict[str, Decimal] = Field(default_factory=dict)  # usable kg per category id


# ---------------------------------------------------------------- treatment


class TreatmentOpIn(BaseModel):
    kind: TreatmentKind
    zone_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=2000)


class TreatmentInputIn(BaseModel):
    """From a given lot, or by category ("stock without lot": oldest lots first, kg required)."""

    lot_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    kg: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    pieces: int | None = Field(default=None, ge=0)
    version: int

    @model_validator(mode="after")
    def _source(self) -> "TreatmentInputIn":
        if (self.lot_id is None) == (self.category_id is None):
            raise ValueError("give either lot_id or category_id")
        if self.category_id is not None and self.kg is None:
            raise ValueError("kg is required when taking by category")
        return self


class TreatmentOutputIn(BaseModel):
    category_id: uuid.UUID
    kg: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    pieces: int | None = Field(default=None, ge=0)
    zone_id: uuid.UUID
    container_type: ContainerType | None = None
    version: int


class OpVersion(BaseModel):
    version: int


class OpCancel(BaseModel):
    version: int
    reason: str = Field(min_length=3, max_length=1000)


class TreatmentInputOut(BaseModel):
    id: uuid.UUID
    lot: Ref
    source_lot: Ref
    category: CategoryRef
    kg: Decimal
    pieces: int | None


class TreatmentOutputOut(BaseModel):
    id: uuid.UUID
    category: CategoryRef
    kg: Decimal
    pieces: int | None
    pct: Decimal
    zone: Ref
    container_type: str | None
    lot: Ref | None


class Balance(BaseModel):
    in_kg: Decimal
    out_kg: Decimal
    rest_kg: Decimal
    ok: bool


class TreatmentOpOut(BaseModel):
    id: uuid.UUID
    code: str
    day: date
    kind: str
    status: str
    zone: Ref
    notes: str | None
    inputs: list[TreatmentInputOut]
    outputs: list[TreatmentOutputOut]
    balance: Balance
    blocking: list[str]
    warnings: list[str] = []
    created_by: Ref
    created_at: datetime
    closed_by: Ref | None
    closed_at: datetime | None
    cancel_reason: str | None
    actions: list[str]
    version: int


class CategoryStock(BaseModel):
    category: CategoryRef
    kg: Decimal
    lots: int


class TreatmentOptions(BaseModel):
    today: date
    day_closed: bool
    input_lots: list[LotOut]
    # "stock without lot": what can be taken by category (oldest lots first)
    input_categories: list[CategoryStock] = Field(default_factory=list)
    fractions: list[CategoryRef]
    zones: list[Ref]
    treatment_zone_id: uuid.UUID | None


# ---------------------------------------------------------------- site board, journal, day


class NowVisit(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    company: str | None
    entry_at: datetime
    authorization: str


class NowTransport(BaseModel):
    id: uuid.UUID
    code: str
    status: str
    direction: str
    plate: str | None


class NowShift(BaseModel):
    id: uuid.UUID
    post: str
    guard: str
    since: datetime | None
    until: datetime


class NowIncident(BaseModel):
    id: uuid.UUID
    code: str
    category: str
    severity: str
    status: str


class NowOp(BaseModel):
    id: uuid.UUID
    code: str
    kind: str
    in_kg: Decimal
    out_kg: Decimal


class SiteNow(BaseModel):
    at: datetime
    today: date
    day_closed: bool
    visitors: list[NowVisit]
    transports: list[NowTransport]
    shift: NowShift | None
    incidents: list[NowIncident]
    zones: list[ZoneOut]
    stock_kg: Decimal
    blocked_lots: int
    open_ops: list[NowOp]
    draft_receptions: list[Ref]
    alerts: int


class JournalEntry(BaseModel):
    at: datetime
    who: str | None
    kind: str
    action: str
    code: str | None
    entity_type: str
    entity_id: str | None
    details: dict[str, Any] | None


class Alert(BaseModel):
    kind: str
    severity: Literal["high", "medium", "low"]
    title: str
    code: str | None = None
    entity_type: str | None = None
    entity_id: str | None = None
    due: date | None = None
    days_left: int | None = None


class DayStatus(BaseModel):
    day: date
    closed: bool
    closed_by: Ref | None
    closed_at: datetime | None
    notes: str | None
    blocking: list[str]
    summary: dict[str, Any]


class DayCloseIn(BaseModel):
    notes: str | None = Field(default=None, max_length=2000)


class QuickPartnerIn(BaseModel):
    """A supplier or carrier created on the spot from the reception sheet and kept for next time."""

    name: str = Field(min_length=2, max_length=200)
    type: Literal["supplier", "carrier"] = "supplier"
    tax_id: str | None = Field(default=None, max_length=32)
    city: str | None = Field(default=None, max_length=100)


class QuickCategoryIn(BaseModel):
    """A category created on the spot from the reception sheet."""

    name: str = Field(min_length=2, max_length=100)
    kind: Literal["equipment", "component", "fraction", "other"] = "other"
    waste_code: str | None = Field(default=None, max_length=16)
    product_code: str | None = Field(default=None, max_length=32)
    ref_lot: str | None = Field(default=None, max_length=40)


class LiveToday(BaseModel):
    receptions: int
    received_kg: Decimal
    treatment_ops: int
    treated_kg: Decimal
    trucks_out: int
    shipped_kg: Decimal
    visits: int
    incidents: int


class LiveEntry(BaseModel):
    """One gate entry of the day, as the guard recorded it (no approval step)."""

    id: uuid.UUID
    code: str
    kind: str
    name: str
    company: str | None
    plate: str | None
    purpose: str
    host: str | None
    entry_at: datetime
    exit_at: datetime | None
    guard: str | None


class SiteLive(BaseModel):
    """Central live panel: what is on site now, the day's numbers, the latest activity and what
    is still to be done today."""

    now: SiteNow
    today: LiveToday
    held_kg: Decimal
    feed: list[JournalEntry]
    alerts: list[Alert]
    entries: list[LiveEntry]
