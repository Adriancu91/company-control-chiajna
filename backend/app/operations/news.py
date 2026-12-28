"""Turns audited events into short news for the people who follow the work point.

Called from the audit log (one place sees every action), inside the same transaction:
if the action is rolled back, so is the news.
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import Incident, Partner, Reception, Transport, User, Vehicle, Visit, Visitor
from app.operations.notifications import notify
from app.rbac.service import users_with_permission

TRANSPORT_NEWS = {
    "in_transit": "a plecat",
    "arrived": "a ajuns la destinație",
    "completed": "s-a încheiat",
    "incident_reported": "are o problemă la destinație",
    "cancelled": "a fost anulat",
}
NEWS_ACTIONS = {
    "incident.created",
    "visit.entry",
    "visit.exit",
    "reception.finalized",
    "transport.status_changed",
    "treatment.closed",
    "day.closed",
}


def _uuid(x: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(x))
    except (TypeError, ValueError):
        return None


def _kg(x: Any) -> str:
    try:
        return f"{float(x):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return str(x)


def news(
    db: Session,
    action: str,
    entity_id: str | None,
    after: dict[str, Any] | None,
    actor: User | None,
) -> None:
    after = after or {}
    eid = _uuid(entity_id)
    if action == "incident.created" and eid:
        inc = db.get(Incident, eid)
        if inc:
            notify(
                db,
                "incident",
                f"⚠ Incident {inc.code}",
                inc.description[:300],
                f"/incidente/{inc.id}",
                actor,
            )
    elif action in ("visit.entry", "visit.exit") and eid:
        v = db.get(Visit, eid)
        if v is None:
            return
        who = None
        if v.visitor_id:
            person = db.get(Visitor, v.visitor_id)
            who = person.full_name if person else None
        elif v.employee_user_id:
            emp = db.get(User, v.employee_user_id)
            who = emp.full_name if emp else None
        if v.kind == "truck":
            who = "Camion marfă"
        label = "🚧 Intrare" if action == "visit.entry" else "🚪 Ieșire"
        title = f"{label}: {' · '.join(x for x in (who, v.vehicle_registration) if x) or v.code}"
        notify(db, "gate", title, None, "/panou", actor)
    elif action == "reception.finalized" and eid:
        r = db.get(Reception, eid)
        if r:
            partner = db.get(Partner, r.partner_id)
            body = " · ".join(
                x
                for x in (
                    partner.name if partner else None,
                    r.vehicle_plate,
                    f"{_kg(after.get('lines_kg'))} kg",
                )
                if x
            )
            title = (
                f"⚖ Recepție {r.code} finalizată"
                if r.direction == "in"
                else f"🚛 TIR încărcat {r.code}: documente de făcut"
            )
            extra = (
                tuple(users_with_permission(db, "documentation.approve"))
                if r.direction == "out"
                else ()
            )
            notify(db, "reception", title, body, f"/receptii/{r.id}", actor, extra_users=extra)
    elif action == "transport.status_changed" and eid:
        what = TRANSPORT_NEWS.get(str(after.get("status")))
        t = db.get(Transport, eid) if what else None
        if t:
            partner = db.get(Partner, t.partner_id) if t.partner_id else None
            truck = db.get(Vehicle, t.truck_vehicle_id) if t.truck_vehicle_id else None
            body = " · ".join(
                x
                for x in (partner.name if partner else None, truck.registration if truck else None)
                if x
            )
            notify(
                db,
                "transport",
                f"🚚 Transportul {t.code} {what}",
                body or None,
                f"/transporturi/{t.id}",
                actor,
            )
    elif action == "treatment.closed" and eid:
        notify(
            db,
            "stock",
            f"♻ Tratare închisă · {_kg(after.get('in_kg'))} kg intrați",
            None,
            f"/tratare/{eid}",
            actor,
        )
    elif action == "day.closed":
        notify(db, "stock", f"📅 Ziua {entity_id} a fost închisă", None, "/ziua", actor)
