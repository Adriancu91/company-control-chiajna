"""Module F (Phase 4): visitors at the gate, employees' personal vehicles.

GDPR: no ID copies, photos or biometrics; at most the last 4 characters of the ID document.
Personal data never goes into the audit log (only codes and ids), and is anonymised after
`visitor_retention_days` (see app.jobs).
"""

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError, not_found
from app.models import Attachment, Incident, User, Vehicle, VehicleAccessException, Visit, Visitor
from app.operations.common import ensure_online, idempotent, next_code, normalize_registration
from app.operations.schemas import IncidentRef, Ref
from app.operations.security_schemas import (
    VehicleCheck,
    VehicleExceptionDecision,
    VehicleExceptionIn,
    VehicleExceptionOut,
    VisitDecision,
    VisitExit,
    VisitIn,
    VisitOptions,
    VisitorOut,
    VisitOut,
)
from app.rbac.deps import Principal, ensure_not_self, get_active_principal, require

router = APIRouter(tags=["gate"])

PURPOSES = ["delivery", "meeting", "service", "inspection", "interview", "other"]


def _ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def _needs_authorization(purpose: str) -> bool:
    return purpose not in get_settings().visit_purposes_without_authorization


def visitor_out(v: Visitor, last: datetime | None = None) -> VisitorOut:
    return VisitorOut(
        id=v.id,
        full_name=v.full_name,
        company=v.company,
        id_document_last4=v.id_document_last4,
        last_visit_at=last,
        anonymized=v.anonymized_at is not None,
    )


def _can_authorize(p: Principal, v: Visit) -> bool:
    return (
        v.authorization_status == "pending"
        and v.exit_at is None
        and p.has("visitor.authorize")
        and p.user.id != v.entry_guard_id
    )


def _incident_refs(db: Session, entity_type: str, entity_id: uuid.UUID) -> list[IncidentRef]:
    return [
        IncidentRef(id=i.id, code=i.code, category=i.category, status=i.status)
        for i in db.execute(
            select(Incident)
            .where(
                Incident.source_entity_type == entity_type, Incident.source_entity_id == entity_id
            )
            .order_by(Incident.created_at)
        ).scalars()
    ]


def visit_out(db: Session, v: Visit, p: Principal) -> VisitOut:
    from app.operations.attachments import attachment_out

    visitor = db.get(Visitor, v.visitor_id) if v.visitor_id else None
    employee = _ref(db, v.employee_user_id)
    photos = db.execute(
        select(Attachment)
        .where(Attachment.entity_type == "visit", Attachment.entity_id == v.id)
        .order_by(Attachment.uploaded_at)
    ).scalars()
    return VisitOut(
        id=v.id,
        code=v.code,
        kind=v.kind,
        visitor=visitor_out(visitor) if visitor else None,
        employee=employee,
        name=(
            visitor.full_name
            if visitor
            else employee.name
            if employee
            else (v.vehicle_registration or "?")
        ),
        seal_in=v.seal_in,
        seal_out=v.seal_out,
        photos=[attachment_out(db, a) for a in photos],
        can_view_id=p.has("visitor.read_id"),
        purpose=v.purpose,
        host=_ref(db, v.host_user_id),
        vehicle_registration=v.vehicle_registration,
        entry_at=v.entry_at,
        entry_client_at=v.entry_client_at,
        entry_guard=_ref(db, v.entry_guard_id),  # type: ignore[arg-type]
        exit_at=v.exit_at,
        exit_client_at=v.exit_client_at,
        exit_guard=_ref(db, v.exit_guard_id),
        authorization_status=v.authorization_status,
        authorized_by=_ref(db, v.authorized_by),
        authorized_at=v.authorized_at,
        notes=v.notes,
        can_authorize=_can_authorize(p, v),
        can_exit=v.exit_at is None and p.has("visitor.register"),
        incidents=_incident_refs(db, "visit", v.id),
        version=v.version,
    )


def _visible_visit(db: Session, p: Principal, visit_id: uuid.UUID, lock: bool = False) -> Visit:
    stmt = select(Visit).where(Visit.id == visit_id)
    if lock:
        stmt = stmt.with_for_update()
    v = db.execute(stmt).scalar_one_or_none()
    if v is None:
        raise not_found("visit")
    if p.has("visitor.read") or p.has("visitor.register"):
        return v
    if p.has("visitor.authorize") and v.host_user_id == p.user.id:
        return v
    raise not_found("visit")


def can_see_visit(db: Session, p: Principal, visit_id: uuid.UUID) -> bool:
    try:
        _visible_visit(db, p, visit_id)
        return True
    except AppError:
        return False


# ---------------------------------------------------------------- visitors


@router.get("/visit-options", response_model=VisitOptions)
def visit_options(p: Principal = Depends(require("visitor.register")), db: Session = USE_DB):
    hosts = db.execute(
        select(User).where(User.status == "active").order_by(User.full_name)
    ).scalars()
    return VisitOptions(
        hosts=[Ref(id=u.id, name=u.full_name) for u in hosts],
        purposes=PURPOSES,
        purposes_without_authorization=list(get_settings().visit_purposes_without_authorization),
    )


@router.get("/visitors", response_model=list[VisitorOut])
def search_visitors(
    q: str = Query(min_length=2, max_length=80),
    p: Principal = Depends(require("visitor.register")),
    db: Session = USE_DB,
):
    """Returning visitors, so the guard does not retype them (≤ 4 taps at the gate)."""
    like = f"%{q.strip()}%"
    last = (
        select(Visit.visitor_id, func.max(Visit.entry_at).label("last"))
        .group_by(Visit.visitor_id)
        .subquery()
    )
    rows = db.execute(
        select(Visitor, last.c.last)
        .join(last, last.c.visitor_id == Visitor.id, isouter=True)
        .where(
            Visitor.anonymized_at.is_(None),
            or_(Visitor.full_name.ilike(like), Visitor.company.ilike(like)),
        )
        .order_by(last.c.last.desc().nulls_last())
        .limit(10)
    ).all()
    return [visitor_out(v, last_at) for v, last_at in rows]


@router.get("/visits", response_model=list[VisitOut])
def list_visits(
    scope: str = Query(default="inside", pattern="^(inside|today|pending|recent)$"),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    stmt = select(Visit)
    if scope == "pending":
        if not p.has("visitor.authorize"):
            raise AppError(403, "missing_permission", "Missing permission: visitor.authorize")
        stmt = stmt.where(Visit.authorization_status == "pending", Visit.exit_at.is_(None))
        if not (p.has("visitor.read") or p.has("visitor.register")):
            stmt = stmt.where(Visit.host_user_id == p.user.id)
        stmt = stmt.order_by(Visit.entry_at)
    else:
        if not (p.has("visitor.read") or p.has("visitor.register")):
            raise AppError(403, "missing_permission", "Missing permission: visitor.read")
        if scope == "inside":
            stmt = stmt.where(Visit.exit_at.is_(None)).order_by(Visit.entry_at)
        elif scope == "today":
            from app.operations.common import local_tz

            start = datetime.now(local_tz()).replace(hour=0, minute=0, second=0, microsecond=0)
            stmt = stmt.where(Visit.entry_at >= start).order_by(Visit.entry_at.desc())
        else:
            stmt = stmt.order_by(Visit.entry_at.desc()).limit(200)
    return [visit_out(db, v, p) for v in db.execute(stmt).scalars()]


@router.get("/visits/{visit_id}", response_model=VisitOut)
def get_visit(
    visit_id: uuid.UUID, p: Principal = Depends(get_active_principal), db: Session = USE_DB
):
    return visit_out(db, _visible_visit(db, p, visit_id), p)


@router.post("/visits", response_model=VisitOut, status_code=201)
def register_entry(
    body: VisitIn,
    request: Request,
    p: Principal = Depends(require("visitor.register")),
    db: Session = USE_DB,
):
    """Allowed offline: the phone's time is kept separately as `entry_client_at`."""

    def run() -> VisitOut:
        if body.kind == "employee":
            return _employee_entry(db, p, body)
        if body.kind == "truck":
            return _truck_entry(db, p, body)
        if body.visitor_id:
            visitor = db.get(Visitor, body.visitor_id)
            if visitor is None or visitor.anonymized_at is not None:
                raise not_found("visitor")
        else:
            visitor = Visitor(
                full_name=(body.full_name or "").strip(),
                company=(body.company or "").strip() or None,
                id_document_last4=body.id_document_last4,
                created_by=p.user.id,
            )
            db.add(visitor)
            db.flush()
        needs_auth = _needs_authorization(body.purpose)
        if body.host_user_id is not None:
            host = db.get(User, body.host_user_id)
            if host is None or host.status != "active":
                raise AppError(422, "validation_error", "Unknown host", field="host_user_id")
        elif needs_auth:
            raise AppError(422, "host_required", "This purpose needs the person visited")
        reg = normalize_registration(body.vehicle_registration or "") or None
        v = Visit(
            code=next_code(db, "VIZ"),
            visitor_id=visitor.id,
            vehicle_registration=reg,
            purpose=body.purpose,
            host_user_id=body.host_user_id,
            entry_at=datetime.now(UTC),
            entry_client_at=body.client_at,
            entry_guard_id=p.user.id,
            authorization_status="pending" if needs_auth else "not_required",
            notes=body.notes,
        )
        db.add(v)
        db.flush()
        record(
            db,
            actor=p.user,
            action="visit.entry",
            entity_type="visit",
            entity_id=str(v.id),
            operation_code=v.code,
            after={
                "visitor": str(visitor.id),
                "purpose": v.purpose,
                "authorization": v.authorization_status,
                "queued": bool(body.client_at),
            },
        )
        return visit_out(db, v, p)

    return idempotent(request, db, p.user, body, run, 201)


def _employee_entry(db: Session, p: Principal, body: VisitIn) -> VisitOut:
    """Own staff (or a known person with an account) coming in by car: plate + photos only."""
    emp = db.get(User, body.employee_user_id)
    if emp is None or emp.status != "active":
        raise AppError(422, "validation_error", "Unknown employee", field="employee_user_id")
    reg = normalize_registration(body.vehicle_registration or "")
    if not reg:
        raise AppError(
            422, "validation_error", "Registration required", field="vehicle_registration"
        )
    v = Visit(
        code=next_code(db, "VIZ"),
        kind="employee",
        employee_user_id=emp.id,
        vehicle_registration=reg,
        purpose="other",
        entry_at=datetime.now(UTC),
        entry_client_at=body.client_at,
        entry_guard_id=p.user.id,
        authorization_status="not_required",
        notes=body.notes,
    )
    db.add(v)
    db.flush()
    record(
        db,
        actor=p.user,
        action="visit.entry",
        entity_type="visit",
        entity_id=str(v.id),
        operation_code=v.code,
        after={"kind": "employee", "employee": str(emp.id), "queued": bool(body.client_at)},
    )
    return visit_out(db, v, p)


def _truck_entry(db: Session, p: Principal, body: VisitIn) -> VisitOut:
    """A goods truck: the guard confirms the plate and the seal; the receptionist does the rest."""
    reg = normalize_registration(body.vehicle_registration or "")
    if not reg:
        raise AppError(
            422, "validation_error", "Registration required", field="vehicle_registration"
        )
    v = Visit(
        code=next_code(db, "VIZ"),
        kind="truck",
        vehicle_registration=reg,
        seal_in=(body.seal_number or "").strip().upper() or None,
        purpose="delivery",
        entry_at=datetime.now(UTC),
        entry_client_at=body.client_at,
        entry_guard_id=p.user.id,
        authorization_status="not_required",
        notes=body.notes,
    )
    db.add(v)
    db.flush()
    record(
        db,
        actor=p.user,
        action="visit.entry",
        entity_type="visit",
        entity_id=str(v.id),
        operation_code=v.code,
        after={"kind": "truck", "seal": bool(v.seal_in), "queued": bool(body.client_at)},
    )
    return visit_out(db, v, p)


@router.post("/visits/{visit_id}/exit", response_model=VisitOut)
def register_exit(
    visit_id: uuid.UUID,
    body: VisitExit,
    request: Request,
    p: Principal = Depends(require("visitor.register")),
    db: Session = USE_DB,
):
    def run() -> VisitOut:
        v = _visible_visit(db, p, visit_id, lock=True)
        if v.exit_at is not None:
            raise AppError(409, "already_exited", "Exit already registered")
        v.exit_at = max(datetime.now(UTC), v.entry_at)
        v.exit_client_at = body.client_at
        if v.kind == "truck":
            v.seal_out = (body.seal_number or "").strip().upper() or None
        v.exit_guard_id = p.user.id
        v.version += 1
        db.flush()
        record(
            db,
            actor=p.user,
            action="visit.exit",
            entity_type="visit",
            entity_id=str(v.id),
            operation_code=v.code,
        )
        return visit_out(db, v, p)

    return idempotent(request, db, p.user, {"visit": str(visit_id), **body.model_dump()}, run)


@router.post("/visits/{visit_id}/authorization", response_model=VisitOut)
def decide_visit(
    visit_id: uuid.UUID,
    body: VisitDecision,
    request: Request,
    p: Principal = Depends(require("visitor.authorize")),
    db: Session = USE_DB,
):
    ensure_online(request)
    v = _visible_visit(db, p, visit_id, lock=True)
    if v.authorization_status != "pending" or v.exit_at is not None:
        raise AppError(409, "invalid_status", "Visit is not waiting for authorization")
    ensure_not_self(p.user, v.entry_guard_id)
    v.authorization_status = body.decision
    v.authorized_by, v.authorized_at = p.user.id, datetime.now(UTC)
    if body.comment:
        v.notes = (v.notes + "\n" if v.notes else "") + body.comment
    v.version += 1
    db.flush()
    record(
        db,
        actor=p.user,
        action=f"visit.{body.decision}",
        entity_type="visit",
        entity_id=str(v.id),
        operation_code=v.code,
        after={"authorization": body.decision},
    )
    return visit_out(db, v, p)


# ---------------------------------------------------------------- vehicles


def _vae_out(db: Session, e: VehicleAccessException, p: Principal) -> VehicleExceptionOut:
    return VehicleExceptionOut(
        id=e.id,
        employee=_ref(db, e.employee_user_id),  # type: ignore[arg-type]
        vehicle_registration=e.vehicle_registration,
        reason=e.reason,
        valid_from=e.valid_from,
        valid_to=e.valid_to,
        status=e.status,
        requested_by=_ref(db, e.requested_by),  # type: ignore[arg-type]
        requested_at=e.requested_at,
        approved_by=_ref(db, e.approved_by),
        approved_at=e.approved_at,
        decision_comment=e.decision_comment,
        can_decide=p.has("vehicle_exception.approve")
        and p.user.id not in (e.requested_by, e.employee_user_id)
        and e.status in ("pending", "approved"),
    )


def valid_exception(
    db: Session, registration: str, on: date | None = None
) -> VehicleAccessException | None:
    on = on or datetime.now(UTC).date()
    return db.execute(
        select(VehicleAccessException)
        .where(
            VehicleAccessException.vehicle_registration == registration,
            VehicleAccessException.status == "approved",
            VehicleAccessException.valid_from <= on,
            VehicleAccessException.valid_to >= on,
        )
        .order_by(VehicleAccessException.valid_to.desc())
    ).scalar_one_or_none()


@router.get("/gate/vehicle-check", response_model=VehicleCheck)
def vehicle_check(
    registration: str = Query(min_length=4, max_length=16),
    p: Principal = Depends(require("visitor.register")),
    db: Session = USE_DB,
):
    reg = normalize_registration(registration)
    company = db.execute(
        select(Vehicle).where(Vehicle.registration == reg, Vehicle.active.is_(True))
    ).scalar_one_or_none()
    if company is not None:
        return VehicleCheck(registration=reg, result="company_vehicle", detail=company.kind)
    exc = valid_exception(db, reg)
    if exc is not None:
        emp = db.get(User, exc.employee_user_id)
        return VehicleCheck(
            registration=reg,
            result="exception",
            detail=emp.full_name if emp else None,
            valid_to=exc.valid_to,
        )
    return VehicleCheck(registration=reg, result="none")


@router.get("/vehicle-exceptions", response_model=list[VehicleExceptionOut])
def list_vehicle_exceptions(p: Principal = Depends(get_active_principal), db: Session = USE_DB):
    stmt = select(VehicleAccessException).order_by(VehicleAccessException.requested_at.desc())
    if not (p.has("vehicle_exception.approve") or p.has("visitor.read")):
        stmt = stmt.where(
            or_(
                VehicleAccessException.employee_user_id == p.user.id,
                VehicleAccessException.requested_by == p.user.id,
            )
        )
    return [_vae_out(db, e, p) for e in db.execute(stmt.limit(300)).scalars()]


@router.post("/vehicle-exceptions", response_model=VehicleExceptionOut, status_code=201)
def request_vehicle_exception(
    body: VehicleExceptionIn, p: Principal = Depends(get_active_principal), db: Session = USE_DB
):
    """Any employee may ask for their own car; managers may file one for someone else."""
    employee_id = body.employee_user_id or p.user.id
    if employee_id != p.user.id and not p.has("vehicle_exception.approve"):
        raise AppError(403, "missing_permission", "Missing permission: vehicle_exception.approve")
    emp = db.get(User, employee_id)
    if emp is None or emp.status != "active":
        raise AppError(422, "validation_error", "Unknown employee", field="employee_user_id")
    e = VehicleAccessException(
        employee_user_id=employee_id,
        vehicle_registration=normalize_registration(body.vehicle_registration),
        reason=body.reason,
        valid_from=body.valid_from,
        valid_to=body.valid_to,
        requested_by=p.user.id,
    )
    db.add(e)
    db.flush()
    record(
        db,
        actor=p.user,
        action="vehicle_exception.requested",
        entity_type="vehicle_exception",
        entity_id=str(e.id),
        after={"registration": e.vehicle_registration, "to": str(e.valid_to)},
    )
    return _vae_out(db, e, p)


@router.post("/vehicle-exceptions/{exception_id}/decision", response_model=VehicleExceptionOut)
def decide_vehicle_exception(
    exception_id: uuid.UUID,
    body: VehicleExceptionDecision,
    request: Request,
    p: Principal = Depends(require("vehicle_exception.approve")),
    db: Session = USE_DB,
):
    ensure_online(request)
    e = db.execute(
        select(VehicleAccessException)
        .where(VehicleAccessException.id == exception_id)
        .with_for_update()
    ).scalar_one_or_none()
    if e is None:
        raise not_found("vehicle_exception")
    allowed = {"pending": {"approved", "rejected"}, "approved": {"revoked"}}
    if body.decision not in allowed.get(e.status, set()):
        raise AppError(409, "invalid_status", "Not allowed in the current status")
    ensure_not_self(p.user, e.requested_by, e.employee_user_id)
    before = e.status
    e.status, e.decision_comment = body.decision, body.comment
    if body.decision == "approved":
        e.approved_by, e.approved_at = p.user.id, datetime.now(UTC)
    db.flush()
    record(
        db,
        actor=p.user,
        action=f"vehicle_exception.{body.decision}",
        entity_type="vehicle_exception",
        entity_id=str(e.id),
        before={"status": before},
        after={"status": e.status},
    )
    return _vae_out(db, e, p)
