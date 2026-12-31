"""Phase 5A: site zones, containers and stock lots.

A lot is one physical batch of one category (kg, optional pieces) in one zone, optionally
in a container. Rules (also in docs/architecture/08-faza5.md):
- a lot is in exactly one place: reserved, blocked or in treatment = it cannot be taken
  anywhere else; actions on a lot in a container apply to the whole container;
- every change of a lot is written to `stock_moves` (append-only);
- taking part of a lot splits off a new lot (`parent_lot_id`), both keep their history.
"""

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import (
    CargoCategory,
    Partner,
    Reception,
    SiteDayClose,
    SiteZone,
    StockContainer,
    StockLot,
    StockMove,
    TreatmentInput,
    TreatmentOp,
    User,
)
from app.models.site import LOT_ON_SITE
from app.operations.common import local_tz, next_code
from app.operations.schemas import Ref
from app.operations.site_schemas import (
    CategoryOrigin,
    CategoryRef,
    ContainerIn,
    ContainerOut,
    LotAction,
    LotDetail,
    LotOut,
    MoveOut,
    OriginLine,
    StockDay,
    StockGroup,
    StockMoveLine,
    StockSummary,
    ZoneIn,
    ZoneOut,
)
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["stock"])
ZERO = Decimal("0.00")


# ---------------------------------------------------------------- shared helpers


def local_today(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).astimezone(local_tz()).date()


def day_closed(db: Session, day: date) -> bool:
    return db.execute(select(SiteDayClose.id).where(SiteDayClose.day == day)).first() is not None


def ensure_day_open(db: Session, day: date) -> None:
    if day_closed(db, day):
        raise AppError(409, "day_closed", f"The day {day.isoformat()} is closed")


def user_ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def cat_ref(c: CargoCategory) -> CategoryRef:
    return CategoryRef(
        id=c.id,
        code=c.code,
        name=c.name_ro,
        kind=c.kind,
        waste_code=c.waste_code,
        product_code=c.product_code,
        ref_lot=c.ref_lot,
    )


def zone_ref(db: Session, zone_id: uuid.UUID | None) -> Ref | None:
    if zone_id is None:
        return None
    z = db.get(SiteZone, zone_id)
    return Ref(id=zone_id, name=z.name if z else "?")


def get_zone(db: Session, zone_id: uuid.UUID) -> SiteZone:
    z = db.get(SiteZone, zone_id)
    if z is None or not z.active:
        raise AppError(422, "invalid_zone", "Unknown or inactive zone")
    return z


def get_category(db: Session, category_id: uuid.UUID, kinds: Iterable[str] | None = None):
    c = db.get(CargoCategory, category_id)
    if c is None or not c.active:
        raise AppError(422, "invalid_category", "Unknown or inactive category")
    if kinds is not None and c.kind not in kinds:
        raise AppError(422, "invalid_category", "This category cannot be used here")
    return c


def add_move(
    db: Session,
    user: User,
    lot: StockLot,
    action: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    from_zone: uuid.UUID | None = None,
    to_zone: uuid.UUID | None = None,
    kg_before: Decimal | None = None,
    kg_after: Decimal | None = None,
    ref: str | None = None,
    reason: str | None = None,
) -> None:
    db.add(
        StockMove(
            lot_id=lot.id,
            user_id=user.id,
            action=action,
            from_status=from_status,
            to_status=to_status,
            from_zone_id=from_zone,
            to_zone_id=to_zone,
            kg_before=kg_before,
            kg_after=kg_after,
            ref=ref,
            reason=reason,
        )
    )


def new_container(db: Session, user: User, ctype: str, zone_id: uuid.UUID) -> StockContainer:
    c = StockContainer(code=next_code(db, "CNT"), ctype=ctype, zone_id=zone_id, created_by=user.id)
    db.add(c)
    db.flush()
    return c


def new_lot(
    db: Session,
    user: User,
    *,
    category_id: uuid.UUID,
    kg: Decimal,
    pieces: int | None,
    zone_id: uuid.UUID,
    source: str,
    container_id: uuid.UUID | None = None,
    status: str = "available",
    reception_id: uuid.UUID | None = None,
    from_op_id: uuid.UUID | None = None,
    parent_lot_id: uuid.UUID | None = None,
    ref: str | None = None,
) -> StockLot:
    lot = StockLot(
        code=next_code(db, "LOT"),
        category_id=category_id,
        kg=kg,
        pieces=pieces,
        zone_id=zone_id,
        container_id=container_id,
        status=status,
        source=source,
        reception_id=reception_id,
        from_treatment_op_id=from_op_id,
        parent_lot_id=parent_lot_id,
        created_by=user.id,
    )
    db.add(lot)
    db.flush()
    add_move(db, user, lot, "created", to_status=status, to_zone=zone_id, kg_after=kg, ref=ref)
    return lot


def lot_source_code(db: Session, lot: StockLot) -> str | None:
    if lot.reception_id:
        r = db.get(Reception, lot.reception_id)
        return r.code if r else None
    if lot.from_treatment_op_id:
        op = db.get(TreatmentOp, lot.from_treatment_op_id)
        return op.code if op else None
    if lot.parent_lot_id:
        parent = db.get(StockLot, lot.parent_lot_id)
        return parent.code if parent else None
    return None


def lot_out(db: Session, lot: StockLot) -> LotOut:
    cont = db.get(StockContainer, lot.container_id) if lot.container_id else None
    parent = db.get(StockLot, lot.parent_lot_id) if lot.parent_lot_id else None
    return LotOut(
        id=lot.id,
        code=lot.code,
        category=cat_ref(lot.category),
        kg=lot.kg,
        pieces=lot.pieces,
        zone=zone_ref(db, lot.zone_id),  # type: ignore[arg-type]
        container=Ref(id=cont.id, name=cont.code) if cont else None,
        status=lot.status,
        source=lot.source,
        source_code=lot_source_code(db, lot),
        parent=Ref(id=parent.id, name=parent.code) if parent else None,
        status_note=lot.status_note,
        estimated=lot.estimated,
        created_at=lot.created_at,
        created_by=user_ref(db, lot.created_by),  # type: ignore[arg-type]
        version=lot.version,
    )


def lock_lot(db: Session, lot_id: uuid.UUID) -> StockLot:
    lot = db.execute(
        select(StockLot).where(StockLot.id == lot_id).with_for_update(of=StockLot)
    ).scalar_one_or_none()
    if lot is None:
        raise not_found("lot")
    return lot


def container_group(db: Session, lot: StockLot) -> list[StockLot]:
    """A lot in a container moves with the whole container (all lots still on site)."""
    if lot.container_id is None:
        return [lot]
    return list(
        db.execute(
            select(StockLot)
            .where(StockLot.container_id == lot.container_id, StockLot.status.in_(LOT_ON_SITE))
            .order_by(StockLot.code)
            .with_for_update(of=StockLot)
        ).scalars()
    )


BUSY_MESSAGE = {
    "reserved": "is reserved: release it first",
    "blocked": "is blocked: unblock it first",
    "in_treatment": "is in treatment on an open operation",
    "consumed": "was consumed in treatment",
    "shipped": "has left the site",
}


def ensure_available(lot: StockLot) -> None:
    if lot.status != "available":
        raise AppError(
            409,
            f"lot_{lot.status}",
            f"Lot {lot.code} {BUSY_MESSAGE.get(lot.status, 'is not available')}",
            lot=lot.code,
        )


CENT = Decimal("0.01")


def take_from_lot(
    db: Session,
    user: User,
    lot: StockLot,
    kg: Decimal | None,
    pieces: int | None,
    *,
    to_status: str,
    zone_id: uuid.UUID,
    ref: str,
    action: str,
    estimate_pieces: bool = False,
) -> tuple[StockLot, Decimal, int | None, bool]:
    """Take a locked, available lot whole, or split off `kg` into a new lot with `to_status`.

    Returns (taken lot, kg, pieces, whole). With `estimate_pieces` (taking by category, not by
    lot) the pieces of a partial take are estimated in proportion to the kg.
    """
    ensure_available(lot)
    has_pcs = (lot.pieces or 0) > 0
    if kg is not None and kg > lot.kg:
        raise AppError(
            422, "too_much", f"Lot {lot.code} has only {lot.kg} kg", available=str(lot.kg)
        )
    whole = (kg is None or kg >= lot.kg) or (has_pcs and pieces == lot.pieces)
    if whole:
        before = lot.status
        lot.status = to_status
        lot.version += 1
        add_move(db, user, lot, action, from_status=before, to_status=to_status, ref=ref)
        return lot, lot.kg, lot.pieces, True
    assert kg is not None
    pcs = pieces
    if has_pcs:
        if pcs is None and estimate_pieces:
            pcs = min(lot.pieces or 0, int((kg / lot.kg * (lot.pieces or 0)).to_integral_value()))
        if pcs is None:
            raise AppError(422, "pieces_required", "The lot has pieces: say how many are taken")
        if pcs > (lot.pieces or 0):
            raise AppError(422, "too_many_pieces", f"Lot {lot.code} has only {lot.pieces} pieces")
    elif pcs:
        raise AppError(422, "no_pieces", "This lot is counted only in kg")
    before_kg = lot.kg
    lot.kg = (lot.kg - kg).quantize(CENT)
    if has_pcs:
        lot.pieces = (lot.pieces or 0) - (pcs or 0)
    lot.version += 1
    add_move(db, user, lot, "split", kg_before=before_kg, kg_after=lot.kg, ref=ref)
    taken = new_lot(
        db,
        user,
        category_id=lot.category_id,
        kg=kg,
        pieces=pcs if has_pcs else None,
        zone_id=zone_id,
        source="split",
        status=to_status,
        parent_lot_id=lot.id,
        ref=ref,
    )
    add_move(db, user, taken, action, to_status=to_status, ref=ref)
    return taken, kg, (pcs if has_pcs else None), False


def fifo_lots(db: Session, category_id: uuid.UUID) -> list[StockLot]:
    """Available lots of a category, oldest first, locked."""
    return list(
        db.execute(
            select(StockLot)
            .where(StockLot.category_id == category_id, StockLot.status == "available")
            .order_by(StockLot.created_at, StockLot.code)
            .with_for_update(of=StockLot)
        ).scalars()
    )


def take_fifo(
    db: Session,
    user: User,
    category_id: uuid.UUID,
    kg: Decimal,
    *,
    to_status: str,
    zone_id: uuid.UUID | None,
    ref: str,
    action: str,
) -> tuple[list[tuple[StockLot, StockLot, Decimal, int | None]], Decimal]:
    """Take `kg` of a category from the oldest available lots ("stock without lot").

    Returns ([(taken, source lot, kg, pieces)], kg still missing).
    """
    takes: list[tuple[StockLot, StockLot, Decimal, int | None]] = []
    left = kg
    for lot in fifo_lots(db, category_id):
        if left <= 0:
            break
        part = None if lot.kg <= left else left
        taken, got, pcs, _ = take_from_lot(
            db,
            user,
            lot,
            part,
            None,
            to_status=to_status,
            zone_id=zone_id or lot.zone_id,
            ref=ref,
            action=action,
            estimate_pieces=True,
        )
        takes.append((taken, lot, got, pcs))
        left = (left - got).quantize(CENT)
    return takes, max(left, ZERO)


def _reader(p: Principal = Depends(get_active_principal)) -> Principal:
    if not (p.has("stock.read") or p.has("site.read") or p.has("stock.manage")):
        raise forbidden("missing_permission", "Missing permission: stock.read")
    return p


# ---------------------------------------------------------------- zones


def zone_totals(db: Session) -> dict[uuid.UUID, tuple[int, Decimal, int]]:
    rows = db.execute(
        select(
            StockLot.zone_id,
            func.count(StockLot.id),
            func.coalesce(func.sum(StockLot.kg), 0),
            func.count(func.distinct(StockLot.container_id)),
        )
        .where(StockLot.status.in_(LOT_ON_SITE))
        .group_by(StockLot.zone_id)
    ).all()
    return {z: (n, Decimal(kg), c) for z, n, kg, c in rows}


def zones_out(db: Session, include_inactive: bool = False) -> list[ZoneOut]:
    totals = zone_totals(db)
    stmt = select(SiteZone).order_by(SiteZone.sort, SiteZone.name)
    if not include_inactive:
        stmt = stmt.where(SiteZone.active.is_(True))
    out = []
    for z in db.execute(stmt).scalars():
        n, kg, c = totals.get(z.id, (0, ZERO, 0))
        out.append(
            ZoneOut(
                id=z.id,
                code=z.code,
                name=z.name,
                kind=z.kind,  # type: ignore[arg-type]
                capacity_kg=z.capacity_kg,
                sort=z.sort,
                active=z.active,
                lots=n,
                kg=kg,
                containers=c,
            )
        )
    return out


@router.get("/site-zones", response_model=list[ZoneOut])
def list_zones(
    all: bool = False,  # noqa: A002 - query parameter name
    p: Principal = Depends(_reader),
    db: Session = USE_DB,
):
    return zones_out(db, include_inactive=all and p.has("nomenclature.manage"))


@router.post("/site-zones", response_model=ZoneOut, status_code=201)
def create_zone(
    body: ZoneIn, p: Principal = Depends(require("nomenclature.manage")), db: Session = USE_DB
):
    z = SiteZone(**body.model_dump())
    db.add(z)
    try:
        db.flush()
    except IntegrityError as exc:
        raise AppError(409, "duplicate_code", "A zone with this code exists") from exc
    record(
        db,
        actor=p.user,
        action="zone.created",
        entity_type="zone",
        entity_id=str(z.id),
        after=body.model_dump(mode="json"),
    )
    return next(x for x in zones_out(db, True) if x.id == z.id)


@router.put("/site-zones/{zone_id}", response_model=ZoneOut)
def update_zone(
    zone_id: uuid.UUID,
    body: ZoneIn,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    z = db.get(SiteZone, zone_id)
    if z is None:
        raise not_found("zone")
    if not body.active and zone_totals(db).get(z.id, (0,))[0]:
        raise AppError(409, "zone_not_empty", "Move the lots out before deactivating the zone")
    before = {"code": z.code, "name": z.name, "kind": z.kind, "active": z.active}
    for k, v in body.model_dump().items():
        setattr(z, k, v)
    try:
        db.flush()
    except IntegrityError as exc:
        raise AppError(409, "duplicate_code", "A zone with this code exists") from exc
    record(
        db,
        actor=p.user,
        action="zone.updated",
        entity_type="zone",
        entity_id=str(z.id),
        before=before,
        after=body.model_dump(mode="json"),
    )
    return next(x for x in zones_out(db, True) if x.id == z.id)


# ---------------------------------------------------------------- containers


def container_out(db: Session, c: StockContainer) -> ContainerOut:
    n, kg = db.execute(
        select(func.count(StockLot.id), func.coalesce(func.sum(StockLot.kg), 0)).where(
            StockLot.container_id == c.id, StockLot.status.in_(LOT_ON_SITE)
        )
    ).one()
    return ContainerOut(
        id=c.id,
        code=c.code,
        ctype=c.ctype,
        tare_kg=c.tare_kg,
        zone=zone_ref(db, c.zone_id),  # type: ignore[arg-type]
        active=c.active,
        lots=n,
        kg=Decimal(kg),
    )


@router.post("/containers", response_model=ContainerOut, status_code=201)
def create_container(
    body: ContainerIn, p: Principal = Depends(require("stock.manage")), db: Session = USE_DB
):
    get_zone(db, body.zone_id)
    c = new_container(db, p.user, body.ctype, body.zone_id)
    c.tare_kg = body.tare_kg
    record(
        db,
        actor=p.user,
        action="container.created",
        entity_type="container",
        entity_id=str(c.id),
        operation_code=c.code,
        after=body.model_dump(mode="json"),
    )
    return container_out(db, c)


@router.get("/containers", response_model=list[ContainerOut])
def list_containers(
    zone_id: uuid.UUID | None = None, p: Principal = Depends(_reader), db: Session = USE_DB
):
    stmt = (
        select(StockContainer).where(StockContainer.active.is_(True)).order_by(StockContainer.code)
    )
    if zone_id:
        stmt = stmt.where(StockContainer.zone_id == zone_id)
    return [container_out(db, c) for c in db.execute(stmt.limit(500)).scalars()]


# ---------------------------------------------------------------- lots


@router.get("/stock/lots", response_model=list[LotOut])
def list_lots(
    status: str = Query(
        default="on_site",
        pattern="^(on_site|in_stock|held|all|available|reserved|blocked|in_treatment|consumed|shipped)$",
    ),
    zone_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=40),
    p: Principal = Depends(_reader),
    db: Session = USE_DB,
):
    stmt = select(StockLot).order_by(StockLot.created_at.desc())
    if status == "on_site":
        stmt = stmt.where(StockLot.status.in_(LOT_ON_SITE))
    elif status == "in_stock":  # usable stock
        stmt = stmt.where(StockLot.status.in_(("available", "reserved")))
    elif status == "held":  # out of stock until resolved: blocked or in an unfinished treatment
        stmt = stmt.where(StockLot.status.in_(("blocked", "in_treatment")))
    elif status != "all":
        stmt = stmt.where(StockLot.status == status)
    if zone_id:
        stmt = stmt.where(StockLot.zone_id == zone_id)
    if category_id:
        stmt = stmt.where(StockLot.category_id == category_id)
    if q:
        term = f"%{q.strip().upper()}%"
        stmt = stmt.outerjoin(StockContainer, StockContainer.id == StockLot.container_id).where(
            or_(StockLot.code.ilike(term), StockContainer.code.ilike(term))
        )
    return [lot_out(db, lot) for lot in db.execute(stmt.limit(500)).scalars()]


@router.get("/stock/lookup", response_model=list[LotOut])
def lookup(
    code: str = Query(min_length=3, max_length=40),
    p: Principal = Depends(_reader),
    db: Session = USE_DB,
):
    """Scanned QR code: a lot code or a container code (all lots still on site)."""
    code = code.strip().upper()
    lot = db.execute(select(StockLot).where(StockLot.code == code)).scalar_one_or_none()
    if lot is not None:
        return [lot_out(db, lot)]
    cont = db.execute(
        select(StockContainer).where(StockContainer.code == code)
    ).scalar_one_or_none()
    if cont is None:
        raise not_found("code")
    lots = db.execute(
        select(StockLot)
        .where(StockLot.container_id == cont.id, StockLot.status.in_(LOT_ON_SITE))
        .order_by(StockLot.code)
    ).scalars()
    return [lot_out(db, x) for x in lots]


@router.get("/stock/lots/{lot_id}", response_model=LotDetail)
def get_lot(lot_id: uuid.UUID, p: Principal = Depends(_reader), db: Session = USE_DB):
    lot = db.get(StockLot, lot_id)
    if lot is None:
        raise not_found("lot")
    zones = {z.id: z.name for z in db.execute(select(SiteZone)).scalars()}
    moves = [
        MoveOut(
            at=m.at,
            user=user_ref(db, m.user_id),  # type: ignore[arg-type]
            action=m.action,
            from_status=m.from_status,
            to_status=m.to_status,
            from_zone=zones.get(m.from_zone_id) if m.from_zone_id else None,  # type: ignore[arg-type]
            to_zone=zones.get(m.to_zone_id) if m.to_zone_id else None,  # type: ignore[arg-type]
            kg_before=m.kg_before,
            kg_after=m.kg_after,
            ref=m.ref,
            reason=m.reason,
        )
        for m in db.execute(
            select(StockMove).where(StockMove.lot_id == lot.id).order_by(StockMove.id)
        ).scalars()
    ]
    children = [
        Ref(id=c.id, name=c.code)
        for c in db.execute(
            select(StockLot).where(StockLot.parent_lot_id == lot.id).order_by(StockLot.code)
        ).scalars()
    ]
    return LotDetail(**lot_out(db, lot).model_dump(), moves=moves, children=children)


@router.post("/stock/lots/{lot_id}/action", response_model=list[LotOut])
def lot_action(
    lot_id: uuid.UUID,
    body: LotAction,
    p: Principal = Depends(require("stock.manage")),
    db: Session = USE_DB,
):
    lot = lock_lot(db, lot_id)
    if lot.version != body.version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    group = container_group(db, lot)
    if body.action in ("reserve", "block") and not (body.reason or "").strip():
        raise AppError(422, "reason_required", "Say why (for whom it is reserved / why blocked)")
    if body.action == "move":
        if body.zone_id is None:
            raise AppError(422, "zone_required", "Choose the zone")
        get_zone(db, body.zone_id)
        for x in group:
            if x.status == "in_treatment":
                ensure_available(x)
            old = x.zone_id
            x.zone_id = body.zone_id
            x.version += 1
            add_move(
                db, p.user, x, "moved", from_zone=old, to_zone=body.zone_id, reason=body.reason
            )
        if lot.container_id:
            cont = db.get(StockContainer, lot.container_id)
            if cont:
                cont.zone_id = body.zone_id
    else:
        source, target = {
            "reserve": ("available", "reserved"),
            "release": ("reserved", "available"),
            "block": ("available", "blocked"),
            "unblock": ("blocked", "available"),
        }[body.action]
        for x in group:
            if x.status != source:
                if source == "available":
                    ensure_available(x)
                raise AppError(409, "invalid_status", f"Lot {x.code} is not {source}", lot=x.code)
        for x in group:
            x.status = target
            x.status_note = body.reason if target != "available" else None
            x.version += 1
            add_move(
                db, p.user, x, body.action, from_status=source, to_status=target, reason=body.reason
            )
    db.flush()
    record(
        db,
        actor=p.user,
        action=f"stock.{body.action}",
        entity_type="lot",
        entity_id=str(lot.id),
        operation_code=lot.code,
        after={
            "lots": [x.code for x in group],
            "zone_id": str(body.zone_id) if body.zone_id else None,
            "reason": body.reason,
        },
    )
    return [lot_out(db, x) for x in group]


@router.get("/stock/summary", response_model=StockSummary)
def stock_summary(
    zone_id: uuid.UUID | None = None, p: Principal = Depends(_reader), db: Session = USE_DB
):
    stmt = select(StockLot).where(StockLot.status.in_(LOT_ON_SITE))
    if zone_id:
        stmt = stmt.where(StockLot.zone_id == zone_id)
    groups: dict[uuid.UUID, StockGroup] = {}
    by_kind: dict[str, Decimal] = {}
    total, count = ZERO, 0
    blocked_kg, blocked_n = ZERO, 0
    estimated_kg = ZERO
    for lot in db.execute(stmt).scalars():
        if lot.estimated:
            estimated_kg += lot.kg
        g = groups.get(lot.category_id)
        if g is None:
            g = groups[lot.category_id] = StockGroup(
                category=cat_ref(lot.category),
                kg=ZERO,
                lots=0,
                available_kg=ZERO,
                reserved_kg=ZERO,
                blocked_kg=ZERO,
                in_treatment_kg=ZERO,
            )
        g.lots += 1
        field = {
            "available": "available_kg",
            "reserved": "reserved_kg",
            "blocked": "blocked_kg",
            "in_treatment": "in_treatment_kg",
        }[lot.status]
        setattr(g, field, getattr(g, field) + lot.kg)
        if lot.status in ("blocked", "in_treatment"):
            blocked_kg += lot.kg
            blocked_n += 1
            continue
        g.kg += lot.kg
        by_kind[lot.category.kind] = by_kind.get(lot.category.kind, ZERO) + lot.kg
        total += lot.kg
        count += 1
    order = {"equipment": 0, "component": 1, "fraction": 2, "other": 3}
    return StockSummary(
        total_kg=total,
        lots=count,
        blocked_kg=blocked_kg,
        blocked_lots=blocked_n,
        estimated_kg=estimated_kg,
        by_kind=by_kind,
        groups=sorted(
            groups.values(), key=lambda g: (order.get(g.category.kind, 9), g.category.name)
        ),
        zones=zones_out(db),
    )


def _stock_at(db: Session, at: datetime) -> Decimal:
    """Usable stock at a past moment, rebuilt from the append-only movements of every lot."""
    status = (
        select(StockMove.lot_id, StockMove.to_status)
        .ext(distinct_on(StockMove.lot_id))
        .where(StockMove.at < at, StockMove.to_status.is_not(None))
        .order_by(StockMove.lot_id, StockMove.id.desc())
        .subquery()
    )
    kg = (
        select(StockMove.lot_id, StockMove.kg_after)
        .ext(distinct_on(StockMove.lot_id))
        .where(StockMove.at < at, StockMove.kg_after.is_not(None))
        .order_by(StockMove.lot_id, StockMove.id.desc())
        .subquery()
    )
    return Decimal(
        db.execute(
            select(func.coalesce(func.sum(kg.c.kg_after), 0))
            .join(status, status.c.lot_id == kg.c.lot_id)
            .where(status.c.to_status.in_(("available", "reserved")))
        ).scalar_one()
    )


@router.get("/stock/history", response_model=list[StockDay])
def stock_history(
    days: int = Query(7, ge=2, le=31), p: Principal = Depends(_reader), db: Session = USE_DB
):
    """Usable stock at the end of each of the last days; today's value is the stock now."""
    today = local_today()
    out = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=local_tz())
        out.append(StockDay(day=day, kg=_stock_at(db, end)))
    return out


@router.get("/stock/moves", response_model=list[StockMoveLine])
def stock_moves(
    limit: int = Query(50, ge=1, le=200), p: Principal = Depends(_reader), db: Session = USE_DB
):
    """The latest movements of all lots, newest first."""
    rows = db.execute(
        select(StockMove, StockLot, CargoCategory.name_ro, User.full_name)
        .join(StockLot, StockLot.id == StockMove.lot_id)
        .join(CargoCategory, CargoCategory.id == StockLot.category_id)
        .join(User, User.id == StockMove.user_id)
        .order_by(StockMove.id.desc())
        .limit(limit)
    ).all()
    return [
        StockMoveLine(
            id=m.id,
            at=m.at,
            who=who,
            action=m.action,
            to_status=m.to_status,
            lot_id=lot.id,
            lot_code=lot.code,
            category=category,
            kg_before=m.kg_before,
            kg=m.kg_after if m.kg_after is not None else lot.kg,
            ref=m.ref,
        )
        for m, lot, category, who in rows
    ]


TREATMENT_KIND = {"dismantling": "Dezmembrare", "retreatment": "Retratare", "sorting": "Sortare"}


def _root_lot(db: Session, lot: StockLot) -> StockLot:
    """A lot split off another one keeps the origin of the first lot."""
    seen = 0
    while lot.parent_lot_id and seen < 50:
        parent = db.get(StockLot, lot.parent_lot_id)
        if parent is None:
            break
        lot, seen = parent, seen + 1
    return lot


@router.get("/stock/categories/{category_id}/origin", response_model=CategoryOrigin)
def category_origin(
    category_id: uuid.UUID,
    zone_id: uuid.UUID | None = None,
    p: Principal = Depends(_reader),
    db: Session = USE_DB,
):
    """The usable stock of one category, broken down by where it came from: each purchase
    (reception sheet and supplier) and each treatment (with the lots that went in)."""
    cat = get_category(db, category_id)
    stmt = select(StockLot).where(
        StockLot.category_id == category_id, StockLot.status.in_(("available", "reserved"))
    )
    if zone_id:
        stmt = stmt.where(StockLot.zone_id == zone_id)
    lines: dict[tuple[str, uuid.UUID | None], OriginLine] = {}
    total = ZERO
    for lot in db.execute(stmt.order_by(StockLot.created_at)).scalars():
        root = _root_lot(db, lot)
        total += lot.kg
        if root.reception_id:
            key: tuple[str, uuid.UUID | None] = ("reception", root.reception_id)
        elif root.from_treatment_op_id:
            key = ("treatment", root.from_treatment_op_id)
        else:
            key = ("opening", None)
        line = lines.get(key)
        if line is None:
            line = OriginLine(
                source=key[0],
                label=None,
                code=None,
                doc_id=key[1],
                day=None,
                input_lots=[],
                kg=ZERO,
                lots=[],
            )
            if key[0] == "reception":
                r = db.get(Reception, key[1])
                if r is not None:
                    partner = db.get(Partner, r.partner_id)
                    line.label = partner.name if partner else None
                    line.code, line.day = r.code, r.day
            elif key[0] == "treatment":
                op = db.get(TreatmentOp, key[1])
                if op is not None:
                    line.label = TREATMENT_KIND.get(op.kind, op.kind)
                    line.code = op.code
                    line.day = op.created_at.astimezone(local_tz()).date()
                    codes = db.execute(
                        select(StockLot.code)
                        .join(TreatmentInput, TreatmentInput.source_lot_id == StockLot.id)
                        .where(TreatmentInput.op_id == op.id)
                        .order_by(StockLot.code)
                    ).scalars()
                    line.input_lots = list(dict.fromkeys(codes))
            lines[key] = line
        line.kg += lot.kg
        line.lots.append(Ref(id=lot.id, name=lot.code))
    return CategoryOrigin(
        category=cat_ref(cat),
        kg=total,
        lines=sorted(lines.values(), key=lambda x: (-x.kg, x.code or "")),
    )
