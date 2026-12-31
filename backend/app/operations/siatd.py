"""SIATD: the national waste traceability system run by the Environmental Fund (AFM).

For WEEE, batteries, packaging and tyres every receipt has to be confirmed in SIATD within a
deadline (Order 701/2024: 15 days for WEEE and batteries, 5 for packaging and tyres; fines for
being late). The flow is read from the waste code (European List of Waste) of the reception
lines, so nothing extra has to be typed at reception. The site then sees, for every finalized
reception, how many days are left, and records the SIATD transaction code when done.
Deadlines are counted in calendar days from the reception day (the stricter reading).
"""

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, not_found
from app.models import CargoCategory, Partner, Reception, ReceptionLine
from app.rbac.deps import Principal, require

router = APIRouter(tags=["siatd"])

DAYS = {"weee": 15, "batteries": 15, "packaging": 5, "tyres": 5}
WARN_DAYS = 3  # the reminder goes out when this many days (or fewer) are left


def flow_of(waste_code: str | None) -> str | None:
    """Maps a European List of Waste code (e.g. "16 02 14", "160214*") to a SIATD flow."""
    if not waste_code:
        return None
    c = "".join(ch for ch in waste_code if ch.isdigit())
    if len(c) < 6:
        return None
    if c.startswith("1602") or c in ("200121", "200123", "200135", "200136"):
        return "weee"
    if c.startswith("1606") or c in ("200133", "200134"):
        return "batteries"
    if c.startswith("1501"):
        return "packaging"
    if c == "160103":
        return "tyres"
    return None


class SiatdInfo(BaseModel):
    flow: str
    days: int
    due: date
    days_left: int
    code: str | None
    confirmed_at: datetime | None


class SiatdPending(BaseModel):
    reception_id: uuid.UUID
    reception_code: str
    partner: str
    day: date
    flow: str
    due: date
    days_left: int


class SiatdConfirm(BaseModel):
    code: str = Field(min_length=3, max_length=40)


def reception_flow(db: Session, r: Reception) -> str | None:
    """The strictest flow among the lines (shortest deadline wins)."""
    codes = db.execute(
        select(CargoCategory.waste_code)
        .join(ReceptionLine, ReceptionLine.category_id == CargoCategory.id)
        .where(ReceptionLine.reception_id == r.id)
    ).scalars()
    flows = {f for f in (flow_of(c) for c in codes) if f}
    if not flows:
        return None
    return min(flows, key=lambda f: DAYS[f])


def siatd_info(db: Session, r: Reception, today: date) -> SiatdInfo | None:
    if r.status != "finalized" or r.direction != "in":
        return None
    flow = reception_flow(db, r)
    if flow is None:
        return None
    due = r.day + timedelta(days=DAYS[flow])
    return SiatdInfo(
        flow=flow,
        days=DAYS[flow],
        due=due,
        days_left=(due - today).days,
        code=r.siatd_code,
        confirmed_at=r.siatd_confirmed_at,
    )


def pending(db: Session, today: date) -> list[SiatdPending]:
    """Finalized receptions of a SIATD flow that are not confirmed yet, most urgent first."""
    out: list[SiatdPending] = []
    since = today - timedelta(days=120)
    for r in db.execute(
        select(Reception).where(
            Reception.status == "finalized",
            Reception.direction == "in",
            Reception.siatd_confirmed_at.is_(None),
            Reception.day >= since,
        )
    ).scalars():
        info = siatd_info(db, r, today)
        if info is None:
            continue
        partner = db.get(Partner, r.partner_id)
        out.append(
            SiatdPending(
                reception_id=r.id,
                reception_code=r.code,
                partner=partner.name if partner else "?",
                day=r.day,
                flow=info.flow,
                due=info.due,
                days_left=info.days_left,
            )
        )
    out.sort(key=lambda x: x.due)
    return out


@router.get("/siatd/pending", response_model=list[SiatdPending])
def list_pending(p: Principal = Depends(require("reception.manage")), db: Session = USE_DB):
    from app.operations.stock import local_today

    return pending(db, local_today())


@router.post("/receptions/{reception_id}/siatd", status_code=204)
def confirm(
    reception_id: uuid.UUID,
    body: SiatdConfirm,
    p: Principal = Depends(require("reception.manage")),
    db: Session = USE_DB,
) -> None:
    r = db.execute(
        select(Reception).where(Reception.id == reception_id).with_for_update()
    ).scalar_one_or_none()
    if r is None:
        raise not_found("reception")
    if r.status != "finalized":
        raise AppError(409, "invalid_status", "Only a finalized sheet is confirmed in SIATD")
    r.siatd_code = body.code.strip()
    r.siatd_confirmed_at = datetime.now(UTC)
    r.siatd_confirmed_by = p.user.id
    db.flush()
    record(
        db,
        actor=p.user,
        action="reception.siatd_confirmed",
        entity_type="reception",
        entity_id=str(r.id),
        operation_code=r.code,
        after={"siatd_code": r.siatd_code},
    )


def warn_due(db: Session, today: date) -> int:
    """Worker job: one reminder per reception when the deadline is close or passed."""
    from app.operations.notifications import notify

    n = 0
    for item in pending(db, today):
        if item.days_left > WARN_DAYS:
            continue
        r = db.get(Reception, item.reception_id)
        if r is None or r.siatd_warned_at is not None:
            continue
        r.siatd_warned_at = datetime.now(UTC)
        if item.days_left < 0:
            title = f"SIATD întârziat: {item.reception_code} ({-item.days_left} zile)"
        else:
            title = f"SIATD: confirmă {item.reception_code} în {item.days_left} zile"
        from app.rbac.service import users_with_permission

        notify(
            db,
            "reception",
            title,
            item.partner,
            f"/receptii/{item.reception_id}",
            extra_users=tuple(users_with_permission(db, "reception.manage")),
        )
        n += 1
    return n
