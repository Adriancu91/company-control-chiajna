"""Gradual rollout: an administrator switches whole parts of the app on, one at a time.

A part that is off does not exist for anyone but administrators: its permissions are taken
out of everyone's effective permissions, so its screens, buttons, notifications and API calls
disappear together. Nothing is deleted; switching it on again brings everything back.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.models import OrgSetting
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["settings"])

KEY = "features"
AREAS: dict[str, tuple[str, ...]] = {
    "gate": (
        "visitor.register",
        "visitor.read",
        "visitor.authorize",
        "visitor.read_id",
        "removal.request",
        "removal.approve",
        "removal.gate_check",
        "removal.read",
        "shift.read",
        "shift.manage",
        "shift.start_end",
        "security_log.write",
    ),
    "reception": ("reception.manage",),
    "treatment": ("treatment.operate",),
    "stock": ("stock.read", "stock.manage"),
    "transport": (
        "transport.read",
        "transport.create",
        "transport.edit",
        "transport.assign",
        "transport.cancel",
        "transport.submit",
        "transport.gate_exit",
        "seal.register",
        "seal.photo",
        "seal.verify_origin",
        "cargo.read",
        "cargo.edit",
        "cargo.weigh",
        "cargo.submit",
        "cargo.approve",
        "delivery.announce",
        "delivery.verify",
        "delivery.confirm",
        "departure.approve",
        "documentation.approve",
    ),
    "price": ("price.read", "price.propose", "price.approve", "price.read_value"),
    "incident": ("incident.report", "incident.read", "incident.investigate"),
}


class Features(BaseModel):
    """True = the part is in use. Everything is on until an administrator switches it off."""

    gate: bool = True
    reception: bool = True
    treatment: bool = True
    stock: bool = True
    transport: bool = True
    price: bool = True
    incident: bool = True
    # Adrian 28.12: people do the work anyway, so nothing waits for someone else's OK.
    # Off = every step applies at once and the audit shows who did what; on = the old
    # four-eyes approvals (documents, prices, departure, property removal).
    approvals: bool = False


def approvals_required(db: Session) -> bool:
    return features(db).approvals


def features(db: Session | None) -> Features:
    if db is None:
        return Features()
    row = db.get(OrgSetting, KEY)
    return Features(**(row.value if row else {}))


def disabled_permissions(db: Session | None) -> set[str]:
    f = features(db).model_dump()
    out: set[str] = set()
    for area, on in f.items():
        if area in AREAS and not on:
            out.update(AREAS[area])
    return out


@router.get("/settings/features", response_model=Features)
def get_features(p: Principal = Depends(get_active_principal), db: Session = USE_DB):
    return features(db)


@router.put("/settings/features", response_model=Features)
def put_features(
    body: Features, p: Principal = Depends(require("settings.manage")), db: Session = USE_DB
):
    before = features(db).model_dump()
    row = db.get(OrgSetting, KEY)
    data = body.model_dump()
    if row is None:
        db.add(OrgSetting(key=KEY, value=data, updated_by=p.user.id))
    else:
        row.value, row.updated_by = data, p.user.id
    db.flush()
    record(
        db,
        actor=p.user,
        action="settings.features_updated",
        entity_type="settings",
        entity_id=KEY,
        before=before,
        after=data,
    )
    return body
