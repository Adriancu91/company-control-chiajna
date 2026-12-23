"""Quick search across the work point: plate, code, lot, sheet, visitor, partner.

A plate brings its whole history: gate entries and exits, receptions and transports,
newest first. Each source is shown only to people who may read it.
"""

from datetime import UTC, date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.db import USE_DB
from app.models import (
    Incident,
    Partner,
    PropertyRemovalRequest,
    Reception,
    StockContainer,
    StockLot,
    Transport,
    Vehicle,
    Visit,
    Visitor,
)
from app.operations.transports import _visibility_filter
from app.rbac.deps import Principal, get_active_principal

router = APIRouter(tags=["search"])
PER_KIND = 12


class Hit(BaseModel):
    kind: str
    id: str
    code: str
    title: str
    detail: str | None = None
    status: str | None = None
    at: datetime | None = None
    end_at: datetime | None = None


class SearchOut(BaseModel):
    q: str
    plate: bool
    hits: list[Hit]


def _norm(col: Any) -> Any:
    """Letters and digits only, upper case: "B 01 TST" and "b-01-tst" match."""
    return func.regexp_replace(func.upper(col), "[^A-Z0-9]", "", "g")


def _any(p: Principal, *perms: str) -> bool:
    return bool(p.permissions & set(perms))


def _day(d: date) -> datetime:
    return datetime.combine(d, time(12), tzinfo=UTC)


@router.get("/search", response_model=SearchOut)
def search(
    q: str = Query(min_length=2, max_length=64),
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    text = q.strip()
    key = "".join(ch for ch in text.upper() if ch.isalnum())
    like = f"%{text.lower()}%"
    nlike = f"%{key}%" if key else "%__none__%"
    # a plate: letters and digits, at least one of each, 4–10 characters
    plate = 4 <= len(key) <= 10 and any(c.isdigit() for c in key) and any(c.isalpha() for c in key)
    hits: list[Hit] = []

    if _any(p, "visitor.read"):
        q_visit = (
            select(Visit, Visitor)
            .outerjoin(Visitor, Visitor.id == Visit.visitor_id)
            .where(
                or_(
                    _norm(Visit.vehicle_registration).like(nlike),
                    func.lower(Visit.code).like(like),
                    func.lower(Visitor.full_name).like(like),
                    func.lower(Visitor.company).like(like),
                )
            )
            .order_by(Visit.entry_at.desc())
            .limit(PER_KIND * 2)
        )
        for v, person in db.execute(q_visit):
            who = person.full_name if person else None
            hits.append(
                Hit(
                    kind="visit",
                    id=str(v.id),
                    code=v.code,
                    title=" · ".join(x for x in (v.vehicle_registration, who) if x) or v.code,
                    detail=" · ".join(
                        x for x in (v.kind, person.company if person else None, v.purpose) if x
                    ),
                    status="inside" if v.exit_at is None else "left",
                    at=v.entry_at,
                    end_at=v.exit_at,
                )
            )

    if _any(p, "reception.manage", "stock.read", "site.read"):
        q_rec = (
            select(Reception, Partner.name)
            .join(Partner, Partner.id == Reception.partner_id)
            .where(
                or_(
                    func.lower(Reception.code).like(like),
                    _norm(Reception.vehicle_plate).like(nlike),
                    func.lower(Reception.driver_name).like(like),
                    func.lower(Reception.ticket_number).like(like),
                    func.lower(Partner.name).like(like),
                )
            )
            .order_by(Reception.day.desc(), Reception.code.desc())
            .limit(PER_KIND)
        )
        for rec, partner in db.execute(q_rec):
            hits.append(
                Hit(
                    kind="reception",
                    id=str(rec.id),
                    code=rec.code,
                    title=" · ".join(x for x in (partner, rec.vehicle_plate) if x),
                    detail=rec.driver_name,
                    status=rec.status,
                    at=_day(rec.day),
                )
            )

    if _any(p, "transport.read"):
        truck, trailer = aliased(Vehicle), aliased(Vehicle)
        q_tr = (
            select(Transport, Partner.name, truck.registration, trailer.registration)
            .outerjoin(Partner, Partner.id == Transport.partner_id)
            .outerjoin(truck, truck.id == Transport.truck_vehicle_id)
            .outerjoin(trailer, trailer.id == Transport.trailer_vehicle_id)
            .where(
                or_(
                    func.lower(Transport.code).like(like),
                    func.lower(Partner.name).like(like),
                    _norm(truck.registration).like(nlike),
                    _norm(trailer.registration).like(nlike),
                )
            )
            .order_by(Transport.scheduled_at.desc())
            .limit(PER_KIND)
        )
        vis = _visibility_filter(p)
        if vis is not None:
            q_tr = q_tr.where(vis)
        for t, partner, tr, tl in db.execute(q_tr).unique():
            hits.append(
                Hit(
                    kind="transport",
                    id=str(t.id),
                    code=t.code,
                    title=" · ".join(x for x in (partner, tr, tl) if x) or t.code,
                    status=t.status,
                    at=t.scheduled_at,
                )
            )

    if _any(p, "stock.read", "stock.manage", "site.read"):
        q_lot = (
            select(StockLot, StockContainer.code)
            .outerjoin(StockContainer, StockContainer.id == StockLot.container_id)
            .where(
                or_(
                    func.lower(StockLot.code).like(like), func.lower(StockContainer.code).like(like)
                )
            )
            .order_by(StockLot.created_at.desc())
            .limit(PER_KIND)
        )
        for lot, container in db.execute(q_lot).unique():
            hits.append(
                Hit(
                    kind="lot",
                    id=str(lot.id),
                    code=lot.code,
                    title=f"{lot.category.name_ro} · {lot.kg} kg",
                    detail=container,
                    status=lot.status,
                    at=lot.created_at,
                )
            )

    if _any(p, "incident.read"):
        q_inc = (
            select(Incident)
            .where(
                or_(
                    func.lower(Incident.code).like(like),
                    func.lower(Incident.description).like(like),
                )
            )
            .order_by(Incident.created_at.desc())
            .limit(PER_KIND)
        )
        for i in db.execute(q_inc).scalars():
            hits.append(
                Hit(
                    kind="incident",
                    id=str(i.id),
                    code=i.code,
                    title=i.description[:120],
                    detail=i.category,
                    status=i.status,
                    at=i.created_at,
                )
            )

    if _any(p, "removal.read", "removal.approve", "removal.gate_check"):
        q_rem = (
            select(PropertyRemovalRequest)
            .where(
                or_(
                    func.lower(PropertyRemovalRequest.code).like(like),
                    func.lower(PropertyRemovalRequest.reason).like(like),
                )
            )
            .order_by(PropertyRemovalRequest.created_at.desc())
            .limit(PER_KIND)
        )
        for rm in db.execute(q_rem).scalars():
            hits.append(
                Hit(
                    kind="removal",
                    id=str(rm.id),
                    code=rm.code,
                    title=rm.reason[:120],
                    detail=rm.destination,
                    status=rm.status,
                    at=rm.created_at,
                )
            )

    if _any(p, "nomenclature.manage", "transport.create", "reception.manage"):
        q_part = (
            select(Partner)
            .where(or_(func.lower(Partner.name).like(like), func.lower(Partner.tax_id).like(like)))
            .order_by(Partner.name)
            .limit(PER_KIND)
        )
        for pt in db.execute(q_part).unique().scalars():
            hits.append(
                Hit(
                    kind="partner",
                    id=str(pt.id),
                    code=pt.tax_id or "",
                    title=pt.name,
                    detail=" · ".join(y for y in (pt.city, pt.country) if y),
                    status=pt.type,
                )
            )

    far = datetime(1970, 1, 1, tzinfo=UTC)
    hits.sort(key=lambda h: h.at or far, reverse=True)
    return SearchOut(q=text, plate=plate, hits=hits)
