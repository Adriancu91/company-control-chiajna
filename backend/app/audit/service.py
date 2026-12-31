"""Append-only, hash-chained audit trail.

Every event is written in the same transaction as the business change. The hash chain
(sha256 of previous hash + canonical event content) makes direct database edits detectable.
"""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.context import get_context
from app.models import AuditEvent, User

GENESIS_HASH = "0" * 64
# User agent of everything done through the administrator's Claude app (app.assistant).
CLAUDE_AGENT = "Claude (conector)"
_AUDIT_LOCK_KEY = 7_340_001  # pg advisory lock id serialising the chain

SENSITIVE_KEYS = {"password", "password_hash", "mfa_secret", "refresh_token", "token"}


def _scrub(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {k: ("***" if k in SENSITIVE_KEYS else v) for k, v in data.items()}


def _canonical(value: Any) -> str:
    def default(o: Any) -> str:
        if isinstance(o, datetime):
            return o.isoformat()
        return str(o)

    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=default)


def compute_hash(prev_hash: str, payload: dict[str, Any]) -> str:
    from app.core.security import sha256_hex

    return sha256_hex(prev_hash + _canonical(payload))


def _payload(ev: AuditEvent) -> dict[str, Any]:
    return {
        "occurred_at": ev.occurred_at.isoformat(),
        "actor_user_id": str(ev.actor_user_id) if ev.actor_user_id else None,
        "actor_roles": list(ev.actor_roles or []),
        "action": ev.action,
        "entity_type": ev.entity_type,
        "entity_id": ev.entity_id,
        "operation_code": ev.operation_code,
        "before": ev.before,
        "after": ev.after,
    }


def record(
    db: Session,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    operation_code: str | None = None,
) -> AuditEvent:
    ctx = get_context()
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _AUDIT_LOCK_KEY})
    prev = db.execute(
        select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)
    ).scalar_one_or_none()
    prev_hash = prev or GENESIS_HASH
    occurred_at = db.execute(text("SELECT clock_timestamp()")).scalar_one()
    ev = AuditEvent(
        occurred_at=occurred_at,
        actor_user_id=actor.id if actor else None,
        actor_roles=sorted(r.code for r in actor.roles) if actor else [],
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        operation_code=operation_code,
        before=json.loads(_canonical(_scrub(before))) if before is not None else None,
        after=json.loads(_canonical(_scrub(after))) if after is not None else None,
        ip=ctx.ip,
        user_agent=(ctx.user_agent or "")[:255] or None,
        request_id=ctx.request_id,
        prev_hash=prev_hash,
        hash="",
    )
    ev.hash = compute_hash(prev_hash, _payload(ev))
    db.add(ev)
    db.flush()
    from app.operations.news import NEWS_ACTIONS, news

    if action in NEWS_ACTIONS:
        news(db, action, entity_id, ev.after, actor)
    return ev


def verify_chain(db: Session) -> tuple[bool, int | None]:
    """Return (ok, first_broken_event_id)."""
    prev_hash = GENESIS_HASH
    for ev in db.execute(select(AuditEvent).order_by(AuditEvent.id)).scalars():
        if ev.prev_hash != prev_hash or ev.hash != compute_hash(prev_hash, _payload(ev)):
            return False, ev.id
        prev_hash = ev.hash
    return True, None
