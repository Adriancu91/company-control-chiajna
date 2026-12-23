"""Module H (Phase 4): guard posts, shift planning, start/handover, guard journal, coverage.

Coverage is computed from the real start/end times, so the report shows exactly where nobody
was on duty. With three guards, 24/7 coverage (168 h/week) is not guaranteed; the report and
the planning view show the gaps instead of hiding them.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError, not_found
from app.models import SecurityLog, SecurityPost, SecurityShift, User
from app.operations.common import idempotent, local_tz
from app.operations.gate import _incident_refs
from app.operations.schemas import Ref
from app.operations.security_schemas import (
    CoverageDay,
    CoverageOut,
    GapOut,
    LogIn,
    LogOut,
    PostIn,
    PostOut,
    ShiftEnd,
    ShiftIn,
    ShiftOptions,
    ShiftOut,
    ShiftStart,
)
from app.rbac.deps import Principal, require
from app.rbac.service import effective_permissions

router = APIRouter(tags=["shifts"])

Interval = tuple[datetime, datetime]


def _now() -> datetime:
    return datetime.now(UTC)


def _ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def _post_out(p: SecurityPost) -> PostOut:
    return PostOut(id=p.id, name=p.name, active=p.active)


def _previous(db: Session, sh: SecurityShift) -> SecurityShift | None:
    """The last shift handed over at the same post before this one."""
    return db.execute(
        select(SecurityShift)
        .where(
            SecurityShift.post_id == sh.post_id,
            SecurityShift.id != sh.id,
            SecurityShift.status == "completed",
            SecurityShift.actual_end <= (sh.actual_start or _now()),
        )
        .order_by(SecurityShift.actual_end.desc())
        .limit(1)
    ).scalar_one_or_none()


def _can_start(p: Principal, sh: SecurityShift, now: datetime) -> bool:
    early = timedelta(minutes=get_settings().shift_start_early_minutes)
    return (
        sh.status in ("planned", "missed")
        and p.has("shift.start_end")
        and sh.planned_user_id == p.user.id
        and sh.planned_start - early <= now < sh.planned_end
    )


def shift_out(db: Session, sh: SecurityShift, p: Principal, full: bool = False) -> ShiftOut:
    now = _now()
    post = db.get(SecurityPost, sh.post_id)
    assert post is not None
    mine = sh.actual_user_id == p.user.id
    out = ShiftOut(
        id=sh.id,
        post=_post_out(post),
        planned_user=_ref(db, sh.planned_user_id),  # type: ignore[arg-type]
        planned_start=sh.planned_start,
        planned_end=sh.planned_end,
        actual_user=_ref(db, sh.actual_user_id),
        actual_start=sh.actual_start,
        actual_end=sh.actual_end,
        status=sh.status,
        handover_notes=sh.handover_notes,
        can_start=_can_start(p, sh, now),
        can_end=sh.status == "active" and mine,
        can_log=sh.status == "active" and mine and p.has("security_log.write"),
        can_cancel=sh.status == "planned" and p.has("shift.manage"),
        incidents=_incident_refs(db, "shift", sh.id),
        version=sh.version,
    )
    if full:
        prev = (
            db.get(SecurityShift, sh.handover_from_shift_id)
            if sh.handover_from_shift_id
            else (_previous(db, sh) if sh.status in ("planned", "missed") else None)
        )
        if prev is not None:
            out.previous_handover = prev.handover_notes
            out.previous_guard = _ref(db, prev.actual_user_id)
        out.logs = [
            LogOut(
                id=lg.id,
                kind=lg.kind,
                text=lg.text,
                user=_ref(db, lg.user_id),  # type: ignore[arg-type]
                logged_at=lg.logged_at,
                client_logged_at=lg.client_logged_at,
            )
            for lg in db.execute(
                select(SecurityLog).where(SecurityLog.shift_id == sh.id).order_by(SecurityLog.id)
            ).scalars()
        ]
    return out


def _get(db: Session, shift_id: uuid.UUID, lock: bool = False) -> SecurityShift:
    stmt = select(SecurityShift).where(SecurityShift.id == shift_id)
    if lock:
        stmt = stmt.with_for_update()
    sh = db.execute(stmt).scalar_one_or_none()
    if sh is None:
        raise not_found("shift")
    return sh


def _audit(db: Session, actor: User, sh: SecurityShift, action: str, **after) -> None:
    db.flush()
    record(
        db,
        actor=actor,
        action=f"shift.{action}",
        entity_type="shift",
        entity_id=str(sh.id),
        after={"status": sh.status, **after},
    )


def _guards(db: Session) -> list[User]:
    users = db.execute(
        select(User).where(User.status == "active").order_by(User.full_name)
    ).scalars()
    return [u for u in users if "shift.start_end" in effective_permissions(u)]


# ---------------------------------------------------------------- posts and planning


@router.get("/security-posts", response_model=list[PostOut])
def list_posts(p: Principal = Depends(require("shift.read")), db: Session = USE_DB):
    return [
        _post_out(x) for x in db.execute(select(SecurityPost).order_by(SecurityPost.name)).scalars()
    ]


@router.post("/security-posts", response_model=PostOut, status_code=201)
def create_post(
    body: PostIn, p: Principal = Depends(require("shift.manage")), db: Session = USE_DB
):
    if db.execute(select(SecurityPost).where(SecurityPost.name == body.name)).first():
        raise AppError(409, "duplicate", "A post with this name exists", field="name")
    post = SecurityPost(name=body.name.strip())
    db.add(post)
    db.flush()
    record(
        db,
        actor=p.user,
        action="security_post.created",
        entity_type="security_post",
        entity_id=str(post.id),
        after={"name": post.name},
    )
    return _post_out(post)


@router.get("/shift-options", response_model=ShiftOptions)
def shift_options(p: Principal = Depends(require("shift.manage")), db: Session = USE_DB):
    posts = db.execute(
        select(SecurityPost).where(SecurityPost.active.is_(True)).order_by(SecurityPost.name)
    ).scalars()
    return ShiftOptions(
        posts=[_post_out(x) for x in posts],
        guards=[Ref(id=u.id, name=u.full_name) for u in _guards(db)],
    )


@router.get("/shifts", response_model=list[ShiftOut])
def list_shifts(
    start: datetime | None = None,
    days: int = Query(default=7, ge=1, le=31),
    p: Principal = Depends(require("shift.read")),
    db: Session = USE_DB,
):
    begin = start or datetime.now(local_tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    end = begin + timedelta(days=days)
    rows = db.execute(
        select(SecurityShift)
        .where(SecurityShift.planned_end > begin, SecurityShift.planned_start < end)
        .order_by(SecurityShift.planned_start)
    ).scalars()
    return [shift_out(db, sh, p) for sh in rows]


@router.get("/shifts/current", response_model=ShiftOut | None)
def my_current_shift(p: Principal = Depends(require("shift.start_end")), db: Session = USE_DB):
    """The guard's active shift, else the next one they can start (or are late for)."""
    now = _now()
    active = db.execute(
        select(SecurityShift).where(
            SecurityShift.actual_user_id == p.user.id, SecurityShift.status == "active"
        )
    ).scalar_one_or_none()
    if active is not None:
        return shift_out(db, active, p, full=True)
    nxt = db.execute(
        select(SecurityShift)
        .where(
            SecurityShift.planned_user_id == p.user.id,
            SecurityShift.status.in_(("planned", "missed")),
            SecurityShift.planned_end > now,
            SecurityShift.planned_start < now + timedelta(hours=24),
        )
        .order_by(SecurityShift.planned_start)
        .limit(1)
    ).scalar_one_or_none()
    return shift_out(db, nxt, p, full=True) if nxt is not None else None


@router.get("/shifts/coverage", response_model=CoverageOut)
def coverage(
    start: datetime | None = None,
    days: int = Query(default=7, ge=1, le=31),
    p: Principal = Depends(require("shift.read")),
    db: Session = USE_DB,
):
    begin = start or datetime.now(local_tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    return compute_coverage(db, begin, begin + timedelta(days=days), _now())


@router.get("/shifts/{shift_id}", response_model=ShiftOut)
def get_shift(
    shift_id: uuid.UUID, p: Principal = Depends(require("shift.read")), db: Session = USE_DB
):
    return shift_out(db, _get(db, shift_id), p, full=True)


@router.post("/shifts", response_model=ShiftOut, status_code=201)
def plan_shift(
    body: ShiftIn, p: Principal = Depends(require("shift.manage")), db: Session = USE_DB
):
    post = db.get(SecurityPost, body.post_id)
    if post is None or not post.active:
        raise AppError(422, "validation_error", "Unknown post", field="post_id")
    if body.planned_user_id not in {u.id for u in _guards(db)}:
        raise AppError(422, "not_a_guard", "This person cannot take guard shifts")
    overlap = db.execute(
        select(SecurityShift).where(
            SecurityShift.status != "cancelled",
            SecurityShift.planned_start < body.planned_end,
            SecurityShift.planned_end > body.planned_start,
            or_(
                SecurityShift.post_id == body.post_id,
                SecurityShift.planned_user_id == body.planned_user_id,
            ),
        )
    ).first()
    if overlap:
        raise AppError(409, "shift_overlap", "Overlaps another shift at this post or of this guard")
    sh = SecurityShift(
        post_id=post.id,
        planned_user_id=body.planned_user_id,
        planned_start=body.planned_start,
        planned_end=body.planned_end,
        created_by=p.user.id,
    )
    db.add(sh)
    _audit(db, p.user, sh, "planned", guard=str(body.planned_user_id))
    return shift_out(db, sh, p)


@router.post("/shifts/{shift_id}/cancel", response_model=ShiftOut)
def cancel_shift(
    shift_id: uuid.UUID, p: Principal = Depends(require("shift.manage")), db: Session = USE_DB
):
    sh = _get(db, shift_id, lock=True)
    if sh.status != "planned":
        raise AppError(409, "invalid_status", "Only a planned shift can be cancelled")
    sh.status = "cancelled"
    sh.version += 1
    _audit(db, p.user, sh, "cancelled")
    return shift_out(db, sh, p)


# ---------------------------------------------------------------- the guard's own shift


@router.post("/shifts/{shift_id}/start", response_model=ShiftOut)
def start_shift(
    shift_id: uuid.UUID,
    body: ShiftStart,
    p: Principal = Depends(require("shift.start_end")),
    db: Session = USE_DB,
):
    sh = _get(db, shift_id, lock=True)
    now = _now()
    if not _can_start(p, sh, now):
        raise AppError(409, "no_planned_shift", "You have no planned shift at this post right now")
    if db.execute(
        select(SecurityShift).where(
            SecurityShift.actual_user_id == p.user.id, SecurityShift.status == "active"
        )
    ).first():
        raise AppError(409, "shift_already_active", "Hand over your current shift first")
    prev = _previous(db, sh)
    if prev is not None and prev.handover_notes and not body.handover_ack:
        raise AppError(409, "handover_ack_required", "Read and confirm the handover notes")
    late = sh.status == "missed"
    sh.status, sh.actual_user_id, sh.actual_start = "active", p.user.id, now
    sh.handover_from_shift_id = prev.id if prev else None
    sh.version += 1
    _audit(db, p.user, sh, "started", late=late)
    return shift_out(db, sh, p, full=True)


@router.post("/shifts/{shift_id}/end", response_model=ShiftOut)
def end_shift(
    shift_id: uuid.UUID,
    body: ShiftEnd,
    p: Principal = Depends(require("shift.start_end")),
    db: Session = USE_DB,
):
    sh = _get(db, shift_id, lock=True)
    if sh.status != "active" or sh.actual_user_id != p.user.id:
        raise AppError(409, "invalid_status", "This is not your active shift")
    if sh.version != body.version:
        raise AppError(409, "version_conflict", "Changed by someone else")
    sh.status, sh.actual_end, sh.handover_notes = "completed", _now(), body.handover_notes
    sh.version += 1
    db.add(
        SecurityLog(shift_id=sh.id, user_id=p.user.id, kind="handover", text=body.handover_notes)
    )
    _audit(db, p.user, sh, "handed_over")
    return shift_out(db, sh, p, full=True)


@router.post("/shifts/{shift_id}/logs", response_model=ShiftOut, status_code=201)
def write_log(
    shift_id: uuid.UUID,
    body: LogIn,
    request: Request,
    p: Principal = Depends(require("security_log.write")),
    db: Session = USE_DB,
):
    """Allowed offline: the phone's time is kept as `client_logged_at`."""

    def run() -> ShiftOut:
        sh = _get(db, shift_id)
        if sh.actual_user_id != p.user.id or sh.status not in ("active", "completed"):
            raise AppError(409, "invalid_status", "Write in your own shift")
        if sh.status == "completed" and not body.client_at:
            raise AppError(409, "invalid_status", "The shift was handed over")
        db.add(
            SecurityLog(
                shift_id=sh.id,
                user_id=p.user.id,
                kind=body.kind,
                text=body.text,
                client_logged_at=body.client_at,
            )
        )
        db.flush()
        return shift_out(db, sh, p, full=True)

    return idempotent(request, db, p.user, {"shift": str(shift_id), **body.model_dump()}, run, 201)


# ---------------------------------------------------------------- coverage


def _union(intervals: list[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for s, e in sorted(intervals):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def _clip(intervals: list[Interval], begin: datetime, end: datetime) -> list[Interval]:
    return [(max(s, begin), min(e, end)) for s, e in intervals if e > begin and s < end]


def _hours(intervals: list[Interval]) -> float:
    return sum((e - s).total_seconds() for s, e in intervals) / 3600


def compute_coverage(db: Session, begin: datetime, end: datetime, now: datetime) -> CoverageOut:
    posts = list(
        db.execute(
            select(SecurityPost).where(SecurityPost.active.is_(True)).order_by(SecurityPost.name)
        ).scalars()
    )
    shifts = list(
        db.execute(
            select(SecurityShift).where(
                SecurityShift.status != "cancelled",
                or_(
                    and_(SecurityShift.planned_end > begin, SecurityShift.planned_start < end),
                    and_(SecurityShift.actual_start.is_not(None), SecurityShift.actual_start < end),
                ),
            )
        ).scalars()
    )
    tz = local_tz()
    day_starts = []
    d = begin.astimezone(tz)
    while d < end:
        day_starts.append(d)
        d = (d + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    planned_all: list[Interval] = []
    actual_all: list[Interval] = []
    per_day = {ds: [0.0, 0.0] for ds in day_starts}
    gaps: list[GapOut] = []
    for post in posts:
        mine = [s for s in shifts if s.post_id == post.id]
        planned = _clip(_union([(s.planned_start, s.planned_end) for s in mine]), begin, end)
        actual = _clip(
            _union(
                [(s.actual_start, s.actual_end or now) for s in mine if s.actual_start is not None]
            ),
            begin,
            end,
        )
        planned_all += planned
        actual_all += actual
        for i, ds in enumerate(day_starts):
            de = day_starts[i + 1] if i + 1 < len(day_starts) else end
            per_day[ds][0] += _hours(_clip(planned, ds, de))
            per_day[ds][1] += _hours(_clip(actual, ds, de))
        cursor = begin
        for s, e in planned + [(end, end)]:
            if s > cursor:
                gaps.append(
                    GapOut(
                        post=_post_out(post),
                        start=cursor,
                        end=s,
                        hours=round((s - cursor).total_seconds() / 3600, 2),
                    )
                )
            cursor = max(cursor, e)
    total = (end - begin).total_seconds() / 3600 * max(len(posts), 1)
    planned_h, actual_h = _hours(planned_all), _hours(actual_all)
    return CoverageOut(
        start=begin,
        end=end,
        total_hours=round(total, 2),
        planned_hours=round(planned_h, 2),
        actual_hours=round(actual_h, 2),
        planned_pct=round(100 * planned_h / total, 1) if total else 0.0,
        actual_pct=round(100 * actual_h / total, 1) if total else 0.0,
        days=[
            CoverageDay(day=ds.date(), planned_hours=round(v[0], 2), actual_hours=round(v[1], 2))
            for ds, v in per_day.items()
        ],
        gaps=sorted(gaps, key=lambda g: g.start),
    )
