"""Phase 5A: WEEE treatment (dismantling, re-treatment, sorting).

An operation belongs to the treatment session of its day. Lots are taken from stock as
inputs (whole, or a part that is split off into a new lot) and the weighed output
fractions become new lots when the operation is closed. The operation closes only when the
balance is exact: input kg = output kg, rest 0 kg (losses are weighed as their own fraction).
Inputs can only be added on the operation's own day.
"""

import uuid
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import (
    CargoCategory,
    SiteZone,
    StockLot,
    TreatmentInput,
    TreatmentOp,
    TreatmentOutput,
    TreatmentSession,
)
from app.operations.common import idempotent, next_code
from app.operations.schemas import Ref
from app.operations.site_schemas import (
    Balance,
    OpCancel,
    OpVersion,
    TreatmentInputIn,
    TreatmentInputOut,
    TreatmentOpIn,
    TreatmentOpOut,
    TreatmentOptions,
    TreatmentOutputIn,
    TreatmentOutputOut,
)
from app.operations.stock import (
    add_move,
    cat_ref,
    day_closed,
    ensure_available,
    ensure_day_open,
    get_category,
    get_zone,
    local_today,
    lock_lot,
    lot_out,
    new_container,
    new_lot,
    user_ref,
    zone_ref,
)
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["treatment"])
ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def _reader(p: Principal = Depends(get_active_principal)) -> Principal:
    if not (p.has("treatment.operate") or p.has("stock.read") or p.has("site.read")):
        raise forbidden("missing_permission", "Missing permission: treatment.operate")
    return p


def _inputs(db: Session, op: TreatmentOp) -> list[TreatmentInput]:
    return list(
        db.execute(
            select(TreatmentInput)
            .where(TreatmentInput.op_id == op.id)
            .order_by(TreatmentInput.created_at)
        ).scalars()
    )


def _outputs(db: Session, op: TreatmentOp) -> list[TreatmentOutput]:
    return list(
        db.execute(
            select(TreatmentOutput)
            .where(TreatmentOutput.op_id == op.id)
            .order_by(TreatmentOutput.created_at)
        ).scalars()
    )


def balance(inputs: list[TreatmentInput], outputs: list[TreatmentOutput]) -> Balance:
    in_kg = sum((i.kg for i in inputs), ZERO).quantize(CENT)
    out_kg = sum((o.kg for o in outputs), ZERO).quantize(CENT)
    rest = (in_kg - out_kg).quantize(CENT)
    return Balance(in_kg=in_kg, out_kg=out_kg, rest_kg=rest, ok=in_kg > 0 and rest == 0)


def pct_of(kg: Decimal, in_kg: Decimal) -> Decimal:
    if in_kg <= 0:
        return Decimal("0.0")
    return (kg * 100 / in_kg).quantize(Decimal("0.1"), ROUND_HALF_UP)


def op_blocking(inputs: list[TreatmentInput], outputs: list[TreatmentOutput]) -> list[str]:
    b: list[str] = []
    if not inputs:
        b.append("inputs_missing")
    if not outputs:
        b.append("outputs_missing")
    bal = balance(inputs, outputs)
    if inputs and outputs and bal.rest_kg != 0:
        b.append("balance_rest" if bal.rest_kg > 0 else "balance_excess")
    return b


def _session(db: Session, op: TreatmentOp) -> TreatmentSession:
    s = db.get(TreatmentSession, op.session_id)
    assert s is not None
    return s


def _actions(db: Session, p: Principal, op: TreatmentOp) -> list[str]:
    if op.status != "open" or not p.has("treatment.operate"):
        return []
    acts = ["close", "cancel"]
    if _session(db, op).day == local_today():
        acts = ["add_input", "add_output", *acts]
    return acts


def op_out(db: Session, op: TreatmentOp, p: Principal) -> TreatmentOpOut:
    ins, outs = _inputs(db, op), _outputs(db, op)
    bal = balance(ins, outs)
    input_rows = []
    for i in ins:
        lot = db.get(StockLot, i.lot_id)
        src = db.get(StockLot, i.source_lot_id)
        assert lot is not None and src is not None
        input_rows.append(
            TreatmentInputOut(
                id=i.id,
                lot=Ref(id=lot.id, name=lot.code),
                source_lot=Ref(id=src.id, name=src.code),
                category=cat_ref(lot.category),
                kg=i.kg,
                pieces=i.pieces,
            )
        )
    output_rows = []
    for o in outs:
        lot = db.get(StockLot, o.lot_id) if o.lot_id else None
        output_rows.append(
            TreatmentOutputOut(
                id=o.id,
                category=cat_ref(o.category),
                kg=o.kg,
                pieces=o.pieces,
                pct=pct_of(o.kg, bal.in_kg),
                zone=zone_ref(db, o.zone_id),  # type: ignore[arg-type]
                container_type=o.container_type,
                lot=Ref(id=lot.id, name=lot.code) if lot else None,
            )
        )
    return TreatmentOpOut(
        id=op.id,
        code=op.code,
        day=_session(db, op).day,
        kind=op.kind,
        status=op.status,
        zone=zone_ref(db, op.zone_id),  # type: ignore[arg-type]
        notes=op.notes,
        inputs=input_rows,
        outputs=output_rows,
        balance=bal,
        blocking=op_blocking(ins, outs) if op.status == "open" else [],
        created_by=user_ref(db, op.created_by),  # type: ignore[arg-type]
        created_at=op.created_at,
        closed_by=user_ref(db, op.closed_by),
        closed_at=op.closed_at,
        cancel_reason=op.cancel_reason,
        actions=_actions(db, p, op),
        version=op.version,
    )


def _get(db: Session, op_id: uuid.UUID, lock: bool = False) -> TreatmentOp:
    stmt = select(TreatmentOp).where(TreatmentOp.id == op_id)
    if lock:
        stmt = stmt.with_for_update()
    op = db.execute(stmt).scalar_one_or_none()
    if op is None:
        raise not_found("treatment operation")
    return op


def _open_for_edit(db: Session, op_id: uuid.UUID, version: int, today_only: bool) -> TreatmentOp:
    op = _get(db, op_id, lock=True)
    if op.status != "open":
        raise AppError(409, "invalid_status", "The operation is closed or cancelled")
    if op.version != version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    day = _session(db, op).day
    ensure_day_open(db, day)
    if today_only and day != local_today():
        raise AppError(409, "not_today", "Treatment is recorded only on its own day")
    return op


def _audit(db: Session, p: Principal, op: TreatmentOp, action: str, **after) -> None:
    db.flush()
    record(
        db,
        actor=p.user,
        action=f"treatment.{action}",
        entity_type="treatment",
        entity_id=str(op.id),
        operation_code=op.code,
        after={"status": op.status, **after},
    )


def _treatment_zone(db: Session) -> SiteZone | None:
    return (
        db.execute(
            select(SiteZone)
            .where(SiteZone.active.is_(True), SiteZone.kind == "treatment")
            .order_by(SiteZone.sort)
        )
        .scalars()
        .first()
    )


@router.get("/treatment-options", response_model=TreatmentOptions)
def treatment_options(p: Principal = Depends(require("treatment.operate")), db: Session = USE_DB):
    today = local_today()
    lots = db.execute(
        select(StockLot)
        .join(CargoCategory, CargoCategory.id == StockLot.category_id)
        .where(StockLot.status == "available")
        .order_by(CargoCategory.kind, StockLot.created_at)
        .limit(300)
    ).scalars()
    tz = _treatment_zone(db)
    return TreatmentOptions(
        today=today,
        day_closed=day_closed(db, today),
        input_lots=[lot_out(db, x) for x in lots],
        fractions=[
            cat_ref(c)
            for c in db.execute(
                select(CargoCategory)
                .where(CargoCategory.active.is_(True))
                .order_by(CargoCategory.kind.desc(), CargoCategory.name_ro)
            ).scalars()
        ],
        zones=[
            Ref(id=z.id, name=z.name)
            for z in db.execute(
                select(SiteZone)
                .where(SiteZone.active.is_(True))
                .order_by(SiteZone.sort, SiteZone.name)
            ).scalars()
        ],
        treatment_zone_id=tz.id if tz else None,
    )


@router.get("/treatment-ops", response_model=list[TreatmentOpOut])
def list_ops(
    scope: str = Query(default="today", pattern="^(today|open|recent)$"),
    p: Principal = Depends(_reader),
    db: Session = USE_DB,
):
    stmt = (
        select(TreatmentOp)
        .join(TreatmentSession, TreatmentSession.id == TreatmentOp.session_id)
        .order_by(TreatmentOp.created_at.desc())
    )
    if scope == "today":
        stmt = stmt.where(TreatmentSession.day == local_today())
    elif scope == "open":
        stmt = stmt.where(TreatmentOp.status == "open")
    return [op_out(db, op, p) for op in db.execute(stmt.limit(200)).scalars()]


@router.get("/treatment-ops/{op_id}", response_model=TreatmentOpOut)
def get_op(op_id: uuid.UUID, p: Principal = Depends(_reader), db: Session = USE_DB):
    return op_out(db, _get(db, op_id), p)


@router.post("/treatment-ops", response_model=TreatmentOpOut, status_code=201)
def create_op(
    body: TreatmentOpIn,
    request: Request,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    def run() -> TreatmentOpOut:
        today = local_today()
        ensure_day_open(db, today)
        zone_id = body.zone_id
        if zone_id is None:
            tz = _treatment_zone(db)
            if tz is None:
                raise AppError(422, "zone_required", "Choose the zone where the work is done")
            zone_id = tz.id
        get_zone(db, zone_id)
        # Two people may start the first operation of the day at the same moment: insert-or-keep.
        db.execute(
            pg_insert(TreatmentSession)
            .values(id=uuid.uuid4(), day=today, status="open", opened_by=p.user.id)
            .on_conflict_do_nothing(index_elements=["day"])
        )
        session = db.execute(
            select(TreatmentSession).where(TreatmentSession.day == today).with_for_update()
        ).scalar_one()
        op = TreatmentOp(
            code=next_code(db, "TRT"),
            session_id=session.id,
            kind=body.kind,
            zone_id=zone_id,
            notes=body.notes,
            created_by=p.user.id,
        )
        db.add(op)
        _audit(db, p, op, "created", kind=body.kind)
        return op_out(db, op, p)

    return idempotent(request, db, p.user, body, run, 201)


@router.post("/treatment-ops/{op_id}/inputs", response_model=TreatmentOpOut)
def add_input(
    op_id: uuid.UUID,
    body: TreatmentInputIn,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    op = _open_for_edit(db, op_id, body.version, today_only=True)
    lot = lock_lot(db, body.lot_id)
    ensure_available(lot)
    has_pcs = (lot.pieces or 0) > 0
    kg = body.kg
    whole = (kg is None or kg >= lot.kg) or (has_pcs and body.pieces == lot.pieces)
    if kg is not None and kg > lot.kg:
        raise AppError(
            422, "too_much", f"Lot {lot.code} has only {lot.kg} kg", available=str(lot.kg)
        )
    if whole:
        taken = lot
        taken_kg, taken_pcs = lot.kg, lot.pieces
        lot.status = "in_treatment"
        lot.in_treatment_op_id = op.id
        lot.version += 1
        add_move(
            db,
            p.user,
            lot,
            "treatment_in",
            from_status="available",
            to_status="in_treatment",
            ref=op.code,
        )
    else:
        assert kg is not None
        pcs = body.pieces
        if has_pcs:
            if pcs is None:
                raise AppError(422, "pieces_required", "The lot has pieces: say how many are taken")
            if pcs > (lot.pieces or 0):
                raise AppError(
                    422, "too_many_pieces", f"Lot {lot.code} has only {lot.pieces} pieces"
                )
        elif pcs:
            raise AppError(422, "no_pieces", "This lot is counted only in kg")
        before = lot.kg
        lot.kg = (lot.kg - kg).quantize(CENT)
        if has_pcs:
            lot.pieces = (lot.pieces or 0) - (pcs or 0)
        lot.version += 1
        add_move(db, p.user, lot, "split", kg_before=before, kg_after=lot.kg, ref=op.code)
        taken = new_lot(
            db,
            p.user,
            category_id=lot.category_id,
            kg=kg,
            pieces=pcs if has_pcs else None,
            zone_id=op.zone_id,
            source="split",
            status="in_treatment",
            parent_lot_id=lot.id,
            ref=op.code,
        )
        taken.in_treatment_op_id = op.id
        add_move(db, p.user, taken, "treatment_in", to_status="in_treatment", ref=op.code)
        taken_kg, taken_pcs = kg, (pcs if has_pcs else None)
    db.add(
        TreatmentInput(
            op_id=op.id,
            lot_id=taken.id,
            source_lot_id=lot.id,
            kg=taken_kg,
            pieces=taken_pcs,
            created_by=p.user.id,
        )
    )
    op.version += 1
    _audit(db, p, op, "input_added", lot=taken.code, kg=str(taken_kg), whole=whole)
    return op_out(db, op, p)


@router.post("/treatment-ops/{op_id}/inputs/{input_id}/remove", response_model=TreatmentOpOut)
def remove_input(
    op_id: uuid.UUID,
    input_id: uuid.UUID,
    body: OpVersion,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    op = _open_for_edit(db, op_id, body.version, today_only=False)
    inp = db.get(TreatmentInput, input_id)
    if inp is None or inp.op_id != op.id:
        raise not_found("input")
    lot = lock_lot(db, inp.lot_id)
    _return_lot(db, p, op, lot)
    db.delete(inp)
    op.version += 1
    _audit(db, p, op, "input_removed", lot=lot.code)
    return op_out(db, op, p)


def _return_lot(db: Session, p: Principal, op: TreatmentOp, lot: StockLot) -> None:
    """Back to stock as it is (a split-off part stays a separate lot, with its history)."""
    lot.status = "available"
    lot.in_treatment_op_id = None
    lot.version += 1
    add_move(
        db,
        p.user,
        lot,
        "treatment_out",
        from_status="in_treatment",
        to_status="available",
        ref=op.code,
        reason="returned to stock",
    )


@router.post("/treatment-ops/{op_id}/outputs", response_model=TreatmentOpOut)
def add_output(
    op_id: uuid.UUID,
    body: TreatmentOutputIn,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    op = _open_for_edit(db, op_id, body.version, today_only=True)
    get_category(db, body.category_id)
    get_zone(db, body.zone_id)
    db.add(
        TreatmentOutput(
            op_id=op.id,
            category_id=body.category_id,
            kg=body.kg,
            pieces=body.pieces,
            zone_id=body.zone_id,
            container_type=body.container_type,
            created_by=p.user.id,
        )
    )
    op.version += 1
    _audit(db, p, op, "output_added", category_id=str(body.category_id), kg=str(body.kg))
    return op_out(db, op, p)


@router.post("/treatment-ops/{op_id}/outputs/{output_id}/remove", response_model=TreatmentOpOut)
def remove_output(
    op_id: uuid.UUID,
    output_id: uuid.UUID,
    body: OpVersion,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    op = _open_for_edit(db, op_id, body.version, today_only=False)
    out = db.get(TreatmentOutput, output_id)
    if out is None or out.op_id != op.id:
        raise not_found("output")
    db.delete(out)
    op.version += 1
    _audit(db, p, op, "output_removed", kg=str(out.kg))
    return op_out(db, op, p)


@router.post("/treatment-ops/{op_id}/close", response_model=TreatmentOpOut)
def close_op(
    op_id: uuid.UUID,
    body: OpVersion,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    op = _open_for_edit(db, op_id, body.version, today_only=False)
    ins, outs = _inputs(db, op), _outputs(db, op)
    blocks = op_blocking(ins, outs)
    if blocks:
        bal = balance(ins, outs)
        raise AppError(
            409,
            "balance_not_ok",
            "The operation cannot be closed yet",
            blocking=blocks,
            in_kg=str(bal.in_kg),
            out_kg=str(bal.out_kg),
            rest_kg=str(bal.rest_kg),
        )
    for i in ins:
        lot = lock_lot(db, i.lot_id)
        lot.status = "consumed"
        lot.version += 1
        add_move(
            db,
            p.user,
            lot,
            "consumed",
            from_status="in_treatment",
            to_status="consumed",
            ref=op.code,
        )
    for o in outs:
        cont_id = (
            new_container(db, p.user, o.container_type, o.zone_id).id if o.container_type else None
        )
        lot = new_lot(
            db,
            p.user,
            category_id=o.category_id,
            kg=o.kg,
            pieces=o.pieces,
            zone_id=o.zone_id,
            container_id=cont_id,
            source="treatment",
            from_op_id=op.id,
            ref=op.code,
        )
        o.lot_id = lot.id
    op.status = "closed"
    op.closed_by = p.user.id
    op.closed_at = datetime.now(UTC)
    op.version += 1
    bal = balance(ins, outs)
    _audit(db, p, op, "closed", in_kg=str(bal.in_kg), outputs=len(outs))
    return op_out(db, op, p)


@router.post("/treatment-ops/{op_id}/cancel", response_model=TreatmentOpOut)
def cancel_op(
    op_id: uuid.UUID,
    body: OpCancel,
    p: Principal = Depends(require("treatment.operate")),
    db: Session = USE_DB,
):
    op = _open_for_edit(db, op_id, body.version, today_only=False)
    for i in _inputs(db, op):
        _return_lot(db, p, op, lock_lot(db, i.lot_id))
    op.status = "cancelled"
    op.cancel_reason = body.reason
    op.version += 1
    _audit(db, p, op, "cancelled", reason=body.reason)
    return op_out(db, op, p)
