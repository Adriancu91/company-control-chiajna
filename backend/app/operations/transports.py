"""Module A + B + E: transports, seals, departure, gate exit and delivery verification.

Every state change goes through `_move`, which checks the transition table, writes the
history row and the audit event in the same transaction as the change itself.
"""

import uuid
from datetime import UTC, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import (
    Approval,
    Attachment,
    CargoItem,
    Delivery,
    DeliveryVerification,
    Incident,
    IncidentStatusHistory,
    Partner,
    PartnerLocation,
    Seal,
    SealVerification,
    Transport,
    TransportStatusHistory,
    User,
    Vehicle,
)
from app.operations.attachments import attachment_out
from app.operations.cargo import CARGO_EDITABLE, cargo_lines, cargo_out, line_problems
from app.operations.common import (
    ensure_online,
    idempotent,
    local_tz,
    next_code,
    normalize_registration,
)
from app.operations.features import approvals_required
from app.operations.prices import snapshots_out, try_advance
from app.operations.schemas import (
    ApprovalOut,
    Decision,
    DeliveryAnnounce,
    DeliveryOut,
    DeliveryVerificationOut,
    DestinationCheck,
    GateExit,
    HistoryOut,
    IncidentRef,
    Reason,
    Ref,
    SealCheck,
    SealCreate,
    SealOut,
    SealVerificationOut,
    TransportCreate,
    TransportDetail,
    TransportSummary,
    TransportUpdate,
)
from app.rbac.deps import Principal, ensure_not_self, get_active_principal, require

router = APIRouter(tags=["transports"])

# Allowed transitions (docs/architecture/04-fluxuri.md §1).
# Written on approvals given by the app itself when nothing waits for a second person.
AUTO = "automat: fără așteptare (vezi auditul)"

TRANSITIONS: dict[str, set[str]] = {
    "draft": {"pending_documentation", "cancelled"},
    "pending_documentation": {"pending_price_approval", "cancelled"},
    "pending_price_approval": {
        "pending_seal_verification",
        "pending_documentation",
        "cancelled",
    },
    "pending_seal_verification": {"pending_departure_approval", "cancelled"},
    "pending_departure_approval": {
        "approved_for_departure",
        "pending_seal_verification",
        "cancelled",
    },
    "approved_for_departure": {"in_transit"},
    "in_transit": {"arrived"},
    "arrived": {"reception_verification"},
    "reception_verification": {"completed", "incident_reported"},
    "incident_reported": {"completed"},
    "completed": set(),
    "cancelled": set(),
}
CANCELLABLE = {s for s, nxt in TRANSITIONS.items() if "cancelled" in nxt}
EDITABLE = {"draft", "pending_documentation"}
ACTIVE_SEAL = {"installed", "verified_origin"}

# Who sees every transport; everyone else sees only what concerns them (matrix 👤).
FULL_VIEW = {
    "transport.create",
    "transport.edit",
    "transport.assign",
    "transport.cancel",
    "documentation.approve",
    "departure.approve",
    "cargo.edit",
    "price.read",
    "audit.read",
}
GATE_VIEW = {"seal.verify_origin", "transport.gate_exit"}
GATE_STATUSES = {
    "pending_seal_verification",
    "pending_departure_approval",
    "approved_for_departure",
}
# Actions that mean "this transport is waiting for you" on the home screen.
WORK_ACTIONS = {
    "assign",
    "edit_cargo",
    "fix_prices",
    "submit_documentation",
    "decide_documentation",
    "register_seal",
    "verify_seal_origin",
    "decide_departure",
    "gate_exit",
    "confirm_arrival",
    "verify_destination",
}
# Seal numbers are shown to installers and auditors; verifiers must read them physically.
SEAL_NUMBER_VIEW = {"seal.register", "audit.read"}


# ---------------------------------------------------------------- helpers


def _ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def _get(db: Session, transport_id: uuid.UUID, *, lock: bool = False) -> Transport:
    stmt = select(Transport).where(Transport.id == transport_id)
    if lock:
        stmt = stmt.with_for_update(of=Transport)
    t = db.execute(stmt).unique().scalar_one_or_none()
    if t is None:
        raise not_found("transport")
    return t


def _today_bounds() -> tuple[datetime, datetime]:
    tz = local_tz()
    today = datetime.now(tz).date()
    start = datetime.combine(today, time.min, tz)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def _visibility_filter(p: Principal):
    if p.permissions & FULL_VIEW:
        return None
    uid = p.user.id
    conds = [
        Transport.driver_user_id == uid,
        Transport.delivery_rep_user_id == uid,
        Transport.responsible_user_id == uid,
    ]
    if p.permissions & GATE_VIEW:
        start, end = _today_bounds()
        conds.append(Transport.scheduled_at.between(start, end))
        conds.append(Transport.status.in_(GATE_STATUSES))
    return or_(*conds)


def can_see(p: Principal, t: Transport) -> bool:
    if p.permissions & FULL_VIEW:
        return True
    if p.user.id in (t.driver_user_id, t.delivery_rep_user_id, t.responsible_user_id):
        return True
    if p.permissions & GATE_VIEW:
        start, end = _today_bounds()
        return t.status in GATE_STATUSES or start <= t.scheduled_at <= end
    return False


def visible_transport(db: Session, p: Principal, transport_id: uuid.UUID) -> Transport:
    if "transport.read" not in p.permissions:
        raise forbidden("missing_permission", "Missing permission: transport.read")
    t = _get(db, transport_id)
    if not can_see(p, t):
        raise not_found("transport")  # do not reveal that it exists
    return t


def _move(db: Session, t: Transport, to: str, actor: User, reason: str | None = None) -> None:
    if to not in TRANSITIONS[t.status]:
        raise AppError(
            409,
            "invalid_transition",
            f"Cannot go from {t.status} to {to}",
            current_status=t.status,
        )
    frm = t.status
    t.status = to
    t.version += 1
    db.add(
        TransportStatusHistory(
            transport_id=t.id, from_status=frm, to_status=to, changed_by=actor.id, reason=reason
        )
    )
    db.flush()
    record(
        db,
        actor=actor,
        action="transport.status_changed",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        before={"status": frm},
        after={"status": to, "reason": reason},
    )


def _require_status(t: Transport, *statuses: str) -> None:
    if t.status not in statuses:
        raise AppError(
            409, "invalid_status", f"Not allowed in status {t.status}", current_status=t.status
        )


def _attachment(db: Session, att_id: uuid.UUID, t: Transport, purposes: set[str]) -> Attachment:
    a = db.get(Attachment, att_id)
    if a is None or a.entity_type != "transport" or a.entity_id != t.id:
        raise AppError(422, "attachment_invalid", "The photo does not belong to this transport")
    if a.purpose not in purposes or not a.mime_type.startswith("image/"):
        raise AppError(422, "attachment_invalid", "A photo of the seal is required")
    return a


def _active_seal(t: Transport) -> Seal | None:
    return next((s for s in t.seals if s.status in ACTIVE_SEAL), None)


def create_incident(
    db: Session,
    *,
    category: str,
    description: str,
    actor: User,
    transport: Transport | None = None,
    severity: str = "high",
    auto: bool = True,
) -> Incident:
    inc = Incident(
        code=next_code(db, "INC"),
        category=category,
        severity=severity,
        description=description,
        source_entity_type="transport" if transport else None,
        source_entity_id=transport.id if transport else None,
        auto_generated=auto,
        reported_by=actor.id,
        responsible_user_id=transport.responsible_user_id if transport else None,
    )
    db.add(inc)
    db.flush()
    db.add(IncidentStatusHistory(incident_id=inc.id, to_status="open", changed_by=actor.id))
    db.flush()
    record(
        db,
        actor=actor,
        action="incident.created",
        entity_type="incident",
        entity_id=str(inc.id),
        operation_code=inc.code,
        after={
            "category": category,
            "auto": auto,
            "transport": transport.code if transport else None,
        },
    )
    return inc


# ---------------------------------------------------------------- serialisation


def _seal_out(db: Session, s: Seal, p: Principal) -> SealOut:
    show = bool(p.permissions & SEAL_NUMBER_VIEW) or s.status not in ACTIVE_SEAL
    return SealOut(
        id=s.id,
        seal_number=s.seal_number if show else None,
        status=s.status,
        installed_by=_ref(db, s.installed_by),  # type: ignore[arg-type]
        installed_at=s.installed_at,
        photo_attachment_id=s.photo_attachment_id,
        verifications=[
            SealVerificationOut(
                stage=v.stage,
                verified_by=_ref(db, v.verified_by),  # type: ignore[arg-type]
                verified_at=v.verified_at,
                observed_number=v.observed_number if show else None,
                number_matches=v.number_matches,
                integrity=v.integrity,
                photo_attachment_id=v.photo_attachment_id,
                notes=v.notes,
            )
            for v in s.verifications
        ],
    )


def _open_incidents(db: Session, t: Transport) -> int:
    """Open incidents that hold the delivery. A stock shortage raised at the gate is about the
    site's stock records, not the delivery, so it does not keep the transport from completing."""
    return db.execute(
        select(func.count())
        .select_from(Incident)
        .where(
            Incident.source_entity_type == "transport",
            Incident.source_entity_id == t.id,
            Incident.status != "closed",
            Incident.category != "stock_shortage",
        )
    ).scalar_one()


def _summary(db: Session, t: Transport) -> dict:
    return {
        "id": t.id,
        "code": t.code,
        "status": t.status,
        "direction": t.direction,
        "scheduled_at": t.scheduled_at,
        "partner": t.partner.name if t.partner else None,
        "destination": t.destination.name if t.destination else None,
        "truck": t.truck.registration if t.truck else None,
        "trailer": t.trailer.registration if t.trailer else None,
        "driver": _ref(db, t.driver_user_id),
        "delivery_rep": _ref(db, t.delivery_rep_user_id),
        "responsible": _ref(db, t.responsible_user_id),
        "open_incidents": _open_incidents(db, t),
        "version": t.version,
    }


def actions_for(db: Session, t: Transport, p: Principal) -> list[str]:
    """What the current user can do next; the server re-checks everything on submit."""
    has, uid, acts = p.has, p.user.id, []
    s = t.status
    if s in EDITABLE and has("transport.edit"):
        acts.append("edit")
    if s == "draft" and has("transport.assign"):
        acts.append("assign")
    if s in CARGO_EDITABLE and has("cargo.edit"):
        acts.append("edit_cargo")
    if s == "pending_documentation" and (has("transport.submit") or has("cargo.submit")):
        acts.append("submit_documentation")
    if s in {"draft", "pending_documentation", "pending_price_approval"} and has(
        "attachment.upload"
    ):
        acts.append("upload_document")
    docs_approved = t.documentation_approved_at is not None
    if s == "pending_price_approval" and has("documentation.approve") and not docs_approved:
        if t.documentation_submitted_by != uid:
            acts.append("decide_documentation")
    if s == "pending_price_approval" and docs_approved:
        if has("price.read") or has("documentation.approve"):
            acts.append("recompute_prices")
        if has("price.propose"):
            acts.append("fix_prices")
    seal = _active_seal(t)
    if s == "pending_seal_verification":
        own_driver = t.driver_user_id == uid or not ({"driver"} & {r.code for r in p.user.roles})
        if seal is None and has("seal.register") and has("seal.photo") and own_driver:
            acts.append("register_seal")
        if (
            seal is not None
            and seal.status == "installed"
            and has("seal.verify_origin")
            and seal.installed_by != uid
        ):
            acts.append("verify_seal_origin")
    if (
        s == "pending_departure_approval"
        and has("departure.approve")
        and uid not in (t.created_by, t.responsible_user_id)
    ):
        acts.append("decide_departure")
    if s == "approved_for_departure" and has("transport.gate_exit"):
        acts.append("gate_exit")
    delivery = db.execute(
        select(Delivery).where(Delivery.transport_id == t.id)
    ).scalar_one_or_none()
    if (
        delivery is None
        and has("delivery.announce")
        and s not in {"cancelled", "completed", "incident_reported"}
        and s not in {"arrived", "reception_verification"}
    ):
        acts.append("announce_delivery")
    rep_ok = t.delivery_rep_user_id in (None, uid) or has("transport.edit")
    if s == "in_transit" and has("delivery.verify") and rep_ok:
        acts.append("confirm_arrival")
    if s == "arrived" and has("seal.verify_destination") and has("delivery.confirm") and rep_ok:
        acts.append("verify_destination")
    if s in CANCELLABLE and has("transport.cancel"):
        acts.append("cancel")
    if has("incident.report") and s != "cancelled":
        acts.append("report_incident")
    return acts


def detail(db: Session, t: Transport, p: Principal) -> TransportDetail:
    db.refresh(t)
    history = db.execute(
        select(TransportStatusHistory)
        .where(TransportStatusHistory.transport_id == t.id)
        .order_by(TransportStatusHistory.id)
    ).scalars()
    approvals = db.execute(
        select(Approval)
        .where(Approval.entity_type == "transport", Approval.entity_id == t.id)
        .order_by(Approval.requested_at)
    ).scalars()
    attachments = db.execute(
        select(Attachment)
        .where(Attachment.entity_type == "transport", Attachment.entity_id == t.id)
        .order_by(Attachment.uploaded_at)
    ).scalars()
    delivery = db.execute(
        select(Delivery).where(Delivery.transport_id == t.id)
    ).scalar_one_or_none()
    delivery_out = None
    if delivery:
        dv = (
            db.execute(
                select(DeliveryVerification)
                .where(DeliveryVerification.delivery_id == delivery.id)
                .order_by(DeliveryVerification.verified_at.desc())
            )
            .scalars()
            .first()
        )
        delivery_out = DeliveryOut(
            announced_at=delivery.announced_at,
            announced_by=_ref(db, delivery.announced_by),  # type: ignore[arg-type]
            expected_arrival_at=delivery.expected_arrival_at,
            arrived_at=delivery.arrived_at,
            verification=DeliveryVerificationOut(
                verified_by=_ref(db, dv.verified_by),  # type: ignore[arg-type]
                verified_at=dv.verified_at,
                seal_ok=dv.seal_ok,
                quantities_ok=dv.quantities_ok,
                received_net_weight=dv.received_net_weight,
                expected_net_weight=dv.expected_net_weight,
                difference_kg=dv.difference_kg,
                difference_pct=dv.difference_pct,
                ticket_attachment_id=dv.ticket_attachment_id,
                result=dv.result,
                notes=dv.notes,
            )
            if dv
            else None,
        )
    incidents = db.execute(
        select(Incident)
        .where(Incident.source_entity_type == "transport", Incident.source_entity_id == t.id)
        .order_by(Incident.created_at)
    ).scalars()
    value_visible = p.has("price.read_value")
    lines = cargo_lines(db, t.id)
    nets = [c.net_weight for c in lines if c.net_weight is not None]
    prices, price_status = snapshots_out(db, t, p)
    return TransportDetail(
        **_summary(db, t),
        transport_type=t.transport_type,
        partner_id=t.partner_id,
        destination_location_id=t.destination_location_id,
        truck_vehicle_id=t.truck_vehicle_id,
        trailer_vehicle_id=t.trailer_vehicle_id,
        carrier_partner_id=t.carrier_partner_id,
        recovery_operation=t.recovery_operation,
        notes=t.notes,
        created_by=_ref(db, t.created_by),  # type: ignore[arg-type]
        created_at=t.created_at,
        estimated_value=t.estimated_value if value_visible else None,
        currency=t.currency if value_visible else None,
        seals=[_seal_out(db, s, p) for s in t.seals],
        history=[
            HistoryOut(
                from_status=h.from_status,
                to_status=h.to_status,
                changed_by=_ref(db, h.changed_by),
                changed_at=h.changed_at,
                reason=h.reason,
            )
            for h in history
        ],
        approvals=[
            ApprovalOut(
                id=a.id,
                approval_type=a.approval_type,
                requested_by=_ref(db, a.requested_by),
                requested_at=a.requested_at,
                decided_by=_ref(db, a.decided_by),
                decided_at=a.decided_at,
                decision=a.decision,
                comment=a.comment,
            )
            for a in approvals
        ],
        attachments=[attachment_out(db, a) for a in attachments],
        delivery=delivery_out,
        incidents=[
            IncidentRef(id=i.id, code=i.code, category=i.category, status=i.status)
            for i in incidents
        ],
        cargo=[cargo_out(db, c) for c in lines],
        net_weight_total=sum(nets, Decimal(0)) if nets else None,
        prices=prices,
        price_status=price_status,
        documentation_approved_at=t.documentation_approved_at,
        actions=actions_for(db, t, p),
    )


# ---------------------------------------------------------------- reads


@router.get("/transports", response_model=list[TransportSummary])
def list_transports(
    status: str | None = Query(default=None, max_length=200),
    q: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=100, ge=1, le=500),
    todo: bool = Query(default=False, description="only transports waiting for me"),
    p: Principal = Depends(require("transport.read")),
    db: Session = USE_DB,
):
    stmt = select(Transport).order_by(Transport.scheduled_at.desc()).limit(limit)
    if todo:
        stmt = stmt.where(Transport.status.not_in(("completed", "cancelled")))
    vis = _visibility_filter(p)
    if vis is not None:
        stmt = stmt.where(vis)
    if status:
        stmt = stmt.where(Transport.status.in_(status.split(",")))
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.outerjoin(Partner, Partner.id == Transport.partner_id).where(
            or_(func.lower(Transport.code).like(like), func.lower(Partner.name).like(like))
        )
    rows = list(db.execute(stmt).unique().scalars())
    if todo:
        rows = [t for t in rows if set(actions_for(db, t, p)) & WORK_ACTIONS]
    return [TransportSummary(**_summary(db, t)) for t in rows]


@router.get("/transports/{transport_id}", response_model=TransportDetail)
def get_transport(
    transport_id: uuid.UUID,
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    return detail(db, visible_transport(db, p, transport_id), p)


# ---------------------------------------------------------------- create / edit / assign


def _validate_refs(db: Session, body: TransportCreate) -> None:
    def exists(model, value, code):
        if value is not None and db.get(model, value) is None:
            raise AppError(422, code, f"Unknown {code.split('_')[1]}")

    exists(Partner, body.partner_id, "unknown_partner")
    exists(Partner, body.carrier_partner_id, "unknown_partner")
    exists(Vehicle, body.truck_vehicle_id, "unknown_vehicle")
    exists(Vehicle, body.trailer_vehicle_id, "unknown_vehicle")
    for uid_ in (body.driver_user_id, body.responsible_user_id, body.delivery_rep_user_id):
        exists(User, uid_, "unknown_user")
    if body.destination_location_id is not None:
        loc = db.get(PartnerLocation, body.destination_location_id)
        if loc is None or loc.partner_id != body.partner_id:
            raise AppError(422, "unknown_location", "Destination does not belong to the partner")


FIELDS = (
    "scheduled_at",
    "direction",
    "transport_type",
    "partner_id",
    "destination_location_id",
    "truck_vehicle_id",
    "trailer_vehicle_id",
    "driver_user_id",
    "responsible_user_id",
    "delivery_rep_user_id",
    "carrier_partner_id",
    "recovery_operation",
    "notes",
)


def _snapshot(t: Transport) -> dict:
    return {f: getattr(t, f) for f in FIELDS}


@router.post("/transports", response_model=TransportDetail, status_code=201)
def create_transport(
    body: TransportCreate,
    request: Request,
    p: Principal = Depends(require("transport.create")),
    db: Session = USE_DB,
):
    def run():
        _validate_refs(db, body)
        t = Transport(
            code=next_code(db, "TR", body.scheduled_at),
            created_by=p.user.id,
            **body.model_dump(),
        )
        db.add(t)
        db.flush()
        db.add(TransportStatusHistory(transport_id=t.id, to_status="draft", changed_by=p.user.id))
        db.flush()
        record(
            db,
            actor=p.user,
            action="transport.created",
            entity_type="transport",
            entity_id=str(t.id),
            operation_code=t.code,
            after=_snapshot(t),
        )
        return detail(db, t, p)

    return idempotent(request, db, p.user, body, run, 201)


@router.patch("/transports/{transport_id}", response_model=TransportDetail)
def update_transport(
    transport_id: uuid.UUID,
    body: TransportUpdate,
    p: Principal = Depends(require("transport.edit")),
    db: Session = USE_DB,
):
    t = _get(db, transport_id, lock=True)
    _require_status(t, *EDITABLE)
    if t.version != body.version:
        raise AppError(
            409, "version_conflict", "Changed by someone else", current_version=t.version
        )
    _validate_refs(db, body)
    before = _snapshot(t)
    for f in FIELDS:
        setattr(t, f, getattr(body, f))
    t.version += 1
    db.flush()
    record(
        db,
        actor=p.user,
        action="transport.updated",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        before=before,
        after=_snapshot(t),
    )
    return detail(db, t, p)


@router.post("/transports/{transport_id}/assign", response_model=TransportDetail)
def assign(
    transport_id: uuid.UUID,
    p: Principal = Depends(require("transport.assign")),
    db: Session = USE_DB,
):
    t = _get(db, transport_id, lock=True)
    _require_status(t, "draft")
    # Nothing is required to move on: missing data is shown on the transport and can be
    # filled in later (Adrian, 28.12: never block work for a missing detail).
    _move(db, t, "pending_documentation", p.user)
    return detail(db, t, p)


@router.post("/transports/{transport_id}/submit-documentation", response_model=TransportDetail)
def submit_documentation(
    transport_id: uuid.UUID,
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    if not (p.has("transport.submit") or p.has("cargo.submit")):
        raise forbidden("missing_permission", "Missing permission: cargo.submit")
    t = _get(db, transport_id, lock=True)
    _require_status(t, "pending_documentation")
    lines = cargo_lines(db, t.id)
    if not lines:
        raise AppError(422, "cargo_missing", "Add at least one cargo line")
    problems = {c.line_no: line_problems(c) for c in lines if line_problems(c)}
    if problems:
        raise AppError(
            422,
            "cargo_incomplete",
            "Every cargo line needs gross and tare with a positive net weight",
            lines=problems,
        )
    for c in lines:
        c.status = "submitted"
    t.documentation_submitted_by = p.user.id
    t.documentation_approved_at = None
    appr = Approval(
        entity_type="transport",
        entity_id=t.id,
        approval_type="documentation",
        requested_by=p.user.id,
    )
    db.add(appr)
    _move(db, t, "pending_price_approval", p.user)
    if not approvals_required(db):
        _decide_documentation(db, t, appr, p.user, "approved", AUTO, auto=True)
    return detail(db, t, p)


def _pending_approval(db: Session, t: Transport, kind: str) -> Approval:
    a = db.execute(
        select(Approval).where(
            Approval.entity_type == "transport",
            Approval.entity_id == t.id,
            Approval.approval_type == kind,
            Approval.decision == "pending",
        )
    ).scalar_one_or_none()
    if a is None:
        raise AppError(409, "no_pending_approval", "Nothing to decide")
    return a


@router.post("/transports/{transport_id}/documentation-decision", response_model=TransportDetail)
def decide_documentation(
    transport_id: uuid.UUID,
    body: Decision,
    request: Request,
    p: Principal = Depends(require("documentation.approve")),
    db: Session = USE_DB,
):
    ensure_online(request)
    t = _get(db, transport_id, lock=True)
    _require_status(t, "pending_price_approval")
    a = _pending_approval(db, t, "documentation")
    ensure_not_self(p.user, a.requested_by, t.documentation_submitted_by)
    _decide_documentation(db, t, a, p.user, body.decision, body.comment)
    return detail(db, t, p)


def _decide_documentation(
    db: Session,
    t: Transport,
    a: Approval,
    actor: User,
    decision: str,
    comment: str | None,
    auto: bool = False,
) -> None:
    # an automatic approval has no second person (the database keeps four-eyes rows honest)
    a.decision, a.decided_by, a.comment = decision, None if auto else actor.id, comment
    a.decided_at = datetime.now(UTC)
    db.flush()
    lines = cargo_lines(db, t.id)
    if decision == "approved":
        t.documentation_approved_at = a.decided_at
        for c in lines:
            c.status = "approved"
        record(
            db,
            actor=actor,
            action="transport.documentation_approved",
            entity_type="transport",
            entity_id=str(t.id),
            operation_code=t.code,
            after={"auto": True} if auto else None,
        )
        # Module D: apply the approved prices; a missing/expired price holds the transport.
        try_advance(db, t, actor)
    else:
        if not comment:
            raise AppError(422, "comment_required", "Say why it is rejected")
        for c in lines:
            c.status = "draft"
        _move(db, t, "pending_documentation", actor, comment)


# ---------------------------------------------------------------- seals


@router.post("/transports/{transport_id}/seals", response_model=TransportDetail, status_code=201)
def register_seal(
    transport_id: uuid.UUID,
    body: SealCreate,
    request: Request,
    p: Principal = Depends(require("seal.register", "seal.photo")),
    db: Session = USE_DB,
):
    def run():
        t = _get(db, transport_id, lock=True)
        if not can_see(p, t):
            raise not_found("transport")
        if (
            "driver" in {r.code for r in p.user.roles}
            and t.driver_user_id != p.user.id
            and not (p.permissions & FULL_VIEW)
        ):
            raise forbidden("not_assigned", "Only the assigned driver can seal this transport")
        _require_status(t, "pending_seal_verification")
        if _active_seal(t) is not None:
            raise AppError(409, "seal_already_active", "This transport already has a seal")
        _attachment(db, body.photo_attachment_id, t, {"seal_installed"})
        number = body.seal_number.strip().upper()
        seal = Seal(
            transport_id=t.id,
            seal_number=number,
            installed_by=p.user.id,
            photo_attachment_id=body.photo_attachment_id,
        )
        db.add(seal)
        try:
            with db.begin_nested():
                db.flush()
        except IntegrityError as e:
            raise AppError(409, "seal_number_used", "This seal number was already used") from e
        record(
            db,
            actor=p.user,
            action="seal.installed",
            entity_type="transport",
            entity_id=str(t.id),
            operation_code=t.code,
            after={"seal_number": number, "photo": str(body.photo_attachment_id)},
        )
        db.expire(t, ["seals"])
        return detail(db, t, p)

    return idempotent(request, db, p.user, body, run, 201)


@router.post("/seals/{seal_id}/verify-origin", response_model=TransportDetail)
def verify_origin(
    seal_id: uuid.UUID,
    body: SealCheck,
    p: Principal = Depends(require("seal.verify_origin")),
    db: Session = USE_DB,
):
    seal = db.get(Seal, seal_id)
    if seal is None:
        raise not_found("seal")
    t = _get(db, seal.transport_id, lock=True)
    if not can_see(p, t):
        raise not_found("seal")
    _require_status(t, "pending_seal_verification")
    if seal.status != "installed":
        raise AppError(409, "seal_not_installed", "This seal is not waiting for verification")
    ensure_not_self(p.user, seal.installed_by, code="seal_self_verification")
    if body.photo_attachment_id:
        _attachment(db, body.photo_attachment_id, t, {"seal_origin", "seal_installed"})
    matches = body.observed_number.strip().upper() == seal.seal_number
    db.add(
        SealVerification(
            seal_id=seal.id,
            stage="origin",
            verified_by=p.user.id,
            observed_number=body.observed_number.strip().upper(),
            number_matches=matches,
            integrity=body.integrity,
            photo_attachment_id=body.photo_attachment_id,
            notes=body.notes,
        )
    )
    db.flush()
    ok = matches and body.integrity == "intact"
    seal.status = "verified_origin" if ok else ("mismatch" if not matches else "damaged")
    record(
        db,
        actor=p.user,
        action="seal.verified_origin" if ok else "seal.origin_problem",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        after={"matches": matches, "integrity": body.integrity},
    )
    if ok:
        db.add(
            Approval(
                entity_type="transport",
                entity_id=t.id,
                approval_type="departure",
                requested_by=p.user.id,
            )
        )
        _move(db, t, "pending_departure_approval", p.user)
        if not approvals_required(db):
            dep = _pending_approval(db, t, "departure")
            dep.decision, dep.decided_by, dep.comment = "approved", None, AUTO
            dep.decided_at = datetime.now(UTC)
            _move(db, t, "approved_for_departure", p.user, AUTO)
    else:
        create_incident(
            db,
            category="seal_mismatch" if not matches else "seal_damaged",
            description=(
                f"Verificare la plecare {t.code}: "
                + (
                    "numărul citit diferă de cel înregistrat"
                    if not matches
                    else "sigiliu deteriorat"
                )
                + ". Trebuie montat un sigiliu nou."
            ),
            actor=p.user,
            transport=t,
        )
    db.expire(t, ["seals"])
    return detail(db, t, p)


# ---------------------------------------------------------------- departure and gate


@router.post("/transports/{transport_id}/departure-decision", response_model=TransportDetail)
def decide_departure(
    transport_id: uuid.UUID,
    body: Decision,
    request: Request,
    p: Principal = Depends(require("departure.approve")),
    db: Session = USE_DB,
):
    ensure_online(request)
    t = _get(db, transport_id, lock=True)
    _require_status(t, "pending_departure_approval")
    ensure_not_self(p.user, t.created_by, t.responsible_user_id)
    a = _pending_approval(db, t, "departure")
    a.decision, a.decided_by, a.comment = body.decision, p.user.id, body.comment
    a.decided_at = datetime.now(UTC)
    db.flush()
    if body.decision == "approved":
        _move(db, t, "approved_for_departure", p.user, body.comment)
    else:
        if not body.comment:
            raise AppError(422, "comment_required", "Say why it is rejected")
        seal = _active_seal(t)
        if seal is not None:
            seal.status = "replaced"  # the load is reopened: a new seal is needed
        _move(db, t, "pending_seal_verification", p.user, body.comment)
    db.expire(t, ["seals"])
    return detail(db, t, p)


@router.post("/transports/{transport_id}/gate-exit", response_model=TransportDetail)
def gate_exit(
    transport_id: uuid.UUID,
    body: GateExit,
    request: Request,
    p: Principal = Depends(require("transport.gate_exit")),
    db: Session = USE_DB,
):
    ensure_online(request)
    t = _get(db, transport_id, lock=True)
    if not can_see(p, t):
        raise not_found("transport")
    _require_status(t, "approved_for_departure")
    if t.truck is None or normalize_registration(body.registration) != t.truck.registration:
        raise AppError(
            409, "registration_mismatch", "The truck at the gate is not the approved one"
        )
    _move(db, t, "in_transit", p.user, f"gate exit {t.truck.registration}")
    if t.direction == "outgoing":
        ship_from_stock(db, t, p.user)
    return detail(db, t, p)


def ship_from_stock(db: Session, t: Transport, user: User) -> None:
    """Everything that leaves changes the stock: each cargo line's net weight is taken from the
    oldest available lots of its category. A shortfall does not stop the truck at the gate
    (it already left), it raises a stock_shortage incident so the stock is checked."""
    from app.operations.incidents import create_source_incident
    from app.operations.stock import take_fifo

    short: list[str] = []
    for c in db.execute(
        select(CargoItem).where(CargoItem.transport_id == t.id).order_by(CargoItem.line_no)
    ).scalars():
        if c.net_weight is None or c.net_weight <= 0:
            continue
        takes, missing = take_fifo(
            db,
            user,
            c.category_id,
            c.net_weight,
            to_status="shipped",
            zone_id=None,
            ref=t.code,
            action="shipped",
        )
        for taken, *_ in takes:
            taken.shipped_transport_id = t.id
        if missing > 0:
            short.append(f"{c.category.name_ro}: {missing} kg")
    if short:
        create_source_incident(
            db,
            category="stock_shortage",
            description=(
                f"Transportul {t.code} a ieșit cu mai mult decât arăta stocul. Lipsă: "
                + "; ".join(short)
            ),
            actor=None,
            source_type="transport",
            source_id=t.id,
            severity="medium",
        )


# ---------------------------------------------------------------- delivery


@router.post("/transports/{transport_id}/delivery", response_model=TransportDetail)
def announce_delivery(
    transport_id: uuid.UUID,
    body: DeliveryAnnounce,
    p: Principal = Depends(require("delivery.announce")),
    db: Session = USE_DB,
):
    t = _get(db, transport_id, lock=True)
    if t.status in {"cancelled", "completed", "incident_reported", "arrived"}:
        raise AppError(409, "invalid_status", f"Not allowed in status {t.status}")
    if db.execute(select(Delivery).where(Delivery.transport_id == t.id)).first():
        raise AppError(409, "delivery_exists", "Delivery already announced")
    db.add(
        Delivery(
            transport_id=t.id,
            announced_by=p.user.id,
            expected_arrival_at=body.expected_arrival_at,
        )
    )
    db.flush()
    record(
        db,
        actor=p.user,
        action="delivery.announced",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        after={"expected_arrival_at": body.expected_arrival_at},
    )
    return detail(db, t, p)


def _rep_check(p: Principal, t: Transport) -> None:
    if t.delivery_rep_user_id not in (None, p.user.id) and not p.has("transport.edit"):
        raise forbidden("not_assigned", "Only the assigned representative can do this")


def _delivery(db: Session, t: Transport) -> Delivery:
    d = db.execute(select(Delivery).where(Delivery.transport_id == t.id)).scalar_one_or_none()
    if d is None:
        raise AppError(409, "delivery_not_announced", "The delivery was not announced")
    return d


@router.post("/transports/{transport_id}/arrive", response_model=TransportDetail)
def confirm_arrival(
    transport_id: uuid.UUID,
    p: Principal = Depends(require("delivery.verify")),
    db: Session = USE_DB,
):
    t = _get(db, transport_id, lock=True)
    if not can_see(p, t):
        raise not_found("transport")
    _require_status(t, "in_transit")
    _rep_check(p, t)
    d = _delivery(db, t)
    d.arrived_at, d.arrived_confirmed_by = datetime.now(UTC), p.user.id
    _move(db, t, "arrived", p.user)
    return detail(db, t, p)


@router.post("/transports/{transport_id}/destination-verification", response_model=TransportDetail)
def verify_destination(
    transport_id: uuid.UUID,
    body: DestinationCheck,
    request: Request,
    p: Principal = Depends(require("seal.verify_destination", "delivery.confirm")),
    db: Session = USE_DB,
):
    ensure_online(request)
    t = _get(db, transport_id, lock=True)
    if not can_see(p, t):
        raise not_found("transport")
    _require_status(t, "arrived")
    _rep_check(p, t)
    d = _delivery(db, t)
    seal = next((s for s in t.seals if s.status == "verified_origin"), None)
    if seal is None:
        raise AppError(409, "no_verified_seal", "No seal verified at origin")
    if body.photo_attachment_id:
        _attachment(db, body.photo_attachment_id, t, {"seal_destination"})
    ticket = db.get(Attachment, body.ticket_attachment_id) if body.ticket_attachment_id else None
    if body.ticket_attachment_id and (
        ticket is None
        or ticket.entity_type != "transport"
        or ticket.entity_id != t.id
        or ticket.purpose != "ticket_destination"
    ):
        raise AppError(422, "attachment_invalid", "The destination scale ticket is not valid")
    weight = weight_check(db, t, body.received_net_weight)
    observed = body.observed_seal_number.strip().upper()
    matches = observed == seal.seal_number
    db.add(
        SealVerification(
            seal_id=seal.id,
            stage="destination",
            verified_by=p.user.id,
            observed_number=observed,
            number_matches=matches,
            integrity=body.integrity,
            photo_attachment_id=body.photo_attachment_id,
            notes=body.notes,
        )
    )
    seal_ok = matches and body.integrity == "intact"
    seal.status = "verified_destination" if seal_ok else ("mismatch" if not matches else "damaged")
    quantities_ok = weight["ok"]
    ok = seal_ok and quantities_ok
    db.add(
        DeliveryVerification(
            delivery_id=d.id,
            verified_by=p.user.id,
            seal_ok=seal_ok,
            quantities_ok=quantities_ok,
            received_net_weight=body.received_net_weight,
            expected_net_weight=weight["expected"],
            difference_kg=weight["diff_kg"],
            difference_pct=weight["diff_pct"],
            ticket_attachment_id=ticket.id if ticket else None,
            notes=body.notes,
            result="confirmed" if ok else "discrepancy",
        )
    )
    db.flush()
    _move(db, t, "reception_verification", p.user)
    if not seal_ok:
        create_incident(
            db,
            category="seal_mismatch" if not matches else "seal_damaged",
            description=(
                f"Verificare la destinație {t.code}: "
                + (
                    "numărul citit diferă de sigiliul montat la plecare"
                    if not matches
                    else "sigiliu deteriorat la sosire"
                )
            ),
            actor=p.user,
            transport=t,
        )
    if not quantities_ok:
        create_incident(
            db,
            category="weight_discrepancy",
            description=(
                f"Recepție {t.code}: diferență de greutate {weight['diff_kg']} kg "
                f"({weight['diff_pct']}%) – plecare {weight['expected']} kg, "
                f"destinație {body.received_net_weight} kg. "
                f"Prag: {weight['limit_kg']} kg. {body.notes or ''}"
            ).strip(),
            actor=p.user,
            transport=t,
        )
    _move(db, t, "completed" if ok else "incident_reported", p.user)
    db.expire(t, ["seals"])
    return detail(db, t, p)


def tolerance_kg(expected: Decimal) -> Decimal:
    """The smaller of the two limits: EITHER one exceeded raises the alert."""
    s = get_settings()
    return min(
        expected * Decimal(str(s.weight_tolerance_pct)) / 100,
        Decimal(str(s.weight_tolerance_kg)),
    ).quantize(Decimal("0.01"), ROUND_HALF_UP)


def weight_check(db: Session, t: Transport, received: Decimal) -> dict:
    """Compare destination net weight with origin net weight.

    Alert when the difference exceeds EITHER the percentage OR the absolute limit, i.e.
    the smaller of the two (0.5% / 50 kg: at 4 000 kg alert from 20 kg, at 20 000 kg
    from 50 kg).
    """
    nets = [c.net_weight for c in cargo_lines(db, t.id) if c.net_weight is not None]
    if not nets:
        return {"ok": True, "expected": None, "diff_kg": None, "diff_pct": None, "limit_kg": None}
    expected = sum(nets, Decimal(0))
    diff = abs(received - expected)
    limit = tolerance_kg(expected)
    pct = (diff / expected * 100).quantize(Decimal("0.001"), ROUND_HALF_UP) if expected else None
    return {
        "ok": diff <= limit,
        "expected": expected,
        "diff_kg": diff,
        "diff_pct": pct,
        "limit_kg": limit,
    }


# ---------------------------------------------------------------- cancel


@router.post("/transports/{transport_id}/cancel", response_model=TransportDetail)
def cancel(
    transport_id: uuid.UUID,
    body: Reason,
    p: Principal = Depends(require("transport.cancel")),
    db: Session = USE_DB,
):
    t = _get(db, transport_id, lock=True)
    _require_status(t, *CANCELLABLE)
    for a in db.execute(
        select(Approval).where(
            Approval.entity_type == "transport",
            Approval.entity_id == t.id,
            Approval.decision == "pending",
        )
    ).scalars():
        a.decision, a.comment, a.decided_at = "rejected", "transport cancelled", datetime.now(UTC)
        a.decided_by = p.user.id if a.requested_by != p.user.id else None
    _move(db, t, "cancelled", p.user, body.reason)
    return detail(db, t, p)


def on_incident_closed(db: Session, inc: Incident, actor: User) -> None:
    """A transport stuck in incident_reported completes once all its incidents are closed."""
    if inc.source_entity_type != "transport" or inc.source_entity_id is None:
        return
    t = _get(db, inc.source_entity_id, lock=True)
    if t.status == "incident_reported" and _open_incidents(db, t) == 0:
        _move(db, t, "completed", actor, f"incidents closed ({inc.code})")
