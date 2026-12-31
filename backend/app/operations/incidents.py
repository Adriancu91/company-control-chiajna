"""Module I: automatic and manual incidents and their investigation.

open -> under_investigation (investigator assigned, != reporter/responsible)
     -> awaiting_approval (investigator proposes a resolution)
     -> closed (approver, != reporter/responsible/investigator) | back to under_investigation
An approver may also close an incident directly with a resolution note (Phase 2 path).
Every change is a row in incident_status_history plus an audit event; nothing is deleted.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, not_found
from app.models import (
    Attachment,
    Incident,
    IncidentStatusHistory,
    PropertyRemovalRequest,
    Reception,
    SecurityPost,
    SecurityShift,
    Transport,
    TreatmentOp,
    User,
    Visit,
)
from app.operations.attachments import attachment_out
from app.operations.common import ensure_online, next_code
from app.operations.schemas import (
    IncidentAssign,
    IncidentClose,
    IncidentCreate,
    IncidentDecision,
    IncidentHistoryOut,
    IncidentOut,
    IncidentPropose,
    Ref,
)
from app.rbac.deps import Principal, ensure_not_self, require
from app.rbac.service import effective_permissions

router = APIRouter(tags=["incidents"])

# Matrix: incident.read is "all" for these, "own" (reported by me / about my transport) for others.
FULL_VIEW = {"incident.investigate", "incident.approve_closure", "audit.read"}


def _ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def _my_transport_ids(db: Session, user: User):
    return select(Transport.id).where(
        or_(
            Transport.driver_user_id == user.id,
            Transport.delivery_rep_user_id == user.id,
            Transport.responsible_user_id == user.id,
        )
    )


def can_see_incident(db: Session, p: Principal, inc: Incident) -> bool:
    if "incident.read" not in p.permissions:
        return False
    if p.permissions & FULL_VIEW:
        return True
    if p.user.id in (inc.reported_by, inc.responsible_user_id, inc.investigator_user_id):
        return True
    if inc.source_entity_type == "transport" and inc.source_entity_id:
        return inc.source_entity_id in set(db.execute(_my_transport_ids(db, p.user)).scalars())
    return False


def can_close(p: Principal, inc: Incident) -> bool:
    return (
        inc.status != "closed"
        and p.has("incident.approve_closure")
        and p.user.id not in (inc.reported_by, inc.responsible_user_id, inc.investigator_user_id)
    )


def _actions(p: Principal, inc: Incident) -> list[str]:
    acts: list[str] = []
    involved = p.user.id in (inc.reported_by, inc.responsible_user_id)
    if inc.status in ("open", "under_investigation") and p.has("incident.investigate"):
        if not involved:
            acts.append("assign")
    if inc.status == "under_investigation" and inc.investigator_user_id == p.user.id:
        acts.append("propose")
    if inc.status == "awaiting_approval" and can_close(p, inc):
        acts.append("decide")
    if inc.status in ("open", "under_investigation") and can_close(p, inc):
        acts.append("close")
    return acts


def _source_code(db: Session, inc: Incident) -> str | None:
    if inc.source_entity_id is None:
        return None
    model = {
        "transport": Transport,
        "visit": Visit,
        "removal": PropertyRemovalRequest,
        "reception": Reception,
        "treatment": TreatmentOp,
    }.get(inc.source_entity_type or "")
    if model is not None:
        obj = db.get(model, inc.source_entity_id)
        return obj.code if obj else None  # type: ignore[attr-defined]
    if inc.source_entity_type == "shift":
        sh = db.get(SecurityShift, inc.source_entity_id)
        post = db.get(SecurityPost, sh.post_id) if sh else None
        return post.name if post else None
    return None


def create_source_incident(
    db: Session,
    *,
    category: str,
    description: str,
    actor: User | None,
    source_type: str | None,
    source_id: uuid.UUID | None,
    responsible: uuid.UUID | None = None,
    severity: str = "high",
    auto: bool = True,
) -> Incident:
    """Incident about a visit, a removal or a shift. `actor=None` = raised by the system."""
    inc = Incident(
        code=next_code(db, "INC"),
        category=category,
        severity=severity,
        description=description,
        source_entity_type=source_type,
        source_entity_id=source_id,
        auto_generated=auto,
        reported_by=actor.id if actor else None,
        responsible_user_id=responsible,
    )
    db.add(inc)
    db.flush()
    db.add(
        IncidentStatusHistory(
            incident_id=inc.id, to_status="open", changed_by=actor.id if actor else None
        )
    )
    db.flush()
    record(
        db,
        actor=actor,
        action="incident.created",
        entity_type="incident",
        entity_id=str(inc.id),
        operation_code=inc.code,
        after={"category": category, "auto": auto, "source": source_type},
    )
    return inc


def incident_out(db: Session, inc: Incident, p: Principal, full: bool = False) -> IncidentOut:
    source_code = _source_code(db, inc)
    out = IncidentOut(
        id=inc.id,
        code=inc.code,
        category=inc.category,
        severity=inc.severity,
        description=inc.description,
        status=inc.status,
        auto_generated=inc.auto_generated,
        source_entity_type=inc.source_entity_type,
        source_entity_id=inc.source_entity_id,
        source_code=source_code,
        reported_by=_ref(db, inc.reported_by),
        responsible=_ref(db, inc.responsible_user_id),
        investigator=_ref(db, inc.investigator_user_id),
        created_at=inc.created_at,
        resolution_notes=inc.resolution_notes,
        closed_by=_ref(db, inc.closed_by),
        closed_at=inc.closed_at,
        can_close=can_close(p, inc),
        actions=_actions(p, inc),
        version=inc.version,
    )
    if full:
        out.history = [
            IncidentHistoryOut(
                from_status=h.from_status,
                to_status=h.to_status,
                changed_by=_ref(db, h.changed_by),
                changed_at=h.changed_at,
                note=h.note,
            )
            for h in db.execute(
                select(IncidentStatusHistory)
                .where(IncidentStatusHistory.incident_id == inc.id)
                .order_by(IncidentStatusHistory.id)
            ).scalars()
        ]
        out.attachments = [
            attachment_out(db, a)
            for a in db.execute(
                select(Attachment).where(
                    Attachment.entity_type == "incident", Attachment.entity_id == inc.id
                )
            ).scalars()
        ]
    return out


@router.get("/incidents", response_model=list[IncidentOut])
def list_incidents(
    status: str | None = Query(default=None, pattern="^(open|closed)$"),
    p: Principal = Depends(require("incident.read")),
    db: Session = USE_DB,
):
    stmt = select(Incident).order_by(Incident.created_at.desc()).limit(300)
    if status == "open":
        stmt = stmt.where(Incident.status != "closed")
    elif status == "closed":
        stmt = stmt.where(Incident.status == "closed")
    if not p.permissions & FULL_VIEW:
        stmt = stmt.where(
            or_(
                Incident.reported_by == p.user.id,
                Incident.responsible_user_id == p.user.id,
                Incident.investigator_user_id == p.user.id,
                Incident.source_entity_id.in_(_my_transport_ids(db, p.user)),
            )
        )
    return [incident_out(db, i, p) for i in db.execute(stmt).scalars()]


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(
    incident_id: uuid.UUID,
    p: Principal = Depends(require("incident.read")),
    db: Session = USE_DB,
):
    inc = db.get(Incident, incident_id)
    if inc is None or not can_see_incident(db, p, inc):
        raise not_found("incident")
    return incident_out(db, inc, p, full=True)


@router.post("/incidents", response_model=IncidentOut, status_code=201)
def report_incident(
    body: IncidentCreate,
    p: Principal = Depends(require("incident.report")),
    db: Session = USE_DB,
):
    from app.operations.transports import create_incident, visible_transport

    if body.source_type is not None:
        if body.transport_id is not None or body.source_id is None:
            raise AppError(422, "validation_error", "Give either a transport or one source")
        responsible = _check_source(db, p, body.source_type, body.source_id)
        inc = create_source_incident(
            db,
            category=body.category,
            description=body.description,
            actor=p.user,
            source_type=body.source_type,
            source_id=body.source_id,
            responsible=responsible,
            severity=body.severity,
            auto=False,
        )
        return incident_out(db, inc, p, full=True)
    t = visible_transport(db, p, body.transport_id) if body.transport_id else None
    inc = create_incident(
        db,
        category=body.category,
        description=body.description,
        actor=p.user,
        transport=t,
        severity=body.severity,
        auto=False,
    )
    return incident_out(db, inc, p, full=True)


@router.post("/incidents/{incident_id}/close", response_model=IncidentOut)
def close_incident(
    incident_id: uuid.UUID,
    body: IncidentClose,
    p: Principal = Depends(require("incident.approve_closure")),
    db: Session = USE_DB,
):
    from app.operations.transports import on_incident_closed

    inc = db.execute(
        select(Incident).where(Incident.id == incident_id).with_for_update()
    ).scalar_one_or_none()
    if inc is None:
        raise not_found("incident")
    if inc.status == "closed":
        raise AppError(409, "invalid_status", "Already closed")
    if inc.version != body.version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    ensure_not_self(p.user, inc.reported_by, inc.responsible_user_id, inc.investigator_user_id)
    frm = inc.status
    inc.status, inc.resolution_notes = "closed", body.resolution_notes
    inc.closed_by, inc.closed_at = p.user.id, datetime.now(UTC)
    inc.version += 1
    db.add(
        IncidentStatusHistory(
            incident_id=inc.id,
            from_status=frm,
            to_status="closed",
            changed_by=p.user.id,
            note=body.resolution_notes,
        )
    )
    db.flush()
    record(
        db,
        actor=p.user,
        action="incident.closed",
        entity_type="incident",
        entity_id=str(inc.id),
        operation_code=inc.code,
        before={"status": frm},
        after={"status": "closed", "resolution": body.resolution_notes},
    )
    on_incident_closed(db, inc, p.user)
    return incident_out(db, inc, p, full=True)


def _check_source(db: Session, p: Principal, source_type: str, source_id: uuid.UUID):
    """The reporter must be able to see what the incident is about. Returns the responsible."""
    from app.operations.gate import can_see_visit
    from app.operations.removals import visible_removal

    if source_type == "visit":
        if not can_see_visit(db, p, source_id):
            raise not_found("visit")
        v = db.get(Visit, source_id)
        return v.host_user_id if v else None
    if source_type == "removal":
        return visible_removal(db, p, source_id).requested_by
    sh = db.get(SecurityShift, source_id)
    if sh is None or not (p.has("shift.read") or p.has("shift.start_end")):
        raise not_found("shift")
    return sh.planned_user_id


def _locked(db: Session, incident_id: uuid.UUID, version: int) -> Incident:
    inc = db.execute(
        select(Incident).where(Incident.id == incident_id).with_for_update()
    ).scalar_one_or_none()
    if inc is None:
        raise not_found("incident")
    if inc.version != version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    return inc


def _move(db: Session, inc: Incident, to: str, actor: User, note: str | None, **after) -> None:
    frm = inc.status
    inc.status = to
    inc.version += 1
    db.add(
        IncidentStatusHistory(
            incident_id=inc.id, from_status=frm, to_status=to, changed_by=actor.id, note=note
        )
    )
    db.flush()
    record(
        db,
        actor=actor,
        action=f"incident.{to}",
        entity_type="incident",
        entity_id=str(inc.id),
        operation_code=inc.code,
        before={"status": frm},
        after={"status": to, **after},
    )


@router.get("/incident-investigators", response_model=list[Ref])
def investigators(p: Principal = Depends(require("incident.investigate")), db: Session = USE_DB):
    users = db.execute(
        select(User).where(User.status == "active").order_by(User.full_name)
    ).scalars()
    return [
        Ref(id=u.id, name=u.full_name)
        for u in users
        if "incident.investigate" in effective_permissions(u)
    ]


@router.post("/incidents/{incident_id}/assign", response_model=IncidentOut)
def assign_investigator(
    incident_id: uuid.UUID,
    body: IncidentAssign,
    p: Principal = Depends(require("incident.investigate")),
    db: Session = USE_DB,
):
    inc = _locked(db, incident_id, body.version)
    if "assign" not in _actions(p, inc):
        raise AppError(409, "invalid_status", "Cannot assign an investigator now")
    who = db.get(User, body.investigator_user_id)
    if (
        who is None
        or who.status != "active"
        or "incident.investigate" not in effective_permissions(who)
    ):
        raise AppError(422, "validation_error", "Not an investigator", field="investigator_user_id")
    if who.id in (inc.reported_by, inc.responsible_user_id):
        raise AppError(
            403, "self_investigation", "The reporter or the person responsible cannot investigate"
        )
    inc.investigator_user_id = who.id
    _move(db, inc, "under_investigation", p.user, None, investigator=str(who.id))
    return incident_out(db, inc, p, full=True)


@router.post("/incidents/{incident_id}/propose", response_model=IncidentOut)
def propose_resolution(
    incident_id: uuid.UUID,
    body: IncidentPropose,
    p: Principal = Depends(require("incident.investigate")),
    db: Session = USE_DB,
):
    inc = _locked(db, incident_id, body.version)
    if "propose" not in _actions(p, inc):
        raise AppError(409, "invalid_status", "Only the investigator can propose a resolution")
    inc.resolution_notes = body.resolution_notes
    _move(db, inc, "awaiting_approval", p.user, body.resolution_notes)
    return incident_out(db, inc, p, full=True)


@router.post("/incidents/{incident_id}/decision", response_model=IncidentOut)
def decide_resolution(
    incident_id: uuid.UUID,
    body: IncidentDecision,
    request: Request,
    p: Principal = Depends(require("incident.approve_closure")),
    db: Session = USE_DB,
):
    from app.operations.transports import on_incident_closed

    ensure_online(request)
    inc = _locked(db, incident_id, body.version)
    if inc.status != "awaiting_approval":
        raise AppError(409, "invalid_status", "No resolution waiting for approval")
    ensure_not_self(p.user, inc.reported_by, inc.responsible_user_id, inc.investigator_user_id)
    if body.decision == "rejected":
        if not (body.comment and body.comment.strip()):
            raise AppError(422, "comment_required", "Say what is missing")
        _move(db, inc, "under_investigation", p.user, body.comment, decision="rejected")
        return incident_out(db, inc, p, full=True)
    inc.closed_by, inc.closed_at = p.user.id, datetime.now(UTC)
    _move(db, inc, "closed", p.user, body.comment, decision="approved")
    on_incident_closed(db, inc, p.user)
    return incident_out(db, inc, p, full=True)
