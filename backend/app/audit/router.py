import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.audit.service import CLAUDE_AGENT, verify_chain
from app.core.db import USE_DB
from app.models import AuditEvent, User
from app.rbac.deps import Principal, require

router = APIRouter(prefix="/audit", tags=["audit"])

# Plain areas for the audit screen: each is a set of action prefixes.
AREAS: dict[str, tuple[str, ...]] = {
    "gate": ("visit", "visitor", "removal", "shift", "security_post", "vehicle_exception"),
    "reception": ("reception", "container"),
    "treatment": ("treatment",),
    "stock": ("stock",),
    "transport": ("transport", "seal", "cargo", "delivery", "document"),
    "price": ("price",),
    "incident": ("incident",),
    "accounts": ("auth", "user", "role", "connector", "settings"),
}


class AuditOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    actor_roles: list[str]
    action: str
    entity_type: str
    entity_id: str | None
    operation_code: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    ip: str | None
    request_id: str | None
    # "claude": asked for in a conversation with Claude, done in the person's name
    via: str | None = None


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_before_id: int | None


class ChainStatus(BaseModel):
    ok: bool
    first_broken_id: int | None


@router.get("", response_model=AuditPage)
def list_events(
    before_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    action: str | None = Query(default=None, max_length=64),
    area: str | None = Query(default=None, max_length=20),
    entity_type: str | None = Query(default=None, max_length=64),
    entity_id: str | None = Query(default=None, max_length=64),
    code: str | None = Query(default=None, max_length=64),
    actor_user_id: uuid.UUID | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    p: Principal = Depends(require("audit.read")),
    db: Session = USE_DB,
):
    stmt = (
        select(AuditEvent, User.full_name)
        .outerjoin(User, User.id == AuditEvent.actor_user_id)
        .order_by(AuditEvent.id.desc())
        .limit(limit + 1)
    )
    if before_id:
        stmt = stmt.where(AuditEvent.id < before_id)
    if action:
        stmt = stmt.where(AuditEvent.action.like(f"{action}%"))
    if area in AREAS:
        stmt = stmt.where(or_(*(AuditEvent.action.like(f"{x}.%") for x in AREAS[area])))
    if entity_type:
        stmt = stmt.where(AuditEvent.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    if code:
        stmt = stmt.where(AuditEvent.operation_code == code.strip().upper())
    if actor_user_id:
        stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
    if date_from:
        stmt = stmt.where(AuditEvent.occurred_at >= date_from)
    if date_to:
        stmt = stmt.where(AuditEvent.occurred_at < date_to)
    rows = db.execute(stmt).all()
    items = [
        AuditOut(
            id=e.id,
            occurred_at=e.occurred_at,
            actor_user_id=e.actor_user_id,
            actor_name=name,
            actor_roles=list(e.actor_roles or []),
            action=e.action,
            entity_type=e.entity_type,
            entity_id=e.entity_id,
            operation_code=e.operation_code,
            before=e.before,
            after=e.after,
            ip=e.ip,
            request_id=e.request_id,
            via="claude" if e.user_agent == CLAUDE_AGENT else None,
        )
        for e, name in rows[:limit]
    ]
    return AuditPage(items=items, next_before_id=items[-1].id if len(rows) > limit else None)


@router.get("/verify", response_model=ChainStatus)
def verify(p: Principal = Depends(require("audit.read")), db: Session = USE_DB):
    ok, broken = verify_chain(db)
    return ChainStatus(ok=ok, first_broken_id=broken)
