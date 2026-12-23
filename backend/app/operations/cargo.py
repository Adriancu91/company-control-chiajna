"""Module C: cargo categories, cargo lines and weighings (manual only, no scale simulation)."""

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import Attachment, CargoCategory, CargoItem, Transport, User, WeighingRecord
from app.operations.common import idempotent
from app.operations.schemas import (
    CargoItemIn,
    CargoItemOut,
    CargoItemUpdate,
    CategoryIn,
    CategoryOut,
    Ref,
    TransportDetail,
    WeighingOut,
)
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["cargo"])

CARGO_EDITABLE = {"draft", "pending_documentation"}
TICKET_MIME = ("image/", "application/pdf", "application/vnd.openxmlformats")
READERS = {"nomenclature.manage", "transport.read", "price.read", "cargo.read", "stock.manage"}


def category_out(c: CargoCategory) -> CategoryOut:
    return CategoryOut(
        id=c.id,
        code=c.code,
        name_ro=c.name_ro,
        name_en=c.name_en,
        waste_code=c.waste_code,
        product_code=c.product_code,
        ref_lot=c.ref_lot,
        default_unit=c.default_unit,  # type: ignore[arg-type]
        kind=c.kind,  # type: ignore[arg-type]
        active=c.active,
    )


def _ref(db: Session, user_id: uuid.UUID) -> Ref:
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def cargo_lines(db: Session, transport_id: uuid.UUID) -> list[CargoItem]:
    return list(
        db.execute(
            select(CargoItem)
            .where(CargoItem.transport_id == transport_id)
            .order_by(CargoItem.line_no)
        )
        .unique()
        .scalars()
    )


def cargo_out(db: Session, c: CargoItem) -> CargoItemOut:
    weighings = db.execute(
        select(WeighingRecord)
        .where(WeighingRecord.cargo_item_id == c.id)
        .order_by(WeighingRecord.id)
    ).scalars()
    return CargoItemOut(
        id=c.id,
        line_no=c.line_no,
        category=category_out(c.category),
        description=c.description,
        quantity=c.quantity,
        unit=c.unit,
        gross_weight=c.gross_weight,
        tare_weight=c.tare_weight,
        net_weight=c.net_weight,
        ticket_number=c.ticket_number,
        ticket_attachment_id=c.ticket_attachment_id,
        responsible=_ref(db, c.responsible_user_id),
        status=c.status,
        version=c.version,
        weighings=[
            WeighingOut(
                kind=w.kind,
                weight_kg=w.weight_kg,
                source=w.source,
                ticket_number=w.ticket_number,
                recorded_by=_ref(db, w.recorded_by),
                recorded_at=w.recorded_at,
            )
            for w in weighings
        ],
    )


def line_problems(c: CargoItem) -> list[str]:
    """What a line still lacks before the documentation can be submitted."""
    missing = []
    if c.gross_weight is None:
        missing.append("gross_weight")
    if c.tare_weight is None:
        missing.append("tare_weight")
    if c.gross_weight is not None and c.tare_weight is not None:
        if c.gross_weight - c.tare_weight <= 0:
            missing.append("net_weight")
    if c.ticket_attachment_id is None:
        missing.append("ticket")
    return missing


# ---------------------------------------------------------------- categories


def _reader(p: Principal = Depends(get_active_principal)) -> Principal:
    if not p.permissions & READERS:
        raise forbidden("missing_permission", "Missing permission: transport.read")
    return p


@router.get("/cargo-categories", response_model=list[CategoryOut])
def list_categories(p: Principal = Depends(_reader), db: Session = USE_DB):
    rows = db.execute(select(CargoCategory).order_by(CargoCategory.name_ro)).scalars()
    return [category_out(c) for c in rows]


@router.post("/cargo-categories", response_model=CategoryOut, status_code=201)
def create_category(
    body: CategoryIn,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    c = CargoCategory(**body.model_dump())
    db.add(c)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "category_exists", "A category with this code exists") from None
    record(
        db,
        actor=p.user,
        action="cargo_category.created",
        entity_type="cargo_category",
        entity_id=str(c.id),
        after=body.model_dump(),
    )
    return category_out(c)


# ---------------------------------------------------------------- cargo lines


def _transport_for_cargo(db: Session, p: Principal, transport_id: uuid.UUID) -> Transport:
    from app.operations.transports import _get, can_see

    t = _get(db, transport_id, lock=True)
    if not can_see(p, t):
        raise not_found("transport")
    if t.status not in CARGO_EDITABLE:
        raise AppError(
            409, "invalid_status", f"Cargo is locked in status {t.status}", current_status=t.status
        )
    return t


def _check_body(db: Session, t: Transport, body: CargoItemIn, p: Principal) -> None:
    cat = db.get(CargoCategory, body.category_id)
    if cat is None or not cat.active:
        raise AppError(422, "unknown_category", "Unknown cargo category")
    if (body.gross_weight is not None or body.tare_weight is not None) and not p.has("cargo.weigh"):
        raise forbidden("missing_permission", "Missing permission: cargo.weigh")
    if body.gross_weight is not None and body.tare_weight is not None:
        if body.tare_weight > body.gross_weight:
            raise AppError(422, "tare_exceeds_gross", "Tare cannot exceed gross weight")
    if body.ticket_attachment_id is not None:
        a = db.get(Attachment, body.ticket_attachment_id)
        if (
            a is None
            or a.entity_type != "transport"
            or a.entity_id != t.id
            or a.purpose != "ticket_origin"
            or not a.mime_type.startswith(TICKET_MIME)
        ):
            raise AppError(422, "attachment_invalid", "The scale ticket is not valid")


def _log_weights(db: Session, c: CargoItem, before: dict, body: CargoItemIn, actor: User) -> None:
    for kind in ("gross", "tare"):
        new = getattr(body, f"{kind}_weight")
        if new is not None and new != before.get(f"{kind}_weight"):
            db.add(
                WeighingRecord(
                    cargo_item_id=c.id,
                    kind=kind,
                    weight_kg=new,
                    source="manual",
                    ticket_number=body.ticket_number,
                    ticket_attachment_id=body.ticket_attachment_id,
                    recorded_by=actor.id,
                )
            )


def _plain(c: CargoItem | CargoItemIn) -> dict:
    out = {}
    for f in (
        "category_id",
        "description",
        "quantity",
        "unit",
        "gross_weight",
        "tare_weight",
        "ticket_number",
        "ticket_attachment_id",
    ):
        v = getattr(c, f)
        out[f] = str(v) if isinstance(v, (Decimal, uuid.UUID)) else v
    return out


def _detail(db: Session, t: Transport, p: Principal) -> TransportDetail:
    from app.operations.transports import detail

    return detail(db, t, p)


@router.post("/transports/{transport_id}/cargo", response_model=TransportDetail, status_code=201)
def add_cargo_line(
    transport_id: uuid.UUID,
    body: CargoItemIn,
    request: Request,
    p: Principal = Depends(require("cargo.edit")),
    db: Session = USE_DB,
):
    def run():
        t = _transport_for_cargo(db, p, transport_id)
        _check_body(db, t, body, p)
        n = db.execute(
            select(func.coalesce(func.max(CargoItem.line_no), 0)).where(
                CargoItem.transport_id == t.id
            )
        ).scalar_one()
        c = CargoItem(
            transport_id=t.id, line_no=n + 1, responsible_user_id=p.user.id, **body.model_dump()
        )
        db.add(c)
        db.flush()
        _log_weights(db, c, {}, body, p.user)
        t.version += 1
        record(
            db,
            actor=p.user,
            action="cargo.line_added",
            entity_type="transport",
            entity_id=str(t.id),
            operation_code=t.code,
            after={"line_no": c.line_no, **_plain(body)},
        )
        db.flush()
        return _detail(db, t, p)

    return idempotent(request, db, p.user, body, run, 201)


def _line(db: Session, cargo_id: uuid.UUID) -> CargoItem:
    c = db.get(CargoItem, cargo_id)
    if c is None:
        raise not_found("cargo_item")
    return c


@router.patch("/cargo/{cargo_id}", response_model=TransportDetail)
def update_cargo_line(
    cargo_id: uuid.UUID,
    body: CargoItemUpdate,
    p: Principal = Depends(require("cargo.edit")),
    db: Session = USE_DB,
):
    c = _line(db, cargo_id)
    t = _transport_for_cargo(db, p, c.transport_id)
    if c.version != body.version:
        raise AppError(
            409, "version_conflict", "Changed by someone else", current_version=c.version
        )
    _check_body(db, t, body, p)
    before = _plain(c)
    for f, v in body.model_dump(exclude={"version"}).items():
        setattr(c, f, v)
    c.version += 1
    c.status = "draft"
    _log_weights(
        db,
        c,
        {
            "gross_weight": Decimal(before["gross_weight"]) if before["gross_weight"] else None,
            "tare_weight": Decimal(before["tare_weight"]) if before["tare_weight"] else None,
        },
        body,
        p.user,
    )
    t.version += 1
    db.flush()
    record(
        db,
        actor=p.user,
        action="cargo.line_updated",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        before={"line_no": c.line_no, **before},
        after={"line_no": c.line_no, **_plain(c)},
    )
    db.refresh(c)
    return _detail(db, t, p)


@router.delete("/cargo/{cargo_id}", response_model=TransportDetail)
def delete_cargo_line(
    cargo_id: uuid.UUID,
    p: Principal = Depends(require("cargo.edit")),
    db: Session = USE_DB,
):
    c = _line(db, cargo_id)
    t = _transport_for_cargo(db, p, c.transport_id)
    weighed = db.execute(
        select(func.count()).select_from(WeighingRecord).where(WeighingRecord.cargo_item_id == c.id)
    ).scalar_one()
    if weighed:
        # Weighings are evidence and are never deleted; set the line to zero instead.
        raise AppError(409, "cargo_has_weighings", "A weighed line cannot be deleted")
    before = _plain(c)
    db.delete(c)
    t.version += 1
    db.flush()
    record(
        db,
        actor=p.user,
        action="cargo.line_deleted",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        before={"line_no": c.line_no, **before},
    )
    return _detail(db, t, p)
