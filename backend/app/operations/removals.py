"""Module G (Phase 4): taking company property out through the gate (outside transports).

draft -> pending_approval -> approved -> completed (gate check, photo at the gate)
                          -> rejected
draft/pending_approval -> cancelled
Approver != requester, gate guard != requester (DB CHECKs too). Approval and the gate check
need a live connection; goods that do not match the approved list raise an incident.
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
    Approval,
    Attachment,
    PropertyRemovalItem,
    PropertyRemovalRequest,
    User,
)
from app.operations.attachments import attachment_out
from app.operations.common import ensure_online, idempotent, next_code
from app.operations.features import approvals_required
from app.operations.gate import _incident_refs
from app.operations.schemas import Ref
from app.operations.security_schemas import (
    RemovalDecision,
    RemovalGateCheck,
    RemovalIn,
    RemovalItemOut,
    RemovalOut,
    RemovalUpdate,
    RemovalVersion,
)
from app.rbac.deps import Principal, ensure_not_self, get_active_principal, require

router = APIRouter(tags=["removals"])


def _ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def _photos(db: Session, r: PropertyRemovalRequest, purpose: str) -> list[Attachment]:
    return list(
        db.execute(
            select(Attachment).where(
                Attachment.entity_type == "removal",
                Attachment.entity_id == r.id,
                Attachment.purpose == purpose,
            )
        ).scalars()
    )


def _actions(p: Principal, r: PropertyRemovalRequest) -> list[str]:
    mine = r.requested_by == p.user.id
    acts: list[str] = []
    if r.status == "draft" and mine:
        acts += ["edit", "submit", "cancel"]
    if r.status == "pending_approval":
        if mine:
            acts.append("cancel")
        elif p.has("removal.approve"):
            acts.append("decide")
    if r.status == "approved" and p.has("removal.gate_check") and not mine:
        acts.append("gate_check")
    return acts


def removal_out(db: Session, r: PropertyRemovalRequest, p: Principal) -> RemovalOut:
    items = db.execute(
        select(PropertyRemovalItem)
        .where(PropertyRemovalItem.request_id == r.id)
        .order_by(PropertyRemovalItem.description)
    ).scalars()
    atts = db.execute(
        select(Attachment)
        .where(Attachment.entity_type == "removal", Attachment.entity_id == r.id)
        .order_by(Attachment.uploaded_at)
    ).scalars()
    return RemovalOut(
        id=r.id,
        code=r.code,
        status=r.status,
        reason=r.reason,
        destination=r.destination,
        requested_by=_ref(db, r.requested_by),  # type: ignore[arg-type]
        created_at=r.created_at,
        submitted_at=r.submitted_at,
        approved_by=_ref(db, r.approved_by),
        approved_at=r.approved_at,
        decision_comment=r.decision_comment,
        gate_checked_by=_ref(db, r.gate_checked_by),
        gate_checked_at=r.gate_checked_at,
        gate_notes=r.gate_notes,
        items=[
            RemovalItemOut(id=i.id, description=i.description, quantity=i.quantity, unit=i.unit)
            for i in items
        ],
        attachments=[attachment_out(db, a) for a in atts],
        incidents=_incident_refs(db, "removal", r.id),
        actions=_actions(p, r),
        version=r.version,
    )


def _can_see(p: Principal, r: PropertyRemovalRequest) -> bool:
    return p.has("removal.read") or p.has("removal.approve") or r.requested_by == p.user.id


def visible_removal(
    db: Session, p: Principal, removal_id: uuid.UUID, lock: bool = False
) -> PropertyRemovalRequest:
    stmt = select(PropertyRemovalRequest).where(PropertyRemovalRequest.id == removal_id)
    if lock:
        stmt = stmt.with_for_update()
    r = db.execute(stmt).scalar_one_or_none()
    if r is None or not _can_see(p, r):
        raise not_found("removal")
    return r


def _check_version(r: PropertyRemovalRequest, version: int) -> None:
    if r.version != version:
        raise AppError(409, "version_conflict", "Changed by someone else")


def _set_items(db: Session, r: PropertyRemovalRequest, body: RemovalIn) -> None:
    for old in db.execute(
        select(PropertyRemovalItem).where(PropertyRemovalItem.request_id == r.id)
    ).scalars():
        db.delete(old)
    db.flush()
    for it in body.items:
        db.add(
            PropertyRemovalItem(
                request_id=r.id, description=it.description, quantity=it.quantity, unit=it.unit
            )
        )


def _audit(db: Session, p: Principal, r: PropertyRemovalRequest, action: str, **after) -> None:
    db.flush()
    record(
        db,
        actor=p.user,
        action=f"removal.{action}",
        entity_type="removal",
        entity_id=str(r.id),
        operation_code=r.code,
        after={"status": r.status, **after},
    )


@router.get("/removals", response_model=list[RemovalOut])
def list_removals(
    scope: str = Query(default="all", pattern="^(all|mine|pending|gate)$"),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    if not (p.has("removal.read") or p.has("removal.request") or p.has("removal.approve")):
        raise AppError(403, "missing_permission", "Missing permission: removal.read")
    stmt = select(PropertyRemovalRequest).order_by(PropertyRemovalRequest.created_at.desc())
    if scope == "mine" or not (p.has("removal.read") or p.has("removal.approve")):
        stmt = stmt.where(PropertyRemovalRequest.requested_by == p.user.id)
    if scope == "pending":
        stmt = stmt.where(PropertyRemovalRequest.status == "pending_approval")
    elif scope == "gate":
        stmt = stmt.where(PropertyRemovalRequest.status == "approved")
    elif scope == "all":
        stmt = stmt.where(
            or_(
                PropertyRemovalRequest.status != "draft",
                PropertyRemovalRequest.requested_by == p.user.id,
            )
        )
    return [removal_out(db, r, p) for r in db.execute(stmt.limit(300)).scalars()]


@router.get("/removals/{removal_id}", response_model=RemovalOut)
def get_removal(
    removal_id: uuid.UUID, p: Principal = Depends(get_active_principal), db: Session = USE_DB
):
    return removal_out(db, visible_removal(db, p, removal_id), p)


@router.post("/removals", response_model=RemovalOut, status_code=201)
def create_removal(
    body: RemovalIn,
    request: Request,
    p: Principal = Depends(require("removal.request")),
    db: Session = USE_DB,
):
    def run() -> RemovalOut:
        r = PropertyRemovalRequest(
            code=next_code(db, "IEB"),
            requested_by=p.user.id,
            reason=body.reason,
            destination=body.destination,
        )
        db.add(r)
        db.flush()
        _set_items(db, r, body)
        _audit(db, p, r, "created", items=len(body.items))
        return removal_out(db, r, p)

    return idempotent(request, db, p.user, body, run, 201)


@router.put("/removals/{removal_id}", response_model=RemovalOut)
def update_removal(
    removal_id: uuid.UUID,
    body: RemovalUpdate,
    p: Principal = Depends(require("removal.request")),
    db: Session = USE_DB,
):
    r = visible_removal(db, p, removal_id, lock=True)
    if "edit" not in _actions(p, r):
        raise AppError(409, "invalid_status", "Only your own draft can be edited")
    _check_version(r, body.version)
    r.reason, r.destination = body.reason, body.destination
    _set_items(db, r, body)
    r.version += 1
    _audit(db, p, r, "edited", items=len(body.items))
    return removal_out(db, r, p)


@router.post("/removals/{removal_id}/submit", response_model=RemovalOut)
def submit_removal(
    removal_id: uuid.UUID,
    body: RemovalVersion,
    p: Principal = Depends(require("removal.request")),
    db: Session = USE_DB,
):
    r = visible_removal(db, p, removal_id, lock=True)
    if "submit" not in _actions(p, r):
        raise AppError(409, "invalid_status", "Only your own draft can be submitted")
    _check_version(r, body.version)
    now = datetime.now(UTC)
    r.status, r.submitted_at = "pending_approval", now
    r.version += 1
    appr = Approval(
        entity_type="removal",
        entity_id=r.id,
        approval_type="property_removal",
        requested_by=p.user.id,
    )
    db.add(appr)
    _audit(db, p, r, "submitted")
    if not approvals_required(db):
        # Nothing waits for a second person; the guard still checks the goods at the gate.
        r.status, r.approved_by, r.approved_at = "approved", None, now
        appr.decision, appr.decided_by, appr.decided_at = "approved", None, now
        appr.comment = "automat: fără așteptare (vezi auditul)"
        _audit(db, p, r, "approved", auto=True)
    return removal_out(db, r, p)


@router.post("/removals/{removal_id}/cancel", response_model=RemovalOut)
def cancel_removal(
    removal_id: uuid.UUID,
    body: RemovalVersion,
    p: Principal = Depends(require("removal.request")),
    db: Session = USE_DB,
):
    r = visible_removal(db, p, removal_id, lock=True)
    if "cancel" not in _actions(p, r):
        raise AppError(409, "invalid_status", "Cannot be cancelled now")
    _check_version(r, body.version)
    r.status = "cancelled"
    r.version += 1
    _audit(db, p, r, "cancelled")
    return removal_out(db, r, p)


@router.post("/removals/{removal_id}/decision", response_model=RemovalOut)
def decide_removal(
    removal_id: uuid.UUID,
    body: RemovalDecision,
    request: Request,
    p: Principal = Depends(require("removal.approve")),
    db: Session = USE_DB,
):
    ensure_online(request)
    r = visible_removal(db, p, removal_id, lock=True)
    if r.status != "pending_approval":
        raise AppError(409, "invalid_status", "Not waiting for approval")
    _check_version(r, body.version)
    ensure_not_self(p.user, r.requested_by)
    if body.decision == "rejected" and not (body.comment and body.comment.strip()):
        raise AppError(422, "comment_required", "Say why it is rejected")
    now = datetime.now(UTC)
    r.status, r.decision_comment = body.decision, body.comment
    if body.decision == "approved":
        r.approved_by, r.approved_at = p.user.id, now
    r.version += 1
    approval = db.execute(
        select(Approval).where(
            Approval.entity_type == "removal",
            Approval.entity_id == r.id,
            Approval.decision == "pending",
        )
    ).scalar_one_or_none()
    if approval is not None:
        approval.decision, approval.decided_by, approval.decided_at = body.decision, p.user.id, now
        approval.comment = body.comment
    _audit(db, p, r, body.decision)
    return removal_out(db, r, p)


@router.post("/removals/{removal_id}/gate-check", response_model=RemovalOut)
def gate_check_removal(
    removal_id: uuid.UUID,
    body: RemovalGateCheck,
    request: Request,
    p: Principal = Depends(require("removal.gate_check")),
    db: Session = USE_DB,
):
    from app.operations.incidents import create_source_incident

    ensure_online(request)
    r = visible_removal(db, p, removal_id, lock=True)
    if r.status != "approved":
        raise AppError(409, "not_approved", "Goods may leave only with an approved request")
    _check_version(r, body.version)
    ensure_not_self(p.user, r.requested_by)
    photo = db.get(Attachment, body.gate_photo_id) if body.gate_photo_id else None
    if body.gate_photo_id and (
        photo is None
        or photo.entity_type != "removal"
        or photo.entity_id != r.id
        or photo.purpose != "removal_gate"
    ):
        raise AppError(422, "photo_required", "Take a photo of the goods at the gate")
    r.gate_notes = body.notes
    r.version += 1
    if body.matches:
        r.gate_checked_by, r.gate_checked_at = p.user.id, datetime.now(UTC)
        r.status = "completed"
        _audit(db, p, r, "gate_checked", matches=True)
    else:
        _audit(db, p, r, "gate_mismatch", matches=False)
        create_source_incident(
            db,
            category="unapproved_removal",
            description=f"{r.code}: {body.notes}",
            actor=p.user,
            source_type="removal",
            source_id=r.id,
            responsible=r.requested_by,
            auto=True,
        )
    return removal_out(db, r, p)
