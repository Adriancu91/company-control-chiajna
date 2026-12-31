"""Phase 5A: reception sheets (fișa de recepție).

draft -> finalized (lines become stock lots) | cancelled
Finalizing needs the vehicle, gross >= tare, at least one line, and an open day. The truck
net is compared with lines + deductions using the same limit as deliveries (0.5% or 50 kg,
whichever is reached first); above it an explanation is required and an incident is raised.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import (
    Attachment,
    CargoCategory,
    Partner,
    Reception,
    ReceptionLine,
    SiteZone,
    StockLot,
    Transport,
)
from app.operations.attachments import attachment_out
from app.operations.common import idempotent, next_code, normalize_registration
from app.operations.gate import _incident_refs
from app.operations.incidents import create_source_incident
from app.operations.schemas import Ref
from app.operations.siatd import siatd_info
from app.operations.site_schemas import (
    CategoryRef,
    Deduction,
    QuickCategoryIn,
    QuickPartnerIn,
    RecentVehicle,
    ReceptionCancel,
    ReceptionFinalize,
    ReceptionIn,
    ReceptionLineOut,
    ReceptionOptions,
    ReceptionOut,
    ReceptionUpdate,
    WeighCheck,
)
from app.operations.stock import (
    cat_ref,
    ensure_day_open,
    get_category,
    get_zone,
    local_today,
    new_container,
    new_lot,
    take_fifo,
    user_ref,
    zone_ref,
)
from app.operations.transports import tolerance_kg
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["receptions"])
ZERO = Decimal("0.00")
# Photos the person at the scale is asked for. Missing ones never block finalizing: the office
# can still collect the driver's papers in person.
PHOTOS = {
    "out": ("load_tare", "load_gross", "plate_photo", "driver_docs"),
    "in": ("plate_photo", "seal_photo", "reception_photo"),
}


def _reader(p: Principal = Depends(get_active_principal)) -> Principal:
    if not (
        p.has("reception.manage")
        or p.has("stock.read")
        or p.has("site.read")
        or p.has("documentation.approve")
    ):
        raise forbidden("missing_permission", "Missing permission: reception.manage")
    return p


def _lines(db: Session, r: Reception) -> list[ReceptionLine]:
    return list(
        db.execute(
            select(ReceptionLine)
            .where(ReceptionLine.reception_id == r.id)
            .order_by(ReceptionLine.line_no)
        ).scalars()
    )


def weigh_check(r: Reception, lines: list[ReceptionLine]) -> WeighCheck:
    lines_kg = sum((ln.kg for ln in lines), ZERO)
    ded_kg = sum((Decimal(str(d["kg"])) for d in r.deductions), ZERO)
    if r.gross_kg is None or r.tare_kg is None:
        return WeighCheck(
            truck_net_kg=None,
            lines_kg=lines_kg,
            deductions_kg=ded_kg,
            diff_kg=None,
            limit_kg=None,
            ok=True,
        )
    net = r.gross_kg - r.tare_kg
    diff = net - lines_kg - ded_kg
    limit = tolerance_kg(net) if net > 0 else ZERO
    return WeighCheck(
        truck_net_kg=net,
        lines_kg=lines_kg,
        deductions_kg=ded_kg,
        diff_kg=diff,
        limit_kg=limit,
        ok=abs(diff) <= limit,
    )


def default_zone(db: Session) -> SiteZone:
    """The main warehouse zone; made on the spot if the site has no zones yet."""
    zone = (
        db.execute(
            select(SiteZone)
            .where(SiteZone.active.is_(True))
            .order_by(SiteZone.kind != "warehouse", SiteZone.sort)
        )
        .scalars()
        .first()
    )
    if zone is None:
        zone = db.execute(select(SiteZone).where(SiteZone.code == "DEPOZIT")).scalar_one_or_none()
        if zone is None:
            zone = SiteZone(code="DEPOZIT", name="Depozit", kind="warehouse")
            db.add(zone)
        zone.active = True
        db.flush()
    return zone


def blocking(r: Reception, lines: list[ReceptionLine], check: WeighCheck) -> list[str]:
    """What really stops a sheet: only having no goods on it at all.

    Everything else (plate, weighings, an unexplained difference) is a warning: work goes
    on, the missing part can be filled in later and management sees it (Adrian, 28.12).
    """
    return [] if lines else ["lines_missing"]


def warnings(r: Reception, lines: list[ReceptionLine], check: WeighCheck) -> list[str]:
    """What is missing or odd on the sheet; shown, never blocking."""
    w: list[str] = []
    if not (r.vehicle_plate or "").strip():
        w.append("vehicle_missing")
    if r.gross_kg is None or r.tare_kg is None:
        w.append("weighing_missing")
    if not check.ok and not (r.diff_explanation or "").strip():
        w.append("diff_explanation_missing")
    return w


def _actions(p: Principal, r: Reception) -> list[str]:
    if r.status == "draft" and p.has("reception.manage"):
        return ["edit", "finalize", "cancel"]
    if (
        r.direction == "out"
        and r.status == "finalized"
        and r.docs_done_at is None
        and (p.has("documentation.approve") or p.has("reception.manage"))
    ):
        return ["docs_done"]
    return []


def reception_out(db: Session, r: Reception, p: Principal) -> ReceptionOut:
    lines = _lines(db, r)
    check = weigh_check(r, lines)
    partner = db.get(Partner, r.partner_id)
    tr = db.get(Transport, r.transport_id) if r.transport_id else None
    atts_q = db.execute(
        select(Attachment)
        .where(Attachment.entity_type == "reception", Attachment.entity_id == r.id)
        .order_by(Attachment.uploaded_at)
    ).scalars()
    atts = list(atts_q)
    have = {a.purpose for a in atts}
    return ReceptionOut(
        id=r.id,
        code=r.code,
        day=r.day,
        status=r.status,
        partner=Ref(id=r.partner_id, name=partner.name if partner else "?"),
        carrier=_partner_ref(db, r.carrier_id),
        transport=Ref(id=tr.id, name=tr.code) if tr else None,
        vehicle_plate=r.vehicle_plate,
        driver_name=r.driver_name,
        gross_kg=r.gross_kg,
        tare_kg=r.tare_kg,
        ticket_number=r.ticket_number,
        deductions=[Deduction(**d) for d in r.deductions],
        lines=[
            ReceptionLineOut(
                id=ln.id,
                line_no=ln.line_no,
                category=cat_ref(ln.category),
                kg=ln.kg,
                pieces=ln.pieces,
                zone=zone_ref(db, ln.zone_id),
                container_type=ln.container_type,
                lot=_lot_ref(db, ln.lot_id),
                short_kg=ln.short_kg,
            )
            for ln in lines
        ],
        notes=r.notes,
        diff_explanation=r.diff_explanation,
        check=check,
        blocking=blocking(r, lines, check) if r.status == "draft" else [],
        warnings=warnings(r, lines, check),
        created_by=user_ref(db, r.created_by),  # type: ignore[arg-type]
        created_at=r.created_at,
        finalized_by=user_ref(db, r.finalized_by),
        finalized_at=r.finalized_at,
        cancel_reason=r.cancel_reason,
        attachments=[attachment_out(db, a) for a in atts],
        incidents=_incident_refs(db, "reception", r.id),
        actions=_actions(p, r),
        siatd=siatd_info(db, r, local_today()) if r.direction == "in" else None,
        direction=r.direction,
        docs_done_at=r.docs_done_at,
        docs_done_by=user_ref(db, r.docs_done_by),
        photos_missing=[x for x in PHOTOS[r.direction] if x not in have],
        version=r.version,
    )


def _partner_ref(db: Session, partner_id: uuid.UUID | None) -> Ref | None:
    x = db.get(Partner, partner_id) if partner_id else None
    return Ref(id=x.id, name=x.name) if x else None


def _lot_ref(db: Session, lot_id: uuid.UUID | None) -> Ref | None:
    if lot_id is None:
        return None
    lot = db.get(StockLot, lot_id)
    return Ref(id=lot_id, name=lot.code if lot else "?")


def _get(db: Session, reception_id: uuid.UUID, lock: bool = False) -> Reception:
    stmt = select(Reception).where(Reception.id == reception_id)
    if lock:
        stmt = stmt.with_for_update()
    r = db.execute(stmt).scalar_one_or_none()
    if r is None:
        raise not_found("reception")
    return r


def _apply(db: Session, r: Reception, body: ReceptionIn) -> None:
    partner = db.get(Partner, body.partner_id)
    if partner is None or not partner.active:
        raise AppError(422, "invalid_partner", "Unknown or inactive partner")
    if body.carrier_id is not None:
        carrier = db.get(Partner, body.carrier_id)
        if carrier is None or not carrier.active:
            raise AppError(
                422, "invalid_partner", "Unknown or inactive carrier", field="carrier_id"
            )
    if body.transport_id and r.direction == "in":
        tr = db.get(Transport, body.transport_id)
        if tr is None or tr.direction != "incoming" or tr.status == "cancelled":
            raise AppError(422, "invalid_transport", "Only an incoming, active transport")
        other = db.execute(
            select(Reception.id).where(
                Reception.transport_id == body.transport_id,
                Reception.id != r.id,
                Reception.status != "cancelled",
            )
        ).first()
        if other:
            raise AppError(409, "transport_has_reception", "This transport already has a sheet")
    if body.gross_kg is not None and body.tare_kg is not None and body.gross_kg < body.tare_kg:
        raise AppError(422, "gross_lt_tare", "Gross must be at least the tare")
    r.partner_id = body.partner_id
    r.carrier_id = body.carrier_id
    r.transport_id = body.transport_id if r.direction == "in" else None
    r.vehicle_plate = normalize_registration(body.vehicle_plate) if body.vehicle_plate else None
    r.driver_name = (body.driver_name or "").strip() or None
    r.gross_kg, r.tare_kg = body.gross_kg, body.tare_kg
    r.ticket_number = body.ticket_number
    r.deductions = [d.model_dump(mode="json") for d in body.deductions]
    r.notes = body.notes
    for old in _lines(db, r):
        db.delete(old)
    db.flush()
    for i, ln in enumerate(body.lines, start=1):
        get_category(db, ln.category_id, kinds=("equipment", "component", "fraction", "other"))
        if r.direction == "in":
            if ln.zone_id is None:
                ln.zone_id = default_zone(db).id  # nobody has to pick a zone
            get_zone(db, ln.zone_id)
        db.add(
            ReceptionLine(
                reception_id=r.id,
                line_no=i,
                category_id=ln.category_id,
                kg=ln.kg,
                pieces=ln.pieces,
                zone_id=ln.zone_id if r.direction == "in" else None,
                container_type=ln.container_type if r.direction == "in" else None,
            )
        )
    db.flush()


def _audit(db: Session, p: Principal, r: Reception, action: str, **after) -> None:
    db.flush()
    record(
        db,
        actor=p.user,
        action=f"reception.{action}",
        entity_type="reception",
        entity_id=str(r.id),
        operation_code=r.code,
        after={"status": r.status, **after},
    )


@router.get("/reception-options", response_model=ReceptionOptions)
def reception_options(p: Principal = Depends(require("reception.manage")), db: Session = USE_DB):
    now = datetime.now(UTC)
    linked = select(Reception.transport_id).where(
        Reception.transport_id.is_not(None), Reception.status != "cancelled"
    )
    transports = db.execute(
        select(Transport)
        .where(
            Transport.direction == "incoming",
            Transport.status.not_in(("cancelled", "draft")),
            Transport.id.not_in(linked),
            Transport.scheduled_at > now - timedelta(days=7),
        )
        .order_by(Transport.scheduled_at)
    ).scalars()
    zones = list(
        db.execute(
            select(SiteZone).where(SiteZone.active.is_(True)).order_by(SiteZone.sort, SiteZone.name)
        ).scalars()
    )
    default = next((z.id for z in zones if z.kind == "warehouse"), zones[0].id if zones else None)
    active = list(
        db.execute(select(Partner).where(Partner.active.is_(True)).order_by(Partner.name)).scalars()
    )
    recent: dict[str, RecentVehicle] = {}
    for r in db.execute(
        select(Reception)
        .where(Reception.vehicle_plate.is_not(None), Reception.status != "cancelled")
        .order_by(Reception.created_at.desc())
        .limit(300)
    ).scalars():
        if r.vehicle_plate and r.vehicle_plate not in recent and len(recent) < 100:
            recent[r.vehicle_plate] = RecentVehicle(
                plate=r.vehicle_plate,
                driver_name=r.driver_name,
                carrier_id=r.carrier_id,
                partner_id=r.partner_id,
            )
    return ReceptionOptions(
        # suppliers first; a carrier can also be the supplier (it brings its own goods)
        partners=[Ref(id=x.id, name=x.name) for x in active],
        carriers=[Ref(id=x.id, name=x.name) for x in active if x.type in ("carrier", "other")],
        recent_vehicles=list(recent.values()),
        transports=[Ref(id=t.id, name=t.code) for t in transports],
        categories=[
            cat_ref(c)
            for c in db.execute(
                select(CargoCategory)
                .where(CargoCategory.active.is_(True))
                .order_by(CargoCategory.kind, CargoCategory.name_ro)
            ).scalars()
        ],
        zones=[Ref(id=z.id, name=z.name) for z in zones],
        default_zone_id=default,
        stock_kg={
            str(cid): kg
            for cid, kg in db.execute(
                select(StockLot.category_id, func.sum(StockLot.kg))
                .where(StockLot.status == "available")
                .group_by(StockLot.category_id)
            ).all()
        },
    )


@router.get("/receptions", response_model=list[ReceptionOut])
def list_receptions(
    scope: str = Query(default="recent", pattern="^(recent|today|draft|docs)$"),
    direction: str | None = Query(default=None, pattern="^(in|out)$"),
    p: Principal = Depends(_reader),
    db: Session = USE_DB,
):
    stmt = select(Reception).order_by(Reception.created_at.desc())
    if direction:
        stmt = stmt.where(Reception.direction == direction)
    if scope == "docs":
        # loaded trucks whose transport documents the office has not made yet
        stmt = stmt.where(
            Reception.direction == "out",
            Reception.status == "finalized",
            Reception.docs_done_at.is_(None),
        )
    elif scope == "today":
        stmt = stmt.where(Reception.day == local_today())
    elif scope == "draft":
        stmt = stmt.where(Reception.status == "draft")
    return [reception_out(db, r, p) for r in db.execute(stmt.limit(200)).scalars()]


@router.get("/receptions/{reception_id}", response_model=ReceptionOut)
def get_reception(reception_id: uuid.UUID, p: Principal = Depends(_reader), db: Session = USE_DB):
    return reception_out(db, _get(db, reception_id), p)


@router.post("/receptions", response_model=ReceptionOut, status_code=201)
def create_reception(
    body: ReceptionIn,
    request: Request,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
):
    def run() -> ReceptionOut:
        today = local_today()
        ensure_day_open(db, today)
        r = Reception(
            code=next_code(db, "FR" if body.direction == "in" else "FL"),
            day=today,
            direction=body.direction,
            partner_id=body.partner_id,
            created_by=p.user.id,
            deductions=[],
        )
        db.add(r)
        db.flush()
        _apply(db, r, body)
        _audit(db, p, r, "created", lines=len(body.lines))
        return reception_out(db, r, p)

    return idempotent(request, db, p.user, body, run, 201)


@router.put("/receptions/{reception_id}", response_model=ReceptionOut)
def update_reception(
    reception_id: uuid.UUID,
    body: ReceptionUpdate,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
):
    r = _get(db, reception_id, lock=True)
    if r.status != "draft":
        raise AppError(409, "invalid_status", "Only a draft sheet can be edited")
    if r.version != body.version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    ensure_day_open(db, r.day)
    _apply(db, r, body)
    r.version += 1
    _audit(db, p, r, "edited", lines=len(body.lines))
    return reception_out(db, r, p)


@router.post("/receptions/{reception_id}/finalize", response_model=ReceptionOut)
def finalize_reception(
    reception_id: uuid.UUID,
    body: ReceptionFinalize,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
):
    r = _get(db, reception_id, lock=True)
    if r.status != "draft":
        raise AppError(409, "invalid_status", "Only a draft sheet can be finalized")
    if r.version != body.version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    ensure_day_open(db, r.day)
    if body.diff_explanation is not None:
        r.diff_explanation = body.diff_explanation.strip() or None
    lines = _lines(db, r)
    check = weigh_check(r, lines)
    blocks = blocking(r, lines, check)
    if blocks:
        raise AppError(409, "reception_incomplete", "The sheet is not complete", blocking=blocks)
    if r.direction == "out":
        _ship_lines(db, p, r, lines)
    for ln in lines if r.direction == "in" else []:
        assert ln.zone_id is not None  # checked when the sheet was saved
        cont_id = None
        if ln.container_type:
            # One new container per line: each line is one container on the site.
            cont_id = new_container(db, p.user, ln.container_type, ln.zone_id).id
        lot = new_lot(
            db,
            p.user,
            category_id=ln.category_id,
            kg=ln.kg,
            pieces=ln.pieces,
            zone_id=ln.zone_id,
            container_id=cont_id,
            source="reception",
            reception_id=r.id,
            ref=r.code,
        )
        ln.lot_id = lot.id
    r.status = "finalized"
    r.finalized_by = p.user.id
    r.finalized_at = datetime.now(UTC)
    r.version += 1
    if not check.ok and r.direction == "in":
        create_source_incident(
            db,
            category="weight_discrepancy",
            description=(
                f"Fișa {r.code}: netul camionului {check.truck_net_kg} kg, recepționat "
                f"{check.lines_kg} kg + scăzăminte {check.deductions_kg} kg; diferență "
                f"{check.diff_kg} kg (prag {check.limit_kg} kg). "
                f"Explicație: {r.diff_explanation or 'nescrisă'}"
            ),
            actor=p.user,
            source_type="reception",
            source_id=r.id,
            severity="medium",
        )
    _audit(
        db,
        p,
        r,
        "finalized",
        lots=len(lines),
        lines_kg=str(check.lines_kg),
        diff_kg=str(check.diff_kg) if check.diff_kg is not None else None,
    )
    return reception_out(db, r, p)


def _ship_lines(db: Session, p: Principal, r: Reception, lines: list[ReceptionLine]) -> None:
    """The truck leaves with these goods: they leave the stock, oldest lots first.

    Stock that is not in the app yet (existing stock not counted in) never blocks a truck:
    the missing kg are shipped from an estimated lot made on the spot and shown on the sheet.
    """
    for ln in lines:
        takes, missing = take_fifo(
            db,
            p.user,
            ln.category_id,
            ln.kg,
            to_status="shipped",
            zone_id=None,
            ref=r.code,
            action="shipped",
        )
        first = takes[0][0] if takes else None
        if missing > 0:
            zone = default_zone(db)
            extra = new_lot(
                db,
                p.user,
                category_id=ln.category_id,
                kg=missing,
                pieces=None,
                zone_id=zone.id,
                source="opening",
                status="shipped",
                ref=r.code,
            )
            extra.estimated = True
            extra.status_note = "Ieșire peste stocul din aplicație"
            ln.short_kg = missing
            first = first or extra
        if first is not None:
            ln.lot_id = first.id
            ln.zone_id = first.zone_id


@router.post("/receptions/{reception_id}/docs-done", response_model=ReceptionOut)
def docs_done(reception_id: uuid.UUID, p: Principal = Depends(_reader), db: Session = USE_DB):
    if not (p.has("documentation.approve") or p.has("reception.manage")):
        raise forbidden("missing_permission", "Missing permission: documentation.approve")
    r = _get(db, reception_id, lock=True)
    if r.direction != "out" or r.status != "finalized":
        raise AppError(409, "invalid_status", "Only a finalized load sheet")
    if r.docs_done_at is None:
        r.docs_done_at = datetime.now(UTC)
        r.docs_done_by = p.user.id
        r.version += 1
        _audit(db, p, r, "docs_done")
    return reception_out(db, r, p)


@router.post("/receptions/{reception_id}/cancel", response_model=ReceptionOut)
def cancel_reception(
    reception_id: uuid.UUID,
    body: ReceptionCancel,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
):
    r = _get(db, reception_id, lock=True)
    if r.status != "draft":
        raise AppError(409, "invalid_status", "Only a draft sheet can be cancelled")
    if r.version != body.version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    r.status = "cancelled"
    r.cancel_reason = body.reason
    r.version += 1
    _audit(db, p, r, "cancelled", reason=body.reason)
    return reception_out(db, r, p)


def _slug(name: str) -> str:
    table = str.maketrans("ăâîșşțţĂÂÎȘŞȚŢ", "aaissttaaisstt")
    base = re.sub(r"[^a-z0-9]+", "_", name.translate(table).lower()).strip("_")
    return (base or "categorie")[:24]


@router.post("/reception-options/categories", response_model=CategoryRef, status_code=201)
def quick_category(
    body: QuickCategoryIn,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
):
    """The receptionist adds a missing category without leaving the sheet (audited)."""
    name = " ".join(body.name.split())
    same = db.execute(
        select(CargoCategory).where(func.lower(CargoCategory.name_ro) == name.lower())
    ).scalar_one_or_none()
    if same is not None:
        raise AppError(409, "category_exists", "A category with this name exists", id=str(same.id))
    base, n = _slug(name), 1
    code = base
    while db.execute(select(CargoCategory.id).where(CargoCategory.code == code)).first():
        n += 1
        code = f"{base}_{n}"
    c = CargoCategory(
        code=code,
        name_ro=name,
        name_en=name,
        kind=body.kind,
        waste_code=(body.waste_code or "").strip() or None,
        product_code=(body.product_code or "").strip() or None,
        ref_lot=(body.ref_lot or "").strip() or None,
    )
    db.add(c)
    db.flush()
    record(
        db,
        actor=p.user,
        action="cargo_category.created",
        entity_type="cargo_category",
        entity_id=str(c.id),
        after={**body.model_dump(), "code": code, "from": "reception"},
    )
    return cat_ref(c)


@router.post("/reception-options/partners", response_model=Ref, status_code=201)
def quick_partner(
    body: QuickPartnerIn,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
):
    """A new supplier or carrier typed on the reception sheet is saved for next time."""
    name = " ".join(body.name.split())
    found = db.execute(select(Partner).where(func.lower(Partner.name) == name.lower())).scalar()
    if found is not None:
        raise AppError(409, "partner_exists", "A partner with this name exists", id=str(found.id))
    x = Partner(name=name, tax_id=body.tax_id, type=body.type, city=body.city, created_by=p.user.id)
    db.add(x)
    db.flush()
    record(
        db,
        actor=p.user,
        action="partner.created",
        entity_type="partner",
        entity_id=str(x.id),
        after={"name": x.name, "type": x.type, "from": "reception"},
    )
    return Ref(id=x.id, name=x.name)
