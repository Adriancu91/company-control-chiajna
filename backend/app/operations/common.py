"""Helpers shared by the operational modules (codes, online-only guard, idempotency)."""

import hashlib
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.models import CodeCounter, IdempotencyKey, User

QUEUED_HEADER = "x-ccc-queued"


def local_tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone_display)


def next_code(db: Session, prefix: str, when: datetime | None = None) -> str:
    """TR-2027-0001: yearly counter per prefix, allocated atomically."""
    year = (when or datetime.now(UTC)).astimezone(local_tz()).year
    stmt = (
        insert(CodeCounter)
        .values(prefix=prefix, year=year, last=1)
        .on_conflict_do_update(
            index_elements=[CodeCounter.prefix, CodeCounter.year],
            set_={"last": CodeCounter.last + 1},
        )
        .returning(CodeCounter.last)
    )
    n = db.execute(stmt).scalar_one()
    return f"{prefix}-{year}-{n:04d}"


def ensure_online(request: Request) -> None:
    """Approvals, gate exit and destination verification are never replayed from the
    offline queue: the PWA marks queued requests and the server refuses them."""
    if request.headers.get(QUEUED_HEADER):
        raise AppError(409, "online_required", "This action requires a live connection")


def normalize_registration(value: str) -> str:
    return "".join(ch for ch in value.upper() if ch.isalnum())


def idempotent(
    request: Request,
    db: Session,
    user: User,
    body: Any,
    action: Callable[[], Any],
    status_code: int = 200,
) -> Any:
    """Run `action` once per Idempotency-Key; replays get the stored response."""
    key = (request.headers.get("idempotency-key") or "").strip()
    if not key:
        return action()
    if len(key) > 64:
        raise AppError(400, "invalid_idempotency_key", "Idempotency-Key too long")
    req_hash = hashlib.sha256(
        json.dumps(jsonable_encoder(body), sort_keys=True, default=str).encode()
    ).hexdigest()
    prev = db.execute(
        select(IdempotencyKey).where(IdempotencyKey.user_id == user.id, IdempotencyKey.key == key)
    ).scalar_one_or_none()
    if prev is not None:
        if prev.request_hash != req_hash:
            raise AppError(409, "idempotency_key_reused", "Key already used for another request")
        return JSONResponse(prev.response_body, status_code=prev.response_status)
    result = action()
    db.add(
        IdempotencyKey(
            user_id=user.id,
            key=key,
            request_hash=req_hash,
            response_status=status_code,
            response_body=jsonable_encoder(result),
        )
    )
    db.flush()
    return result


def uid(value: object) -> str | None:
    return str(value) if isinstance(value, uuid.UUID) else (str(value) if value else None)
