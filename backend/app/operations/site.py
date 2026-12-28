"""Phase 5A: "now on site", the day journal, alerts and the daily close.

The daily close freezes a summary of the day. It is refused while a treatment operation of
that day (or earlier) is still open or a reception sheet of that day is still a draft.
After the close, nothing can be recorded on that day any more (receptions and treatment
check `ensure_day_open`); corrections are made on the current day.
"""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import false, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError
from app.models import (
    AuditEvent,
    CargoCategory,
    CommercialPrice,
    Incident,
    Partner,
    PriceVersion,
    Reception,
    ReceptionLine,
    SecurityPost,
    SecurityShift,
    SiteDayClose,
    StockLot,
    Transport,
    TransportStatusHistory,
    TreatmentInput,
    TreatmentOp,
    TreatmentOutput,
    TreatmentSession,
    User,
    Visit,
    Visitor,
)
from app.models.site import LOT_ON_SITE
from app.operations.common import local_tz
from app.operations.schemas import Ref
from app.operations.site_schemas import (
    Alert,
    DayCloseIn,
    DayStatus,
    JournalEntry,
    LiveEntry,
    LiveToday,
    NowIncident,
    NowOp,
    NowShift,
    NowTransport,
    NowVisit,
    SiteLive,
    SiteNow,
)
from app.operations.stock import local_today, user_ref, zones_out
from app.rbac.deps import Principal, require

router = APIRouter(tags=["site"])
ZERO = Decimal("0.00")
OPEN_INCIDENT = ("open", "under_investigation", "awaiting_approval")
LOADING = (
    "pending_documentation",
    "pending_price_approval",
    "pending_seal_verification",
    "pending_departure_approval",
    "approved_for_departure",
)
ALERT_HORIZON_DAYS = 60
OLD_LOT_DAYS = 30


def day_bounds(day: date) -> tuple[datetime, datetime]:
    tz = local_tz()
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def _now_shift(db: Session, now: datetime) -> NowShift | None:
    sh = (
        db.execute(
            select(SecurityShift)
            .where(SecurityShift.status == "active")
            .order_by(SecurityShift.actual_start.desc())
        )
        .scalars()
        .first()
    )
    if sh is None:
        return None
    post = db.get(SecurityPost, sh.post_id)
    guard = db.get(User, sh.actual_user_id or sh.planned_user_id)
    return NowShift(
        id=sh.id,
        post=post.name if post else "?",
        guard=guard.full_name if guard else "?",
        since=sh.actual_start,
        until=sh.planned_end,
    )


def _op_kg(db: Session, op: TreatmentOp) -> tuple[Decimal, Decimal]:
    in_kg = db.execute(
        select(func.coalesce(func.sum(TreatmentInput.kg), 0)).where(TreatmentInput.op_id == op.id)
    ).scalar_one()
    out_kg = db.execute(
        select(func.coalesce(func.sum(TreatmentOutput.kg), 0)).where(TreatmentOutput.op_id == op.id)
    ).scalar_one()
    return Decimal(in_kg), Decimal(out_kg)


@router.get("/site/now", response_model=SiteNow)
def site_now(p: Principal = Depends(require("site.read")), db: Session = USE_DB):
    now = datetime.now(UTC)
    today = local_today(now)
    start, end = day_bounds(today)
    visits = []
    for v in db.execute(
        select(Visit).where(Visit.exit_at.is_(None)).order_by(Visit.entry_at)
    ).scalars():
        who = db.get(Visitor, v.visitor_id) if v.visitor_id else None
        emp = db.get(User, v.employee_user_id) if v.employee_user_id else None
        visits.append(
            NowVisit(
                id=v.id,
                code=v.code,
                name=who.full_name if who else emp.full_name if emp else "?",
                company=who.company if who else None,
                entry_at=v.entry_at,
                authorization=v.authorization_status,
            )
        )
    transports = []
    for t in db.execute(
        select(Transport)
        .where(
            (
                (Transport.direction == "outgoing")
                & Transport.status.in_(LOADING)
                & (Transport.scheduled_at >= start)
                & (Transport.scheduled_at < end)
            )
            | (
                (Transport.direction == "incoming")
                & Transport.status.in_(("arrived", "reception_verification"))
            )
        )
        .order_by(Transport.scheduled_at)
    ).scalars():
        transports.append(
            NowTransport(
                id=t.id,
                code=t.code,
                status=t.status,
                direction=t.direction,
                plate=t.truck.registration if t.truck else None,
            )
        )
    incidents = (
        [
            NowIncident(
                id=i.id, code=i.code, category=i.category, severity=i.severity, status=i.status
            )
            for i in db.execute(
                select(Incident)
                .where(Incident.status.in_(OPEN_INCIDENT))
                .order_by(Incident.created_at.desc())
            ).scalars()
        ]
        if p.has("incident.read")
        else []
    )
    ops = []
    for op in db.execute(
        select(TreatmentOp).where(TreatmentOp.status == "open").order_by(TreatmentOp.created_at)
    ).scalars():
        in_kg, out_kg = _op_kg(db, op)
        ops.append(NowOp(id=op.id, code=op.code, kind=op.kind, in_kg=in_kg, out_kg=out_kg))
    zones = zones_out(db)
    # usable stock; a lot blocked or started in treatment is out of stock until it is done
    stock_kg = db.execute(
        select(func.coalesce(func.sum(StockLot.kg), 0)).where(
            StockLot.status.in_(("available", "reserved"))
        )
    ).scalar_one()
    blocked = db.execute(
        select(func.count(StockLot.id)).where(StockLot.status.in_(("blocked", "in_treatment")))
    ).scalar_one()
    drafts = [
        Ref(id=r.id, name=r.code)
        for r in db.execute(
            select(Reception).where(Reception.status == "draft").order_by(Reception.created_at)
        ).scalars()
    ]
    return SiteNow(
        at=now,
        today=today,
        day_closed=db.execute(select(SiteDayClose.id).where(SiteDayClose.day == today)).first()
        is not None,
        visitors=visits,
        transports=transports,
        shift=_now_shift(db, now),
        incidents=incidents,
        zones=zones,
        stock_kg=stock_kg,
        blocked_lots=blocked,
        open_ops=ops,
        draft_receptions=drafts,
        alerts=len(build_alerts(db, p, today)),
    )


# ---------------------------------------------------------------- journal

JOURNAL_KINDS = {
    "visit": "gate",
    "vehicle_exception": "gate",
    "removal": "gate",
    "shift": "security",
    "security_log": "security",
    "transport": "transport",
    "seal": "transport",
    "cargo": "transport",
    "delivery": "transport",
    "reception": "reception",
    "lot": "stock",
    "container": "stock",
    "zone": "stock",
    "treatment": "treatment",
    "incident": "incident",
    "day": "day",
}


@router.get("/site/journal", response_model=list[JournalEntry])
def journal(
    day: date | None = None,
    kind: str | None = Query(
        default=None, pattern="^(gate|security|transport|reception|stock|treatment|incident|day)$"
    ),
    p: Principal = Depends(require("site.read")),
    db: Session = USE_DB,
):
    """The day in order, from the audit trail (no prices; people only by name)."""
    day = day or local_today()
    start, end = day_bounds(day)
    types = [t for t, k in JOURNAL_KINDS.items() if kind is None or k == kind]
    names: dict[uuid.UUID, str] = {}
    out = []
    for ev in db.execute(
        select(AuditEvent)
        .where(
            AuditEvent.occurred_at >= start,
            AuditEvent.occurred_at < end,
            AuditEvent.entity_type.in_(types),
        )
        .order_by(AuditEvent.occurred_at)
        .limit(1000)
    ).scalars():
        who = None
        if ev.actor_user_id:
            if ev.actor_user_id not in names:
                u = db.get(User, ev.actor_user_id)
                names[ev.actor_user_id] = u.full_name if u else "?"
            who = names[ev.actor_user_id]
        out.append(
            JournalEntry(
                at=ev.occurred_at,
                who=who,
                kind=JOURNAL_KINDS[ev.entity_type],
                action=ev.action,
                code=ev.operation_code,
                entity_type=ev.entity_type,
                entity_id=ev.entity_id,
                details=_safe_details(ev.after),
            )
        )
    return out


SAFE_KEYS = {
    "status",
    "kind",
    "kg",
    "lots",
    "lot",
    "reason",
    "category",
    "outputs",
    "in_kg",
    "lines_kg",
    "diff_kg",
    "items",
    "whole",
    "auto",
    "result",
    "zone_id",
}


def _safe_details(after: dict[str, Any] | None) -> dict[str, Any] | None:
    if not after:
        return None
    return {k: v for k, v in after.items() if k in SAFE_KEYS} or None


# ---------------------------------------------------------------- alerts


def build_alerts(db: Session, p: Principal, today: date) -> list[Alert]:
    alerts: list[Alert] = []
    horizon = today + timedelta(days=ALERT_HORIZON_DAYS)
    for op in db.execute(
        select(TreatmentOp, TreatmentSession.day)
        .join(TreatmentSession, TreatmentSession.id == TreatmentOp.session_id)
        .where(TreatmentOp.status == "open", TreatmentSession.day < today)
    ).all():
        alerts.append(
            Alert(
                kind="treatment_open_past",
                severity="high",
                title=op[0].code,
                code=op[0].code,
                entity_type="treatment",
                entity_id=str(op[0].id),
                due=op[1],
            )
        )
    for r in db.execute(
        select(Reception).where(Reception.status == "draft", Reception.day < today)
    ).scalars():
        alerts.append(
            Alert(
                kind="reception_draft_past",
                severity="high",
                title=r.code,
                code=r.code,
                entity_type="reception",
                entity_id=str(r.id),
                due=r.day,
            )
        )
    last_close = db.execute(select(func.max(SiteDayClose.day))).scalar_one()
    yesterday = today - timedelta(days=1)
    if last_close is not None and last_close < yesterday:
        alerts.append(
            Alert(
                kind="day_not_closed",
                severity="medium",
                title=str(last_close + timedelta(days=1)),
                due=last_close + timedelta(days=1),
            )
        )
    if p.has("incident.read"):
        n = db.execute(
            select(func.count(Incident.id)).where(Incident.status.in_(OPEN_INCIDENT))
        ).scalar_one()
        if n:
            alerts.append(
                Alert(kind="incidents_open", severity="high" if n > 2 else "medium", title=str(n))
            )
    for lot in db.execute(
        select(StockLot).where(StockLot.status == "blocked").order_by(StockLot.code)
    ).scalars():
        alerts.append(
            Alert(
                kind="lot_blocked",
                severity="medium",
                title=lot.code,
                code=lot.code,
                entity_type="lot",
                entity_id=str(lot.id),
            )
        )
    old = datetime.now(UTC) - timedelta(days=OLD_LOT_DAYS)
    n_old = db.execute(
        select(func.count(StockLot.id)).where(
            StockLot.status.in_(("available", "reserved")), StockLot.created_at < old
        )
    ).scalar_one()
    if n_old:
        alerts.append(Alert(kind="lots_old", severity="low", title=str(n_old)))
    for z in zones_out(db):
        if z.capacity_kg and z.kg > z.capacity_kg * Decimal("0.9"):
            alerts.append(
                Alert(
                    kind="zone_full",
                    severity="medium",
                    title=z.name,
                    entity_type="zone",
                    entity_id=str(z.id),
                )
            )
    if p.has("shift.read") or p.has("shift.manage"):
        from app.operations.shifts import compute_coverage

        now = datetime.now(UTC)
        cov = compute_coverage(db, now, now + timedelta(hours=48), now)
        for g in cov.gaps[:5]:
            alerts.append(
                Alert(
                    kind="shift_gap",
                    severity="high" if g.start < now + timedelta(hours=12) else "medium",
                    title=g.post.name,
                    due=g.start.astimezone(local_tz()).date(),
                )
            )
    if p.has("price.read"):
        warn_days = max(get_settings().price_expiry_warning_days, ALERT_HORIZON_DAYS)
        for cp in db.execute(select(CommercialPrice)).scalars():
            versions = list(
                db.execute(
                    select(PriceVersion).where(PriceVersion.commercial_price_id == cp.id)
                ).scalars()
            )
            for v in versions:
                if (
                    v.status != "approved"
                    or v.valid_to is None
                    or not (today <= v.valid_to <= today + timedelta(days=warn_days))
                ):
                    continue
                if any(w.status == "approved" and w.valid_from > v.valid_to for w in versions):
                    continue
                alerts.append(
                    Alert(
                        kind="price_expiring",
                        severity="medium" if (v.valid_to - today).days > 14 else "high",
                        title=_price_title(db, cp),
                        entity_type="price",
                        entity_id=str(cp.id),
                        due=v.valid_to,
                        days_left=(v.valid_to - today).days,
                    )
                )
    if p.has("reception.manage") or p.has("site.read"):
        from app.operations.siatd import WARN_DAYS, pending

        for sp in pending(db, today):
            if sp.days_left > WARN_DAYS + 4:
                continue
            alerts.append(
                Alert(
                    kind="siatd_due",
                    severity="high" if sp.days_left <= WARN_DAYS else "medium",
                    title=f"{sp.reception_code} · {sp.partner}",
                    code=sp.reception_code,
                    entity_type="reception",
                    entity_id=str(sp.reception_id),
                    due=sp.due,
                    days_left=sp.days_left,
                )
            )
    order = {"high": 0, "medium": 1, "low": 2}
    alerts.sort(key=lambda a: (order[a.severity], a.due or horizon))
    return alerts


def _price_title(db: Session, cp: CommercialPrice) -> str:
    partner = db.get(Partner, cp.partner_id)
    cat = db.get(CargoCategory, cp.category_id)
    return f"{partner.name if partner else '?'} · {cat.name_ro if cat else '?'}"


@router.get("/site/alerts", response_model=list[Alert])
def alerts(p: Principal = Depends(require("site.read")), db: Session = USE_DB):
    return build_alerts(db, p, local_today())


# ---------------------------------------------------------------- daily close


def day_blocking(db: Session, day: date) -> list[str]:
    b: list[str] = []
    open_ops = (
        db.execute(
            select(TreatmentOp.code)
            .join(TreatmentSession, TreatmentSession.id == TreatmentOp.session_id)
            .where(TreatmentOp.status == "open", TreatmentSession.day <= day)
        )
        .scalars()
        .all()
    )
    b += [f"treatment_open:{c}" for c in open_ops]
    drafts = (
        db.execute(select(Reception.code).where(Reception.status == "draft", Reception.day <= day))
        .scalars()
        .all()
    )
    b += [f"reception_draft:{c}" for c in drafts]
    if day > local_today():
        b.append("future_day")
    return b


def day_summary(db: Session, day: date) -> dict[str, Any]:
    start, end = day_bounds(day)
    recs = list(
        db.execute(
            select(Reception).where(
                Reception.day == day,
                Reception.status == "finalized",
                Reception.direction == "in",
            )
        ).scalars()
    )

    def lines_kg(direction: str) -> Any:
        return db.execute(
            select(func.coalesce(func.sum(ReceptionLine.kg), 0))
            .join(Reception, Reception.id == ReceptionLine.reception_id)
            .where(
                Reception.day == day,
                Reception.status == "finalized",
                Reception.direction == direction,
            )
        ).scalar_one()

    rec_kg = lines_kg("in")
    loads = db.execute(
        select(func.count(Reception.id)).where(
            Reception.day == day, Reception.status == "finalized", Reception.direction == "out"
        )
    ).scalar_one()
    ops = list(
        db.execute(
            select(TreatmentOp)
            .join(TreatmentSession, TreatmentSession.id == TreatmentOp.session_id)
            .where(TreatmentSession.day == day, TreatmentOp.status == "closed")
        ).scalars()
    )
    fractions: dict[str, Decimal] = {}
    in_total = ZERO
    for op in ops:
        in_kg, _ = _op_kg(db, op)
        in_total += in_kg
        for o in db.execute(
            select(TreatmentOutput).where(TreatmentOutput.op_id == op.id)
        ).scalars():
            fractions[o.category.name_ro] = fractions.get(o.category.name_ro, ZERO) + o.kg
    stock = {z.name: str(z.kg) for z in zones_out(db) if z.kg}
    visits = db.execute(
        select(func.count(Visit.id)).where(Visit.entry_at >= start, Visit.entry_at < end)
    ).scalar_one()
    incidents = db.execute(
        select(func.count(Incident.id)).where(
            Incident.created_at >= start, Incident.created_at < end
        )
    ).scalar_one()
    on_site = db.execute(
        select(func.coalesce(func.sum(StockLot.kg), 0)).where(StockLot.status.in_(LOT_ON_SITE))
    ).scalar_one()
    return {
        "receptions": len(recs),
        "received_kg": str(Decimal(rec_kg)),
        "loads": loads,
        "loaded_kg": str(Decimal(lines_kg("out"))),
        "treatment_ops": len(ops),
        "treated_kg": str(in_total),
        "fractions": {k: str(v) for k, v in sorted(fractions.items())},
        "stock_kg": str(Decimal(on_site)),
        "stock_by_zone": stock,
        "visits": visits,
        "incidents": incidents,
    }


def day_status(db: Session, day: date) -> DayStatus:
    c = db.execute(select(SiteDayClose).where(SiteDayClose.day == day)).scalar_one_or_none()
    if c is not None:
        return DayStatus(
            day=day,
            closed=True,
            closed_by=user_ref(db, c.closed_by),
            closed_at=c.closed_at,
            notes=c.notes,
            blocking=[],
            summary=c.summary,
        )
    return DayStatus(
        day=day,
        closed=False,
        closed_by=None,
        closed_at=None,
        notes=None,
        blocking=day_blocking(db, day),
        summary=day_summary(db, day),
    )


@router.get("/site/day", response_model=DayStatus)
def get_day(
    day: date | None = None, p: Principal = Depends(require("site.read")), db: Session = USE_DB
):
    return day_status(db, day or local_today())


@router.post("/site/day/{day}/close", response_model=DayStatus)
def close_day(
    day: date, body: DayCloseIn, p: Principal = Depends(require("day.close")), db: Session = USE_DB
):
    if db.execute(select(SiteDayClose.id).where(SiteDayClose.day == day)).first():
        raise AppError(409, "day_closed", "The day is already closed")
    blocks = day_blocking(db, day)
    if blocks:
        raise AppError(409, "day_not_ready", "The day cannot be closed yet", blocking=blocks)
    c = SiteDayClose(day=day, closed_by=p.user.id, summary=day_summary(db, day), notes=body.notes)
    db.add(c)
    try:
        db.flush()
    except IntegrityError as exc:
        raise AppError(409, "day_closed", "The day is already closed") from exc
    record(
        db,
        actor=p.user,
        action="day.closed",
        entity_type="day",
        entity_id=day.isoformat(),
        operation_code=day.isoformat(),
        after={"summary": c.summary, "notes": body.notes},
    )
    return day_status(db, day)


@router.get("/site/live", response_model=SiteLive)
def site_live(p: Principal = Depends(require("site.read")), db: Session = USE_DB):
    now = site_now(p, db)
    today = local_today()
    start, end = day_bounds(today)
    s = day_summary(db, today)
    left_today = list(
        db.execute(
            select(TransportStatusHistory.transport_id).where(
                TransportStatusHistory.to_status == "in_transit",
                TransportStatusHistory.changed_at >= start,
                TransportStatusHistory.changed_at < end,
            )
        ).scalars()
    )
    shipped = db.execute(
        select(func.coalesce(func.sum(StockLot.kg), 0)).where(
            StockLot.shipped_transport_id.in_(left_today) if left_today else false()
        )
    ).scalar_one()
    held = db.execute(
        select(func.coalesce(func.sum(StockLot.kg), 0)).where(
            StockLot.status.in_(("blocked", "in_treatment"))
        )
    ).scalar_one()
    feed = journal(day=today, kind=None, p=p, db=db)
    entries = []
    for v in db.execute(
        select(Visit)
        .where(Visit.entry_at >= start, Visit.entry_at < end)
        .order_by(Visit.entry_at.desc())
    ).scalars():
        who = db.get(Visitor, v.visitor_id) if v.visitor_id else None
        emp = db.get(User, v.employee_user_id) if v.employee_user_id else None
        host = db.get(User, v.host_user_id) if v.host_user_id else None
        guard = db.get(User, v.entry_guard_id) if v.entry_guard_id else None
        entries.append(
            LiveEntry(
                id=v.id,
                code=v.code,
                kind=v.kind,
                name=(
                    who.full_name
                    if who
                    else emp.full_name
                    if emp
                    else (v.vehicle_registration or "?")
                ),
                company=who.company if who else None,
                plate=v.vehicle_registration,
                purpose=v.purpose,
                host=host.full_name if host else None,
                entry_at=v.entry_at,
                exit_at=v.exit_at,
                guard=guard.full_name if guard else None,
            )
        )
    return SiteLive(
        entries=entries,
        now=now,
        today=LiveToday(
            receptions=s["receptions"],
            received_kg=Decimal(s["received_kg"]),
            treatment_ops=s["treatment_ops"],
            treated_kg=Decimal(s["treated_kg"]),
            trucks_out=len(set(left_today)) + s["loads"],
            shipped_kg=Decimal(shipped) + Decimal(s["loaded_kg"]),
            visits=s["visits"],
            incidents=s["incidents"],
        ),
        held_kg=Decimal(held),
        feed=list(reversed(feed[-40:])),
        alerts=build_alerts(db, p, today),
    )
