"""Full trace of a lot: back to the purchases it came from, forward to where it went."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import USE_DB
from app.core.errors import forbidden, not_found
from app.models import (
    Partner,
    Reception,
    StockLot,
    StockMove,
    Transport,
    TreatmentInput,
    TreatmentOp,
    User,
)
from app.rbac.deps import Principal, get_active_principal

router = APIRouter(tags=["stock"])
MAX_STEPS = 200


class PurchaseTrace(BaseModel):
    code: str
    day: date
    supplier: str | None
    carrier: str | None
    vehicle_plate: str | None
    driver_name: str | None
    recorded_by: str | None


class TreatmentTrace(BaseModel):
    code: str
    kind: str
    status: str
    started_at: datetime
    started_by: str | None


class LotTrace(BaseModel):
    code: str
    category: str
    kg: Decimal
    status: str
    source: str
    created_at: datetime
    created_by: str | None
    estimated: bool = False
    # a lot split off another one
    split_from: str | None = None
    purchase: PurchaseTrace | None = None
    treatment: TreatmentTrace | None = None
    # the lots this one came from: codes to look up in `lots`
    came_from: list[str] = Field(default_factory=list)


class Shipment(BaseModel):
    """Goods of this lot (or split off it) that left the site."""

    lot: str
    kg: Decimal
    at: datetime
    # load sheet (FL-) or transport (TR-)
    document: str | None
    client: str | None = None
    vehicle_plate: str | None = None


class TraceOut(BaseModel):
    lot: str
    # the lot first, then everything it came from
    lots: list[LotTrace]
    suppliers: list[str]
    shipped: list[Shipment] = Field(default_factory=list)
    used_in_treatment: list[str] = Field(default_factory=list)
    split_into: list[str] = Field(default_factory=list)
    # true when the history is longer than what is shown
    truncated: bool = False


def _user(db: Session, user_id: uuid.UUID | None) -> str | None:
    u = db.get(User, user_id) if user_id else None
    return u.full_name if u else None


def _partner(db: Session, partner_id: uuid.UUID | None) -> str | None:
    x = db.get(Partner, partner_id) if partner_id else None
    return x.name if x else None


def _step(db: Session, lot: StockLot) -> tuple[LotTrace, list[uuid.UUID]]:
    out = LotTrace(
        code=lot.code,
        category=lot.category.name_ro,
        kg=lot.kg,
        status=lot.status,
        source=lot.source,
        created_at=lot.created_at,
        created_by=_user(db, lot.created_by),
        estimated=lot.estimated,
    )
    back: list[uuid.UUID] = []
    if lot.parent_lot_id:
        parent = db.get(StockLot, lot.parent_lot_id)
        if parent is not None:
            out.split_from = parent.code
            back.append(parent.id)
    elif lot.reception_id:
        r = db.get(Reception, lot.reception_id)
        if r is not None:
            out.purchase = PurchaseTrace(
                code=r.code,
                day=r.day,
                supplier=_partner(db, r.partner_id),
                carrier=_partner(db, r.carrier_id),
                vehicle_plate=r.vehicle_plate,
                driver_name=r.driver_name,
                recorded_by=_user(db, r.created_by),
            )
    elif lot.from_treatment_op_id:
        op = db.get(TreatmentOp, lot.from_treatment_op_id)
        if op is not None:
            out.treatment = TreatmentTrace(
                code=op.code,
                kind=op.kind,
                status=op.status,
                started_at=op.created_at,
                started_by=_user(db, op.created_by),
            )
            back = list(
                db.execute(
                    select(TreatmentInput.source_lot_id)
                    .where(TreatmentInput.op_id == op.id)
                    .order_by(TreatmentInput.created_at)
                ).scalars()
            )
    return out, list(dict.fromkeys(back))


def _shipments(db: Session, lot: StockLot) -> list[Shipment]:
    family, level = {lot.id: lot}, [lot.id]
    while level and len(family) < MAX_STEPS:
        children = db.execute(select(StockLot).where(StockLot.parent_lot_id.in_(level))).scalars()
        level = []
        for c in children:
            family[c.id] = c
            level.append(c.id)
    out = []
    for x in family.values():
        if x.status != "shipped":
            continue
        m = db.execute(
            select(StockMove)
            .where(StockMove.lot_id == x.id, StockMove.to_status == "shipped")
            .order_by(StockMove.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        s = Shipment(lot=x.code, kg=x.kg, at=m.at if m else x.updated_at, document=None)
        out.append(s)
        if m is None or m.ref is None:
            continue
        s.document = m.ref
        sheet = db.execute(select(Reception).where(Reception.code == m.ref)).scalar_one_or_none()
        if sheet is not None:
            s.client, s.vehicle_plate = _partner(db, sheet.partner_id), sheet.vehicle_plate
            continue
        found = db.execute(select(Transport).where(Transport.code == m.ref)).unique()
        tr = found.scalar_one_or_none()
        if tr is not None:
            s.client = _partner(db, tr.partner_id)
            s.vehicle_plate = tr.truck.registration if tr.truck else None
    return sorted(out, key=lambda s: s.at)


@router.get("/stock/trace", response_model=TraceOut)
def trace(
    code: str = Query(min_length=3, max_length=40),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    if not (p.has("stock.read") or p.has("stock.manage")):
        raise forbidden("missing_permission", "Missing permission: stock.read")
    first = db.execute(
        select(StockLot).where(StockLot.code == code.strip().upper())
    ).scalar_one_or_none()
    if first is None:
        raise not_found("lot")

    steps: list[LotTrace] = []
    suppliers: list[str] = []
    queue, seen = [first.id], {first.id}
    while queue and len(steps) < MAX_STEPS:
        lot = db.get(StockLot, queue.pop(0))
        if lot is None:
            continue
        step, back = _step(db, lot)
        steps.append(step)
        if step.purchase and step.purchase.supplier:
            suppliers.append(step.purchase.supplier)
        for x in back:
            source = db.get(StockLot, x)
            if source is not None:
                step.came_from.append(source.code)
            if x not in seen:
                seen.add(x)
                queue.append(x)

    ops = db.execute(
        select(TreatmentOp.code)
        .join(TreatmentInput, TreatmentInput.op_id == TreatmentOp.id)
        .where((TreatmentInput.source_lot_id == first.id) | (TreatmentInput.lot_id == first.id))
        .order_by(TreatmentOp.code)
    ).scalars()
    children = db.execute(
        select(StockLot.code).where(StockLot.parent_lot_id == first.id).order_by(StockLot.code)
    ).scalars()
    return TraceOut(
        lot=first.code,
        lots=steps,
        suppliers=list(dict.fromkeys(suppliers)),
        shipped=_shipments(db, first),
        used_in_treatment=list(dict.fromkeys(ops)),
        split_into=list(children),
        truncated=bool(queue),
    )
