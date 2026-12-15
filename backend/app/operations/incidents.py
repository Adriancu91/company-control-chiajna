"""Module I, minimal part needed in Phase 2: automatic and manual incidents, closure.

The full investigation workflow (investigator, approval of the resolution) comes in Phase 4.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import get_db
from app.core.errors import AppError, not_found
from app.models import Attachment, Incident, IncidentStatusHistory, Transport, User
from app.operations.attachments import attachment_out
from app.operations.schemas import (
    IncidentClose,
    IncidentCreate,
    IncidentHistoryOut,
    IncidentOut,
    Ref,
)
from app.rbac.deps import Principal, ensure_not_self, require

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
    if inc.reported_by == p.user.id or inc.responsible_user_id == p.user.id:
        return True
    if inc.source_entity_type == "transport" and inc.source_entity_id:
        return inc.source_entity_id in set(db.execute(_my_transport_ids(db, p.user)).scalars())
    return False


def can_close(p: Principal, inc: Incident) -> bool:
    return (
        inc.status != "closed"
        and p.has("incident.approve_closure")
        and p.user.id not in (inc.reported_by, inc.responsible_user_id)
    )


def incident_out(db: Session, inc: Incident, p: Principal, full: bool = False) -> IncidentOut:
    source_code = None
    if inc.source_entity_type == "transport" and inc.source_entity_id:
        t = db.get(Transport, inc.source_entity_id)
        source_code = t.code if t else None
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
        reported_by=_ref(db, inc.reported_by),  # type: ignore[arg-type]
        created_at=inc.created_at,
        resolution_notes=inc.resolution_notes,
        closed_by=_ref(db, inc.closed_by),
        closed_at=inc.closed_at,
        can_close=can_close(p, inc),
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
    db: Session = Depends(get_db),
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
                Incident.source_entity_id.in_(_my_transport_ids(db, p.user)),
            )
        )
    return [incident_out(db, i, p) for i in db.execute(stmt).scalars()]


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(
    incident_id: uuid.UUID,
    p: Principal = Depends(require("incident.read")),
    db: Session = Depends(get_db),
):
    inc = db.get(Incident, incident_id)
    if inc is None or not can_see_incident(db, p, inc):
        raise not_found("incident")
    return incident_out(db, inc, p, full=True)


@router.post("/incidents", response_model=IncidentOut, status_code=201)
def report_incident(
    body: IncidentCreate,
    p: Principal = Depends(require("incident.report")),
    db: Session = Depends(get_db),
):
    from app.operations.transports import create_incident, visible_transport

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
    db: Session = Depends(get_db),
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
    ensure_not_self(p.user, inc.reported_by, inc.responsible_user_id)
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
