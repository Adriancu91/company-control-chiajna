"""Master data needed by transports: partners (with delivery locations) and vehicles."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import Partner, PartnerLocation, User, Vehicle
from app.operations.common import normalize_registration
from app.operations.schemas import (
    LocationIn,
    LocationOut,
    PartnerIn,
    PartnerOut,
    PartnerUpdate,
    PersonOut,
    TransportOptions,
    VehicleIn,
    VehicleOut,
)
from app.rbac.deps import Principal, get_active_principal, require
from app.rbac.service import effective_permissions

router = APIRouter(tags=["nomenclature"])

READERS = {"nomenclature.manage", "transport.read", "price.read"}


def _reader(p: Principal = Depends(get_active_principal)) -> Principal:
    if not p.permissions & READERS:
        raise forbidden("missing_permission", "Missing permission: transport.read")
    return p


def partner_out(x: Partner) -> PartnerOut:
    return PartnerOut(
        id=x.id,
        name=x.name,
        tax_id=x.tax_id,
        type=x.type,
        city=x.city,
        address=x.address,
        country=x.country,
        reg_com=x.reg_com,
        env_permit=x.env_permit,
        contact=x.contact,
        active=x.active,
        locations=[
            LocationOut(
                id=loc.id,
                name=loc.name,
                address=loc.address,
                country=loc.country,
                recovery_operation=loc.recovery_operation,
                active=loc.active,
            )
            for loc in x.locations
        ],
    )


def vehicle_out(v: Vehicle) -> VehicleOut:
    return VehicleOut(
        id=v.id, registration=v.registration, kind=v.kind, owner=v.owner, active=v.active
    )


@router.get("/partners", response_model=list[PartnerOut])
def list_partners(p: Principal = Depends(_reader), db: Session = USE_DB):
    return [partner_out(x) for x in db.execute(select(Partner).order_by(Partner.name)).scalars()]


@router.post("/partners", response_model=PartnerOut, status_code=201)
def create_partner(
    body: PartnerIn,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    if db.execute(select(Partner).where(Partner.name == body.name.strip())).first():
        raise AppError(409, "partner_exists", "A partner with this name exists")
    x = Partner(
        name=body.name.strip(),
        tax_id=body.tax_id,
        type=body.type,
        city=body.city,
        address=body.address,
        country=body.country.upper(),
        reg_com=body.reg_com,
        env_permit=body.env_permit,
        contact=body.contact,
        created_by=p.user.id,
    )
    db.add(x)
    db.flush()
    for loc in body.locations:
        db.add(
            PartnerLocation(
                partner_id=x.id,
                name=loc.name.strip(),
                address=loc.address,
                country=loc.country.upper() if loc.country else None,
                recovery_operation=loc.recovery_operation,
            )
        )
    db.flush()
    db.refresh(x)
    record(
        db,
        actor=p.user,
        action="partner.created",
        entity_type="partner",
        entity_id=str(x.id),
        after={"name": x.name, "locations": [loc.name for loc in body.locations]},
    )
    return partner_out(x)


@router.post("/partners/{partner_id}/locations", response_model=PartnerOut, status_code=201)
def add_location(
    partner_id: uuid.UUID,
    body: LocationIn,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    x = db.get(Partner, partner_id)
    if x is None:
        raise not_found("partner")
    db.add(
        PartnerLocation(
            partner_id=x.id,
            name=body.name.strip(),
            address=body.address,
            country=body.country.upper() if body.country else None,
            recovery_operation=body.recovery_operation,
        )
    )
    try:
        db.flush()
    except IntegrityError as e:
        raise AppError(409, "location_exists", "This location already exists") from e
    db.refresh(x)
    record(
        db,
        actor=p.user,
        action="partner.location_added",
        entity_type="partner",
        entity_id=str(x.id),
        after={"location": body.name},
    )
    return partner_out(x)


PARTNER_FIELDS = (
    "name",
    "tax_id",
    "type",
    "city",
    "address",
    "country",
    "reg_com",
    "env_permit",
    "contact",
    "active",
)


@router.put("/partners/{partner_id}", response_model=PartnerOut)
def update_partner(
    partner_id: uuid.UUID,
    body: PartnerUpdate,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    """The details printed on delivery documents (address, registration, permit...)."""
    x = db.get(Partner, partner_id)
    if x is None:
        raise not_found("partner")
    before = {f: getattr(x, f) for f in PARTNER_FIELDS}
    for f in PARTNER_FIELDS:
        v = getattr(body, f)
        if isinstance(v, str):
            v = v.strip() or None
        setattr(x, f, v)
    x.name = body.name.strip()
    x.country = body.country.upper()
    try:
        db.flush()
    except IntegrityError as e:
        raise AppError(409, "partner_exists", "A partner with this name exists") from e
    record(
        db,
        actor=p.user,
        action="partner.updated",
        entity_type="partner",
        entity_id=str(x.id),
        before=before,
        after={f: getattr(x, f) for f in PARTNER_FIELDS},
    )
    return partner_out(x)


@router.put("/partners/{partner_id}/locations/{location_id}", response_model=PartnerOut)
def update_location(
    partner_id: uuid.UUID,
    location_id: uuid.UUID,
    body: LocationIn,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    loc = db.get(PartnerLocation, location_id)
    if loc is None or loc.partner_id != partner_id:
        raise not_found("location")
    before = {"name": loc.name, "address": loc.address, "country": loc.country}
    loc.name, loc.address = body.name.strip(), body.address
    loc.country = body.country.upper() if body.country else None
    loc.recovery_operation = body.recovery_operation
    db.flush()
    record(
        db,
        actor=p.user,
        action="partner.location_updated",
        entity_type="partner",
        entity_id=str(partner_id),
        before=before,
        after={"name": loc.name, "address": loc.address, "country": loc.country},
    )
    x = db.get(Partner, partner_id)
    db.refresh(x)
    return partner_out(x)  # type: ignore[arg-type]


@router.get("/vehicles", response_model=list[VehicleOut])
def list_vehicles(p: Principal = Depends(_reader), db: Session = USE_DB):
    return [
        vehicle_out(v) for v in db.execute(select(Vehicle).order_by(Vehicle.registration)).scalars()
    ]


@router.post("/vehicles", response_model=VehicleOut, status_code=201)
def create_vehicle(
    body: VehicleIn,
    p: Principal = Depends(require("nomenclature.manage")),
    db: Session = USE_DB,
):
    reg = normalize_registration(body.registration)
    if len(reg) < 4:
        raise AppError(422, "validation_error", "Invalid registration")
    if db.execute(select(Vehicle).where(Vehicle.registration == reg)).first():
        raise AppError(409, "vehicle_exists", "This vehicle already exists")
    v = Vehicle(registration=reg, kind=body.kind, owner=body.owner)
    db.add(v)
    db.flush()
    record(
        db,
        actor=p.user,
        action="vehicle.created",
        entity_type="vehicle",
        entity_id=str(v.id),
        after={"registration": reg, "kind": v.kind},
    )
    return vehicle_out(v)


def _people(db: Session, perm: str, role: str | None = None) -> list[PersonOut]:
    """Active users who hold `perm` (and, for drivers/representatives, that role)."""
    out = []
    for u in db.execute(
        select(User).where(User.status == "active").order_by(User.full_name)
    ).scalars():
        if role and role not in {r.code for r in u.roles}:
            continue
        if perm in effective_permissions(u):
            out.append(
                PersonOut(id=u.id, full_name=u.full_name, roles=sorted(r.code for r in u.roles))
            )
    return out


@router.get("/transport-options", response_model=TransportOptions)
def transport_options(p: Principal = Depends(require("transport.create")), db: Session = USE_DB):
    """Everything the 'new transport' form needs, in one call."""
    return TransportOptions(
        partners=[
            partner_out(x)
            for x in db.execute(
                select(Partner).where(Partner.active).order_by(Partner.name)
            ).scalars()
        ],
        vehicles=[
            vehicle_out(v)
            for v in db.execute(
                select(Vehicle).where(Vehicle.active).order_by(Vehicle.registration)
            ).scalars()
        ],
        drivers=_people(db, "seal.register", "driver"),
        delivery_reps=_people(db, "delivery.verify", "delivery_rep"),
        responsibles=_people(db, "transport.edit"),
    )
