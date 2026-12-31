"""Existing stock, brought into the app a little at a time.

A site that already holds hundreds of tonnes cannot stop to weigh everything. So:
1. Opening stock: per category and zone, the quantity people estimate is there. It becomes a
   lot marked "estimated", visible as such everywhere.
2. Counts: whenever there is time, one category in one zone is counted (or weighed). The app
   compares with what it holds, records the difference and corrects the stock: a surplus
   becomes a new lot, a shortfall is taken out of the lots (estimated ones first, then the
   oldest). After a count, that category in that zone is no longer estimated.
Every count stays in the history, with who counted, what the app said and what was found.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError
from app.models import StockCount, StockLot
from app.operations.schemas import Ref
from app.operations.site_schemas import CategoryRef
from app.operations.stock import (
    cat_ref,
    get_category,
    get_zone,
    lot_out,
    new_lot,
    take_from_lot,
    user_ref,
    zone_ref,
)
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["stock"])
ZERO = Decimal("0.00")
# physically in the zone and countable (lots inside a running treatment are not)
COUNTABLE = ("available", "reserved", "blocked")
REF = "NUMARATOARE"


class OpeningIn(BaseModel):
    category_id: uuid.UUID
    zone_id: uuid.UUID
    kg: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    pieces: int | None = Field(default=None, ge=0)
    estimated: bool = True
    note: str | None = Field(default=None, max_length=500)


class CountIn(BaseModel):
    category_id: uuid.UUID
    zone_id: uuid.UUID
    counted_kg: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    note: str | None = Field(default=None, max_length=500)


class CountOut(BaseModel):
    id: uuid.UUID
    zone: Ref
    category: CategoryRef
    system_kg: Decimal
    counted_kg: Decimal
    diff_kg: Decimal
    note: str | None
    counted_by: Ref
    counted_at: datetime


class CountPreview(BaseModel):
    system_kg: Decimal
    lots: int
    estimated_kg: Decimal


def _lots(db: Session, zone_id: uuid.UUID, category_id: uuid.UUID) -> list[StockLot]:
    return list(
        db.execute(
            select(StockLot)
            .where(
                StockLot.zone_id == zone_id,
                StockLot.category_id == category_id,
                StockLot.status.in_(COUNTABLE),
            )
            .order_by(StockLot.estimated.desc(), StockLot.created_at)
            .with_for_update(of=StockLot)
        )
        .unique()
        .scalars()
    )


def count_out(db: Session, c: StockCount) -> CountOut:
    cat = get_category(db, c.category_id)
    return CountOut(
        id=c.id,
        zone=zone_ref(db, c.zone_id),  # type: ignore[arg-type]
        category=cat_ref(cat),
        system_kg=c.system_kg,
        counted_kg=c.counted_kg,
        diff_kg=(c.counted_kg - c.system_kg).quantize(Decimal("0.01")),
        note=c.note,
        counted_by=user_ref(db, c.counted_by),  # type: ignore[arg-type]
        counted_at=c.counted_at,
    )


@router.post("/stock/opening", status_code=201)
def add_opening(
    body: OpeningIn, p: Principal = Depends(require("stock.manage")), db: Session = USE_DB
):
    get_category(db, body.category_id)
    get_zone(db, body.zone_id)
    lot = new_lot(
        db,
        p.user,
        category_id=body.category_id,
        kg=body.kg,
        pieces=body.pieces,
        zone_id=body.zone_id,
        source="opening",
        ref="STOC-PORNIRE",
    )
    lot.estimated = body.estimated
    lot.status_note = (body.note or "").strip() or None
    db.flush()
    record(
        db,
        actor=p.user,
        action="stock.opening_added",
        entity_type="lot",
        entity_id=str(lot.id),
        operation_code=lot.code,
        after={"kg": str(lot.kg), "estimated": lot.estimated, "zone_id": str(lot.zone_id)},
    )
    return lot_out(db, lot)


@router.get("/stock/count-preview", response_model=CountPreview)
def preview(
    zone_id: uuid.UUID,
    category_id: uuid.UUID,
    p: Principal = Depends(require("stock.manage")),
    db: Session = USE_DB,
):
    lots = list(
        db.execute(
            select(StockLot).where(
                StockLot.zone_id == zone_id,
                StockLot.category_id == category_id,
                StockLot.status.in_(COUNTABLE),
            )
        )
        .unique()
        .scalars()
    )
    return CountPreview(
        system_kg=sum((x.kg for x in lots), ZERO),
        lots=len(lots),
        estimated_kg=sum((x.kg for x in lots if x.estimated), ZERO),
    )


@router.post("/stock/counts", response_model=CountOut, status_code=201)
def add_count(body: CountIn, p: Principal = Depends(require("stock.manage")), db: Session = USE_DB):
    get_category(db, body.category_id)
    get_zone(db, body.zone_id)
    lots = _lots(db, body.zone_id, body.category_id)
    system = sum((x.kg for x in lots), ZERO)
    diff = (body.counted_kg - system).quantize(Decimal("0.01"))
    note = (body.note or "").strip() or None
    if diff > 0:
        extra = new_lot(
            db,
            p.user,
            category_id=body.category_id,
            kg=diff,
            pieces=None,
            zone_id=body.zone_id,
            source="opening",
            ref=REF,
        )
        extra.status_note = note
    elif diff < 0:
        missing = -diff
        for lot in [x for x in lots if x.status == "available"]:
            if missing <= 0:
                break
            take = min(lot.kg, missing)
            take_from_lot(
                db,
                p.user,
                lot,
                take,
                None,
                to_status="consumed",
                zone_id=body.zone_id,
                ref=REF,
                action="count_minus",
                estimate_pieces=True,
            )
            missing -= take
        if missing > 0:
            raise AppError(
                409,
                "count_locked_stock",
                "Part of this stock is reserved or blocked: release it, then count again",
                missing_kg=str(missing),
            )
    for lot in _lots(db, body.zone_id, body.category_id):
        lot.estimated = False
    c = StockCount(
        zone_id=body.zone_id,
        category_id=body.category_id,
        system_kg=system,
        counted_kg=body.counted_kg,
        note=note,
        counted_by=p.user.id,
    )
    db.add(c)
    db.flush()
    db.refresh(c)
    record(
        db,
        actor=p.user,
        action="stock.counted",
        entity_type="stock_count",
        entity_id=str(c.id),
        after={
            "zone_id": str(body.zone_id),
            "system_kg": str(system),
            "counted_kg": str(body.counted_kg),
            "diff_kg": str(diff),
        },
    )
    return count_out(db, c)


@router.get("/stock/counts", response_model=list[CountOut])
def list_counts(
    limit: int = Query(default=50, ge=1, le=500),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    if not (p.has("stock.read") or p.has("stock.manage")):
        raise AppError(403, "missing_permission", "Missing permission: stock.read")
    rows = db.execute(
        select(StockCount).order_by(StockCount.counted_at.desc()).limit(limit)
    ).scalars()
    return [count_out(db, c) for c in rows]
