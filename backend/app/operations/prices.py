"""Module D: commercial prices with versions, approval and automatic application.

An approved version is never edited (DB trigger); a change is a new version. When a
transport's documentation is approved, the price valid on the transport date is looked
up for every cargo line and frozen in `transport_price_snapshots`. The transport only
moves on to the seal step when every line has an approved, valid price.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import (
    Approval,
    CargoCategory,
    CargoItem,
    CommercialPrice,
    Partner,
    PriceVersion,
    Transport,
    TransportPriceSnapshot,
    User,
)
from app.operations.cargo import cargo_lines, category_out
from app.operations.common import ensure_online, local_tz
from app.operations.features import approvals_required
from app.operations.schemas import (
    Decision,
    PriceSheetOut,
    PriceVersionIn,
    PriceVersionOut,
    Ref,
    SnapshotOut,
    TransportDetail,
)
from app.rbac.deps import Principal, ensure_not_self, require

router = APIRouter(tags=["prices"])

CENT = Decimal("0.01")


def _ref(db: Session, user_id: uuid.UUID | None) -> Ref | None:
    if user_id is None:
        return None
    u = db.get(User, user_id)
    return Ref(id=user_id, name=u.full_name if u else "?")


def today() -> date:
    return datetime.now(local_tz()).date()


def _covers(v: PriceVersion, d: date) -> bool:
    return v.valid_from <= d and (v.valid_to is None or d <= v.valid_to)


def lookup(
    db: Session, partner_id: uuid.UUID | None, category_id: uuid.UUID, on: date
) -> tuple[str, PriceVersion | None]:
    """The price valid on a date, and a flag: ok / expired / unapproved / missing."""
    if partner_id is None:
        return "missing", None
    sheet = db.execute(
        select(CommercialPrice).where(
            CommercialPrice.partner_id == partner_id, CommercialPrice.category_id == category_id
        )
    ).scalar_one_or_none()
    if sheet is None:
        return "missing", None
    versions = sorted(sheet.versions, key=lambda v: v.version_no, reverse=True)
    for v in versions:
        # A superseded version still applies to the dates no newer version covers.
        if v.status in ("approved", "superseded") and _covers(v, on):
            newer = any(
                w.status == "approved" and w.version_no > v.version_no and _covers(w, on)
                for w in versions
            )
            if not newer:
                return "ok", v
    if any(v.status in ("draft", "pending_approval") and _covers(v, on) for v in versions):
        return "unapproved", None
    if any(
        v.status in ("approved", "superseded") and v.valid_to is not None and v.valid_to < on
        for v in versions
    ):
        return "expired", None
    return "missing", None


def _value(net: Decimal | None, v: PriceVersion) -> Decimal | None:
    if net is None:
        return None
    qty = net / 1000 if v.unit == "t" else net
    if v.unit == "buc":
        return None  # priced per piece: the weight gives no value
    return (qty * v.price).quantize(CENT, ROUND_HALF_UP)


def compute_snapshots(db: Session, t: Transport, actor: User) -> bool:
    """Recompute and freeze the prices of all cargo lines. Returns True when all are ok."""
    db.execute(delete(TransportPriceSnapshot).where(TransportPriceSnapshot.transport_id == t.id))
    on = t.scheduled_at.astimezone(local_tz()).date()
    total, currencies, all_ok = Decimal(0), set(), True
    lines = cargo_lines(db, t.id)
    for c in lines:
        flag, v = lookup(db, t.partner_id, c.category_id, on)
        value = _value(c.net_weight, v) if v else None
        db.add(
            TransportPriceSnapshot(
                transport_id=t.id,
                cargo_item_id=c.id,
                price_version_id=v.id if v else None,
                price=v.price if v else None,
                currency=v.currency if v else None,
                unit=v.unit if v else None,
                net_weight=c.net_weight,
                estimated_value=value,
                flag=flag,
                computed_by=actor.id,
            )
        )
        all_ok = all_ok and flag == "ok"
        if v and value is not None:
            total += value
            currencies.add(v.currency)
    single = len(currencies) == 1
    t.estimated_value = total if (lines and all_ok and single) else None
    t.currency = currencies.pop() if (all_ok and single) else None
    db.flush()
    return bool(lines) and all_ok


def try_advance(db: Session, t: Transport, actor: User) -> bool:
    """Move a transport whose documentation is approved past the price gate, if it can."""
    from app.operations.transports import _move

    if t.status != "pending_price_approval" or t.documentation_approved_at is None:
        return False
    ok = compute_snapshots(db, t, actor)
    record(
        db,
        actor=actor,
        action="transport.prices_applied",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        after={"all_ok": ok, "estimated_value": str(t.estimated_value or "")},
    )
    if ok:
        _move(db, t, "pending_seal_verification", actor, "documentation and prices approved")
    elif not approvals_required(db):
        # a missing price is shown on the transport and in the audit; the truck goes on
        _move(db, t, "pending_seal_verification", actor, "price missing: continued")
    return ok


def snapshots_out(db: Session, t: Transport, p: Principal) -> tuple[list[SnapshotOut], str | None]:
    rows = list(
        db.execute(
            select(TransportPriceSnapshot, CargoItem)
            .join(CargoItem, CargoItem.id == TransportPriceSnapshot.cargo_item_id)
            .where(TransportPriceSnapshot.transport_id == t.id)
            .order_by(CargoItem.line_no)
        )
        .unique()
        .all()
    )
    see_price, see_value = p.has("price.read"), p.has("price.read_value")
    out = []
    for s, c in rows:
        v = db.get(PriceVersion, s.price_version_id) if s.price_version_id else None
        out.append(
            SnapshotOut(
                cargo_item_id=c.id,
                line_no=c.line_no,
                category=c.category.name_ro,
                flag=s.flag,
                net_weight=s.net_weight,
                price=s.price if see_price else None,
                currency=s.currency if (see_price or see_value) else None,
                unit=s.unit if see_price else None,
                estimated_value=s.estimated_value if see_value else None,
                price_version_no=v.version_no if (v and see_price) else None,
            )
        )
    if not out:
        return out, None
    return out, "ok" if all(s.flag == "ok" for s in out) else "blocked"


# ---------------------------------------------------------------- price sheets


def _expiring(v: PriceVersion, sheet_versions: list[PriceVersion]) -> bool:
    if v.status != "approved" or v.valid_to is None:
        return False
    limit = today() + timedelta(days=get_settings().price_expiry_warning_days)
    if not (today() <= v.valid_to <= limit):
        return False
    # Not a warning when a later approved version already takes over.
    return not any(w.status == "approved" and w.valid_from > v.valid_to for w in sheet_versions)


def version_out(
    db: Session, v: PriceVersion, sheet_versions: list[PriceVersion]
) -> PriceVersionOut:
    return PriceVersionOut(
        id=v.id,
        version_no=v.version_no,
        price=v.price,
        currency=v.currency,
        unit=v.unit,
        negotiated_at=v.negotiated_at,
        valid_from=v.valid_from,
        valid_to=v.valid_to,
        negotiator=_ref(db, v.negotiator_user_id),  # type: ignore[arg-type]
        status=v.status,
        approved_by=_ref(db, v.approved_by),
        approved_at=v.approved_at,
        decision_comment=v.decision_comment,
        notes=v.notes,
        created_at=v.created_at,
        expiring=_expiring(v, sheet_versions),
    )


def sheet_out(db: Session, s: CommercialPrice, p: Principal) -> PriceSheetOut:
    partner = db.get(Partner, s.partner_id)
    cat = db.get(CargoCategory, s.category_id)
    versions = list(s.versions)
    _, current = lookup(db, s.partner_id, s.category_id, today())
    acts = []
    if p.has("price.propose"):
        acts.append("propose")
    if p.has("price.approve") and any(
        v.status == "pending_approval" and v.negotiator_user_id != p.user.id for v in versions
    ):
        acts.append("decide")
    return PriceSheetOut(
        id=s.id,
        partner=Ref(id=s.partner_id, name=partner.name if partner else "?"),
        category=category_out(cat),  # type: ignore[arg-type]
        current=version_out(db, current, versions) if current else None,
        versions=[version_out(db, v, versions) for v in reversed(versions)],
        actions=acts,
    )


@router.get("/prices", response_model=list[PriceSheetOut])
def list_prices(
    partner_id: uuid.UUID | None = None,
    pending: bool = Query(default=False, description="only sheets with a version to decide"),
    p: Principal = Depends(require("price.read")),
    db: Session = USE_DB,
):
    stmt = select(CommercialPrice)
    if partner_id:
        stmt = stmt.where(CommercialPrice.partner_id == partner_id)
    sheets = [sheet_out(db, s, p) for s in db.execute(stmt).scalars()]
    if pending:
        sheets = [s for s in sheets if any(v.status == "pending_approval" for v in s.versions)]
    sheets.sort(key=lambda s: (s.partner.name, s.category.name_ro))
    return sheets


@router.post("/price-versions", response_model=PriceSheetOut, status_code=201)
def propose_price(
    body: PriceVersionIn,
    p: Principal = Depends(require("price.propose")),
    db: Session = USE_DB,
):
    if db.get(Partner, body.partner_id) is None:
        raise AppError(422, "unknown_partner", "Unknown partner")
    if db.get(CargoCategory, body.category_id) is None:
        raise AppError(422, "unknown_category", "Unknown cargo category")
    if body.valid_to is not None and body.valid_to < body.valid_from:
        raise AppError(422, "invalid_period", "valid_to is before valid_from")
    sheet = db.execute(
        select(CommercialPrice)
        .where(
            CommercialPrice.partner_id == body.partner_id,
            CommercialPrice.category_id == body.category_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if sheet is None:
        sheet = CommercialPrice(partner_id=body.partner_id, category_id=body.category_id)
        db.add(sheet)
        db.flush()
    if any(v.status == "pending_approval" for v in sheet.versions):
        raise AppError(409, "price_pending_exists", "A version is already waiting for approval")
    no = max((v.version_no for v in sheet.versions), default=0) + 1
    v = PriceVersion(
        commercial_price_id=sheet.id,
        version_no=no,
        negotiator_user_id=p.user.id,
        status="pending_approval",
        **body.model_dump(exclude={"partner_id", "category_id"}),
    )
    db.add(v)
    db.flush()
    db.add(
        Approval(
            entity_type="price_version",
            entity_id=v.id,
            approval_type="price",
            requested_by=p.user.id,
        )
    )
    record(
        db,
        actor=p.user,
        action="price.proposed",
        entity_type="price_version",
        entity_id=str(v.id),
        after={
            "partner_id": str(body.partner_id),
            "category_id": str(body.category_id),
            "version_no": no,
            "price": str(body.price),
            "currency": body.currency,
            "unit": body.unit,
            "valid_from": str(body.valid_from),
            "valid_to": str(body.valid_to) if body.valid_to else None,
        },
    )
    if not approvals_required(db):
        _decide_price(
            db, v, p.user, "approved", "automat: fără așteptare (vezi auditul)", auto=True
        )
    db.flush()
    db.refresh(sheet)
    return sheet_out(db, sheet, p)


@router.post("/price-versions/{version_id}/decision", response_model=PriceSheetOut)
def decide_price(
    version_id: uuid.UUID,
    body: Decision,
    request: Request,
    p: Principal = Depends(require("price.approve")),
    db: Session = USE_DB,
):
    ensure_online(request)
    v = db.execute(
        select(PriceVersion).where(PriceVersion.id == version_id).with_for_update()
    ).scalar_one_or_none()
    if v is None:
        raise not_found("price_version")
    if v.status != "pending_approval":
        raise AppError(409, "invalid_status", "Nothing to decide", current_status=v.status)
    ensure_not_self(p.user, v.negotiator_user_id)
    sheet = _decide_price(db, v, p.user, body.decision, body.comment)
    db.flush()
    db.refresh(sheet)
    return sheet_out(db, sheet, p)


def _decide_price(
    db: Session,
    v: PriceVersion,
    actor: User,
    decision: str,
    comment: str | None,
    auto: bool = False,
) -> CommercialPrice:
    sheet = db.get(CommercialPrice, v.commercial_price_id)
    assert sheet is not None
    now = datetime.now(UTC)
    if decision == "rejected":
        if not comment:
            raise AppError(422, "comment_required", "Say why it is rejected")
        v.status, v.decision_comment = "rejected", comment
    else:
        # Older approved versions whose period overlaps the new one are superseded.
        for old in sheet.versions:
            if old.id != v.id and old.status == "approved":
                overlap = (old.valid_to is None or old.valid_to >= v.valid_from) and (
                    v.valid_to is None or v.valid_to >= old.valid_from
                )
                if overlap:
                    old.status = "superseded"
        db.flush()
        v.status, v.approved_by, v.approved_at = "approved", None if auto else actor.id, now
        v.decision_comment = comment
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "price_overlap", "Overlaps another approved version") from None
    a = db.execute(
        select(Approval).where(
            Approval.entity_type == "price_version",
            Approval.entity_id == v.id,
            Approval.decision == "pending",
        )
    ).scalar_one_or_none()
    if a is not None:
        a.decision, a.decided_by, a.decided_at, a.comment = (
            decision,
            None if auto else actor.id,
            now,
            comment,
        )
    record(
        db,
        actor=actor,
        action=f"price.{decision}",
        entity_type="price_version",
        entity_id=str(v.id),
        after={"version_no": v.version_no, "comment": comment},
    )
    if v.status == "approved":
        # Transports held only by this price can move on now.
        waiting = (
            db.execute(
                select(Transport)
                .where(
                    Transport.status == "pending_price_approval",
                    Transport.documentation_approved_at.is_not(None),
                    Transport.partner_id == sheet.partner_id,
                )
                .with_for_update(of=Transport)
            )
            .unique()
            .scalars()
        )
        for t in waiting:
            try_advance(db, t, actor)
    return sheet


@router.get("/prices/expiring", response_model=list[PriceSheetOut])
def expiring_prices(p: Principal = Depends(require("price.read")), db: Session = USE_DB):
    limit = today() + timedelta(days=get_settings().price_expiry_warning_days)
    sheet_ids = db.execute(
        select(PriceVersion.commercial_price_id).where(
            PriceVersion.status == "approved",
            PriceVersion.valid_to.is_not(None),
            PriceVersion.valid_to <= limit,
            PriceVersion.valid_to >= today(),
        )
    ).scalars()
    out = []
    for sid in set(sheet_ids):
        s = db.get(CommercialPrice, sid)
        so = sheet_out(db, s, p)  # type: ignore[arg-type]
        if any(v.expiring for v in so.versions):
            out.append(so)
    return out


@router.post("/transports/{transport_id}/recompute-prices", response_model=TransportDetail)
def recompute_prices(
    transport_id: uuid.UUID,
    p: Principal = Depends(require("transport.read")),
    db: Session = USE_DB,
):
    from app.operations.transports import _get, can_see, detail

    if not (p.has("price.read") or p.has("documentation.approve")):
        raise forbidden("missing_permission", "Missing permission: price.read")
    t = _get(db, transport_id, lock=True)
    if not can_see(p, t):
        raise not_found("transport")
    if t.status != "pending_price_approval" or t.documentation_approved_at is None:
        raise AppError(409, "invalid_status", "Nothing to recompute", current_status=t.status)
    try_advance(db, t, p.user)
    return detail(db, t, p)
