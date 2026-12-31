"""Delivery documents for outgoing transports, chosen by destination.

In Romania: aviz de însoțire a mărfii, Anexa 3 (load/unload form for non-hazardous waste), CMR
and the loading list. Abroad: CMR, Anexa 3, Anexa 7 (Regulation 1013/2006, information
accompanying green-list waste shipments) and the loading list.

Issuing a document freezes its data (company, partner, truck, cargo, seals, lots) with a number
that stays the same for that transport; reissuing makes a new version with the same number.
The PDF is always drawn from the frozen data, so a reprint matches what left the site.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden
from app.models import (
    CargoItem,
    Partner,
    StockContainer,
    StockLot,
    Transport,
    TransportDocument,
    User,
)
from app.models.operations import DOCUMENT_KINDS
from app.operations.common import local_tz, next_code
from app.operations.settings import REQUIRED_COMPANY, company
from app.operations.transports import _active_seal, visible_transport
from app.rbac.deps import Principal, get_active_principal

router = APIRouter(tags=["documents"])

DOMESTIC = ["aviz", "anexa3", "cmr", "loading_list"]
ABROAD = ["cmr", "anexa3", "anexa7", "loading_list"]
PREFIX = {"aviz": "AVZ", "anexa3": "FID", "cmr": "CMR", "anexa7": "AN7", "loading_list": "LST"}
TITLE = {
    "aviz": "Aviz de însoțire a mărfii",
    "anexa3": "Anexa 3 – Formular de încărcare-descărcare deșeuri nepericuloase",
    "cmr": "CMR – Scrisoare de trăsură internațională",
    "anexa7": "Anexa VII – Informații care însoțesc transporturile de deșeuri",
    "loading_list": "Listă de încărcare",
}
ISSUE = ("transport.edit", "cargo.edit", "documentation.approve")


class IssuedDoc(BaseModel):
    kind: str
    title: str
    required: bool
    number: str | None
    version: int | None
    issued_at: datetime | None
    issued_by: str | None
    missing: list[str]


class TransportDocs(BaseModel):
    destination_country: str
    abroad: bool
    can_issue: bool
    documents: list[IssuedDoc]
    missing_company: list[str]


def _country(t: Transport) -> str:
    if t.destination is not None and t.destination.country:
        return t.destination.country.upper()
    if t.partner is not None and t.partner.country:
        return t.partner.country.upper()
    return "RO"


def required_kinds(t: Transport) -> list[str]:
    return ABROAD if _country(t) != "RO" else DOMESTIC


def _party(p: Partner | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {
        "name": p.name,
        "tax_id": p.tax_id,
        "reg_com": p.reg_com,
        "address": p.address or p.city,
        "country": p.country,
        "env_permit": p.env_permit,
        "contact": p.contact,
    }


def _num(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def snapshot(db: Session, t: Transport, kind: str) -> dict[str, Any]:
    """Everything printed on the document, as it is now. `missing` lists what is not filled in."""
    co = company(db)
    driver = db.get(User, t.driver_user_id) if t.driver_user_id else None
    carrier = db.get(Partner, t.carrier_partner_id) if t.carrier_partner_id else None
    lines: list[dict[str, Any]] = []
    for c in db.execute(
        select(CargoItem).where(CargoItem.transport_id == t.id).order_by(CargoItem.line_no)
    ).scalars():
        lines.append(
            {
                "no": c.line_no,
                "name": c.category.name_ro,
                "waste_code": c.category.waste_code,
                "product_code": c.category.product_code,
                "description": c.description,
                "unit": c.unit,
                "quantity": _num(c.quantity),
                "gross_kg": _num(c.gross_weight),
                "tare_kg": _num(c.tare_weight),
                "net_kg": _num(c.net_weight),
                "hazardous": bool(c.category.waste_code and c.category.waste_code.endswith("*")),
            }
        )
    lots = []
    for lot in db.execute(
        select(StockLot).where(StockLot.shipped_transport_id == t.id).order_by(StockLot.code)
    ).scalars():
        cont = db.get(StockContainer, lot.container_id) if lot.container_id else None
        lots.append(
            {
                "code": lot.code,
                "category": lot.category.name_ro,
                "kg": str(lot.kg),
                "container": cont.code if cont else None,
                "container_type": cont.ctype if cont else None,
            }
        )
    seal = _active_seal(t)
    total = sum((Decimal(x["net_kg"]) for x in lines if x["net_kg"]), Decimal(0))
    dest = t.destination
    recovery = (
        t.recovery_operation
        or (dest.recovery_operation if dest else None)
        or co.default_recovery_operation
    )
    data: dict[str, Any] = {
        "transport": t.code,
        "date": datetime.now(UTC).astimezone(local_tz()).date().isoformat(),
        "scheduled_at": t.scheduled_at.isoformat(),
        "company": co.model_dump(mode="json"),
        "consignee": _party(t.partner),
        "destination": (
            {"name": dest.name, "address": dest.address, "country": _country(t)} if dest else None
        ),
        "destination_country": _country(t),
        "carrier": _party(carrier)
        or {
            "name": co.name,
            "tax_id": co.tax_id,
            "reg_com": co.reg_com,
            "address": co.address,
            "country": co.country,
            "own_fleet": True,
        },
        "truck": t.truck.registration if t.truck else None,
        "trailer": t.trailer.registration if t.trailer else None,
        "driver": driver.full_name if driver else None,
        "seal": seal.seal_number if seal else None,
        "lines": lines,
        "lots": lots,
        "total_net_kg": str(total),
        "recovery_operation": recovery,
        "notes": t.notes,
    }
    missing = [f"company.{k}" for k in REQUIRED_COMPANY if not getattr(co, k)]
    if t.partner is None:
        missing.append("consignee")
    elif not (t.partner.address or t.partner.city):
        missing.append("consignee.address")
    if not t.truck:
        missing.append("truck")
    if not driver:
        missing.append("driver")
    if not lines:
        missing.append("lines")
    if any(not x["net_kg"] for x in lines):
        missing.append("lines.net_kg")
    if kind in ("anexa3", "anexa7"):
        if any(not x["waste_code"] for x in lines):
            missing.append("lines.waste_code")
        if t.partner is not None and not t.partner.env_permit and kind == "anexa3":
            missing.append("consignee.env_permit")
        if not recovery:
            missing.append("recovery_operation")
    if kind == "aviz" and any(not x["product_code"] and not x["waste_code"] for x in lines):
        missing.append("lines.product_code")
    data["missing"] = missing
    return data


def _latest(db: Session, t: Transport, kind: str) -> TransportDocument | None:
    return db.execute(
        select(TransportDocument)
        .where(TransportDocument.transport_id == t.id, TransportDocument.kind == kind)
        .order_by(TransportDocument.version.desc())
        .limit(1)
    ).scalar_one_or_none()


def _can_issue(p: Principal) -> bool:
    return any(p.has(c) for c in ISSUE)


def _check_kind(kind: str) -> None:
    if kind not in DOCUMENT_KINDS:
        raise AppError(404, "not_found", "Unknown document")


def _outgoing(t: Transport) -> None:
    if t.direction != "outgoing":
        raise AppError(409, "not_outgoing", "Delivery documents are for outgoing transports")


@router.get("/transports/{transport_id}/documents", response_model=TransportDocs)
def list_documents(
    transport_id: uuid.UUID, p: Principal = Depends(get_active_principal), db: Session = USE_DB
):
    t = visible_transport(db, p, transport_id)
    req = required_kinds(t) if t.direction == "outgoing" else []
    co = company(db)
    docs = []
    for kind in DOCUMENT_KINDS:
        if kind not in req and _latest(db, t, kind) is None:
            continue
        last = _latest(db, t, kind)
        who = db.get(User, last.issued_by) if last else None
        docs.append(
            IssuedDoc(
                kind=kind,
                title=TITLE[kind],
                required=kind in req,
                number=last.number if last else None,
                version=last.version if last else None,
                issued_at=last.issued_at if last else None,
                issued_by=who.full_name if who else None,
                missing=snapshot(db, t, kind)["missing"],
            )
        )
    docs.sort(key=lambda d: req.index(d.kind) if d.kind in req else 99)
    return TransportDocs(
        destination_country=_country(t),
        abroad=_country(t) != "RO",
        can_issue=_can_issue(p) and t.direction == "outgoing" and t.status != "cancelled",
        documents=docs,
        missing_company=[k for k in REQUIRED_COMPANY if not getattr(co, k)],
    )


@router.post("/transports/{transport_id}/documents/{kind}", response_model=IssuedDoc)
def issue_document(
    transport_id: uuid.UUID,
    kind: str,
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
):
    _check_kind(kind)
    if not _can_issue(p):
        raise forbidden("missing_permission", "Missing permission: transport.edit")
    t = visible_transport(db, p, transport_id)
    _outgoing(t)
    if t.status == "cancelled":
        raise AppError(409, "invalid_state", "The transport is cancelled")
    # one at a time per transport, so two people cannot take the same version
    db.execute(select(Transport.id).where(Transport.id == t.id).with_for_update())
    last = _latest(db, t, kind)
    data = snapshot(db, t, kind)
    number = last.number if last else _number(db, kind)
    version = (last.version + 1) if last else 1
    doc = TransportDocument(
        transport_id=t.id,
        kind=kind,
        number=number,
        version=version,
        data=data,
        issued_by=p.user.id,
    )
    db.add(doc)
    db.flush()
    record(
        db,
        actor=p.user,
        action="document.issued",
        entity_type="transport",
        entity_id=str(t.id),
        operation_code=t.code,
        after={"kind": kind, "number": number, "version": version, "missing": data["missing"]},
    )
    return IssuedDoc(
        kind=kind,
        title=TITLE[kind],
        required=kind in required_kinds(t),
        number=number,
        version=version,
        issued_at=doc.issued_at,
        issued_by=p.user.full_name,
        missing=data["missing"],
    )


def _number(db: Session, kind: str) -> str:
    code = next_code(db, PREFIX[kind])
    if kind == "aviz":
        series = company(db).aviz_series
        if series:
            return f"{series} {code.rsplit('-', 1)[-1]}"
    return code


@router.get("/transports/{transport_id}/documents/{kind}/pdf")
def document_pdf(
    transport_id: uuid.UUID,
    kind: str,
    p: Principal = Depends(get_active_principal),
    db: Session = USE_DB,
) -> Response:
    from app.operations.doc_pdf import render

    _check_kind(kind)
    t = visible_transport(db, p, transport_id)
    last = _latest(db, t, kind)
    if last is None:
        raise AppError(404, "not_issued", "This document was not issued yet")
    pdf = render([(kind, last.number, last.version, last.data)])
    return pdf.output_response(f"{t.code}-{kind}.pdf")


@router.get("/transports/{transport_id}/documents-pack.pdf")
def documents_pack(
    transport_id: uuid.UUID, p: Principal = Depends(get_active_principal), db: Session = USE_DB
) -> Response:
    """All issued documents of a transport in one PDF, in the order they are needed."""
    from app.operations.doc_pdf import render

    t = visible_transport(db, p, transport_id)
    order = required_kinds(t) + [k for k in DOCUMENT_KINDS if k not in required_kinds(t)]
    docs = []
    for kind in order:
        last = _latest(db, t, kind)
        if last is not None:
            docs.append((kind, last.number, last.version, last.data))
    if not docs:
        raise AppError(404, "not_issued", "No document was issued yet")
    return render(docs).output_response(f"{t.code}-documente.pdf")


def issued_count(db: Session, transport_id: uuid.UUID) -> int:
    return db.execute(
        select(func.count(func.distinct(TransportDocument.kind))).where(
            TransportDocument.transport_id == transport_id
        )
    ).scalar_one()
