"""Notifications: who needs to know what happened on the work point, even from far away.

Every event worth knowing goes into each recipient's inbox (always visible in the app) and,
when the person allowed it on a phone, out as a Web Push message. Pushes are sent by the
worker a few seconds later, outside the request that caused them.

The VAPID key pair (identifies this server to the push services) is made on first use and
kept in the database of the server, never in the repository.
"""

import base64
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError
from app.models import Notification, NotificationPref, OrgSetting, PushSubscription, User
from app.models.notify import NOTIFY_CATEGORIES
from app.rbac.deps import Principal, get_active_principal
from app.rbac.service import users_with_permission

log = logging.getLogger("ccc.notify")
router = APIRouter(prefix="/notifications", tags=["notifications"])

# who hears about each kind of event, by permission
AUDIENCE = {
    "incident": ("incident.read",),
    "gate": ("site.read",),
    "reception": ("site.read",),
    "transport": ("site.read",),
    "stock": ("site.read",),
}


# ---------------------------------------------------------------- producing


def _wants(db: Session, user_id: uuid.UUID, category: str) -> bool:
    pref = db.get(NotificationPref, user_id)
    return pref is None or bool(pref.categories.get(category, True))


def notify(
    db: Session,
    category: str,
    title: str,
    body: str | None = None,
    url: str | None = None,
    actor: User | None = None,
    extra_users: tuple[uuid.UUID, ...] = (),
) -> int:
    """Adds the news to every recipient's inbox (not to the person who did it)."""
    recipients: set[uuid.UUID] = set(extra_users)
    for perm in AUDIENCE[category]:
        recipients |= users_with_permission(db, perm)
    if actor is not None:
        recipients.discard(actor.id)
    n = 0
    for uid in recipients:
        if not _wants(db, uid, category):
            continue
        db.add(
            Notification(
                user_id=uid,
                category=category,
                title=title[:200],
                body=(body or None) and body[:1000],
                url=url,
                push_state="pending",
            )
        )
        n += 1
    db.flush()
    return n


# ---------------------------------------------------------------- VAPID keys


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def vapid_keys(db: Session) -> dict[str, str]:
    row = db.get(OrgSetting, "vapid")
    if row is not None:
        return dict(row.value)
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    value = {"private_pem": private_pem, "public_key": _b64(public)}
    db.add(OrgSetting(key="vapid", value=value))
    db.flush()
    return value


# ---------------------------------------------------------------- sending (worker)


def _send_one(sub: PushSubscription, payload: dict[str, Any], keys: dict[str, str]) -> int:
    """Returns the HTTP status of the push service (201 = delivered to it)."""
    from py_vapid import Vapid01
    from pywebpush import WebPushException, webpush

    vapid = Vapid01.from_pem(keys["private_pem"].encode())
    try:
        resp = webpush(
            subscription_info={
                "endpoint": sub.endpoint,
                "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
            },
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=vapid,
            vapid_claims={"sub": get_settings().push_subject},
            ttl=12 * 3600,
            timeout=10,
        )
        return int(getattr(resp, "status_code", 201))
    except WebPushException as e:
        return int(e.response.status_code) if e.response is not None else 0
    except Exception:  # network trouble: try again on the next round
        log.exception("push failed")
        return 0


def send_pending(db: Session, limit: int = 200) -> int:
    """Sends waiting notifications to the subscribed phones. Returns how many were pushed."""
    pending = list(
        db.execute(
            select(Notification)
            .where(Notification.push_state == "pending")
            .order_by(Notification.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).scalars()
    )
    if not pending:
        return 0
    old = datetime.now(UTC) - timedelta(hours=12)
    keys = vapid_keys(db) if get_settings().push_enabled else None
    sent = 0
    for n in pending:
        subs = list(
            db.execute(
                select(PushSubscription).where(PushSubscription.user_id == n.user_id)
            ).scalars()
        )
        if not subs or keys is None or (n.created_at and n.created_at < old):
            n.push_state = "none"
            continue
        payload = {
            "title": n.title,
            "body": n.body or "",
            "url": n.url or "/notificari",
            "tag": f"n{n.id}",
        }
        ok = False
        for sub in subs:
            status = _send_one(sub, payload, keys)
            if 200 <= status < 300:
                ok = True
                sub.last_ok_at, sub.failures = datetime.now(UTC), 0
            elif status in (404, 410):  # the phone unsubscribed or the app was removed
                db.delete(sub)
            else:
                sub.failures += 1
        n.push_state = "sent" if ok else "failed"
        sent += int(ok)
    db.flush()
    return sent


# ---------------------------------------------------------------- API


class NotificationOut(BaseModel):
    id: int
    category: str
    title: str
    body: str | None
    url: str | None
    created_at: datetime
    read: bool


class Inbox(BaseModel):
    unread: int
    items: list[NotificationOut]


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000, pattern=r"^https://")
    keys: dict[str, str]


class PushInfo(BaseModel):
    enabled: bool
    public_key: str | None
    subscriptions: int


class Prefs(BaseModel):
    categories: dict[str, bool]


@router.get("", response_model=Inbox)
def inbox(
    limit: int = Query(default=50, ge=1, le=200),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    rows = db.execute(
        select(Notification)
        .where(Notification.user_id == p.user.id)
        .order_by(Notification.id.desc())
        .limit(limit)
    ).scalars()
    unread = db.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == p.user.id, Notification.read_at.is_(None))
    ).scalar_one()
    return Inbox(
        unread=unread,
        items=[
            NotificationOut(
                id=n.id,
                category=n.category,
                title=n.title,
                body=n.body,
                url=n.url,
                created_at=n.created_at,
                read=n.read_at is not None,
            )
            for n in rows
        ],
    )


@router.get("/unread")
def unread_count(
    p: Principal = Depends(get_active_principal), db: Session = USE_DB
) -> dict[str, int]:
    n = db.execute(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == p.user.id, Notification.read_at.is_(None))
    ).scalar_one()
    return {"unread": n}


@router.post("/read-all")
def read_all(p: Principal = Depends(get_active_principal), db: Session = USE_DB) -> dict[str, int]:
    res = db.execute(
        update(Notification)
        .where(Notification.user_id == p.user.id, Notification.read_at.is_(None))
        .values(read_at=func.now())
    )
    return {"marked": int(getattr(res, "rowcount", 0) or 0)}


@router.post("/{notification_id}/read")
def read_one(
    notification_id: int, p: Principal = Depends(get_active_principal), db: Session = USE_DB
) -> dict[str, bool]:
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != p.user.id:
        raise AppError(404, "not_found", "Unknown notification")
    if n.read_at is None:
        n.read_at = datetime.now(UTC)
    return {"ok": True}


@router.get("/push", response_model=PushInfo)
def push_info(p: Principal = Depends(get_active_principal), db: Session = USE_DB):
    enabled = get_settings().push_enabled
    subs = db.execute(
        select(func.count())
        .select_from(PushSubscription)
        .where(PushSubscription.user_id == p.user.id)
    ).scalar_one()
    return PushInfo(
        enabled=enabled,
        public_key=vapid_keys(db)["public_key"] if enabled else None,
        subscriptions=subs,
    )


@router.post("/push", response_model=PushInfo, status_code=201)
def subscribe(
    body: SubscriptionIn, p: Principal = Depends(get_active_principal), db: Session = USE_DB
):
    p256dh, auth = body.keys.get("p256dh"), body.keys.get("auth")
    if not p256dh or not auth or len(p256dh) > 200 or len(auth) > 100:
        raise AppError(422, "invalid_subscription", "The phone sent an incomplete subscription")
    sub = db.execute(
        select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
    ).scalar_one_or_none()
    if sub is None:
        sub = PushSubscription(
            endpoint=body.endpoint, user_id=p.user.id, p256dh=p256dh, auth=auth, failures=0
        )
        db.add(sub)
    else:  # the same phone, maybe another person signed in now
        sub.user_id, sub.p256dh, sub.auth, sub.failures = p.user.id, p256dh, auth, 0
    from app.core.context import get_context

    sub.user_agent = (get_context().user_agent or "")[:255] or None
    db.flush()
    return push_info(p, db)


@router.delete("/push", response_model=PushInfo)
def unsubscribe(
    endpoint: str = Query(min_length=10, max_length=2000),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    sub = db.execute(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint, PushSubscription.user_id == p.user.id
        )
    ).scalar_one_or_none()
    if sub is not None:
        db.delete(sub)
        db.flush()
    return push_info(p, db)


@router.post("/test", status_code=201)
def test_push(
    p: Principal = Depends(get_active_principal), db: Session = USE_DB
) -> dict[str, bool]:
    db.add(
        Notification(
            user_id=p.user.id,
            category="stock",
            title="🔔 Notificare de probă",
            body="Dacă vezi asta pe telefon, notificările merg.",
            url="/notificari",
            push_state="pending",
        )
    )
    return {"ok": True}


@router.get("/prefs", response_model=Prefs)
def get_prefs(p: Principal = Depends(get_active_principal), db: Session = USE_DB):
    pref = db.get(NotificationPref, p.user.id)
    saved = pref.categories if pref else {}
    return Prefs(categories={c: bool(saved.get(c, True)) for c in NOTIFY_CATEGORIES})


@router.put("/prefs", response_model=Prefs)
def put_prefs(body: Prefs, p: Principal = Depends(get_active_principal), db: Session = USE_DB):
    cats = {c: bool(body.categories.get(c, True)) for c in NOTIFY_CATEGORIES}
    pref = db.get(NotificationPref, p.user.id)
    if pref is None:
        db.add(NotificationPref(user_id=p.user.id, categories=cats))
    else:
        pref.categories = cats
    db.flush()
    return Prefs(categories=cats)
