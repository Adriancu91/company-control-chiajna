"""Scheduled checks (run every 5 minutes by `python -m app.worker`).

- A planned guard shift not started 15 minutes after its start -> `missed` + incident
  `missing_shift` (raised by the system, so anyone in management can close it).
- Visitors' personal data is anonymised after `visitor_retention_days` (GDPR); the visit
  rows stay for statistics.
Each check is idempotent and safe to run on several workers at once (row locks, SKIP LOCKED).
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.models import SecurityPost, SecurityShift, User, Visit, Visitor
from app.operations.common import local_tz

ANONYMISED_NAME = "Vizitator anonimizat"


def check_shifts(db: Session, now: datetime | None = None) -> int:
    from app.operations.incidents import create_source_incident

    now = now or datetime.now(UTC)
    limit = now - timedelta(minutes=get_settings().shift_missed_after_minutes)
    late = list(
        db.execute(
            select(SecurityShift)
            .where(SecurityShift.status == "planned", SecurityShift.planned_start <= limit)
            .with_for_update(skip_locked=True)
        ).scalars()
    )
    for sh in late:
        sh.status = "missed"
        sh.version += 1
        post = db.get(SecurityPost, sh.post_id)
        guard = db.get(User, sh.planned_user_id)
        start = sh.planned_start.astimezone(local_tz()).strftime("%d.%m.%Y %H:%M")
        db.flush()
        record(
            db,
            actor=None,
            action="shift.missed",
            entity_type="shift",
            entity_id=str(sh.id),
            after={"status": "missed"},
        )
        create_source_incident(
            db,
            category="missing_shift",
            description=(
                f"Tura de la {post.name if post else '?'} planificată la {start} "
                f"({guard.full_name if guard else '?'}) nu a început."
            ),
            actor=None,
            source_type="shift",
            source_id=sh.id,
            responsible=sh.planned_user_id,
            severity="high",
            auto=True,
        )
    return len(late)


def anonymize_visitors(db: Session, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=get_settings().visitor_retention_days)
    recent_or_open = exists().where(
        Visit.visitor_id == Visitor.id,
        (Visit.exit_at.is_(None)) | (Visit.exit_at > cutoff),
    )
    due = list(
        db.execute(
            select(Visitor)
            .where(
                Visitor.anonymized_at.is_(None),
                Visitor.created_at <= cutoff,
                ~recent_or_open,
            )
            .with_for_update(skip_locked=True)
        ).scalars()
    )
    for v in due:
        v.full_name, v.company, v.id_document_last4 = ANONYMISED_NAME, None, None
        v.anonymized_at = now
        for visit in db.execute(select(Visit).where(Visit.visitor_id == v.id)).scalars():
            visit.vehicle_registration = None
            visit.notes = None
    if due:
        db.flush()
        record(
            db,
            actor=None,
            action="visitor.anonymized",
            entity_type="visitor",
            after={"count": len(due), "retention_days": get_settings().visitor_retention_days},
        )
    return len(due)


def run_all(db: Session, now: datetime | None = None) -> dict[str, int]:
    return {"missed_shifts": check_shifts(db, now), "anonymized": anonymize_visitors(db, now)}
