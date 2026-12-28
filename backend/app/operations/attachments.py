"""Photos and documents attached to operations. Originals are stored write-once."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError, forbidden, not_found
from app.models import Attachment, Incident, User
from app.operations.common import idempotent
from app.operations.schemas import AttachmentOut
from app.rbac.deps import Principal, require
from app.storage.base import StorageError, get_storage, new_key
from app.storage.validation import ALLOWED, detect_type

router = APIRouter(tags=["attachments"])

PURPOSES = {
    "seal_installed",
    "seal_origin",
    "seal_destination",
    "document",
    "ticket_origin",
    "ticket_destination",
    "cargo_photo",
    "incident",
    "removal_before",
    "removal_gate",
    "reception_ticket",
    "reception_photo",
    "treatment_photo",
    # load sheets and receptions: weighbridge displays, plate, driver's papers, seal
    "load_tare",
    "load_gross",
    "plate_photo",
    "driver_docs",
    "seal_photo",
    # gate (Phase 5B): ID card (visitors only), plate and cargo space at entry and exit
    "visit_id_card",
    "visit_plate_in",
    "visit_cargo_in",
    "visit_plate_out",
    "visit_cargo_out",
    "other",
}
VISIT_PHOTOS = {
    "visit_id_card",
    "visit_plate_in",
    "visit_cargo_in",
    "visit_plate_out",
    "visit_cargo_out",
}
IMAGE_ONLY = {
    "seal_installed",
    "seal_origin",
    "seal_destination",
    "removal_before",
    "removal_gate",
    *VISIT_PHOTOS,
}


def attachment_out(db: Session, a: Attachment) -> AttachmentOut:
    u = db.get(User, a.uploaded_by)
    return AttachmentOut(
        id=a.id,
        entity_type=a.entity_type,
        entity_id=a.entity_id,
        purpose=a.purpose,
        mime_type=a.mime_type,
        size_bytes=a.size_bytes,
        sha256=a.sha256,
        original_filename=a.original_filename,
        uploaded_by=a.uploaded_by,
        uploaded_by_name=u.full_name if u else None,
        uploaded_at=a.uploaded_at,
        client_captured_at=a.client_captured_at,
    )


def _check_entity(db: Session, p: Principal, entity_type: str, entity_id: uuid.UUID) -> None:
    from app.operations.incidents import can_see_incident
    from app.operations.transports import visible_transport

    if entity_type == "transport":
        visible_transport(db, p, entity_id)
    elif entity_type == "incident":
        inc = db.get(Incident, entity_id)
        if inc is None or not can_see_incident(db, p, inc):
            raise not_found("incident")
    elif entity_type == "removal":
        from app.operations.removals import visible_removal

        visible_removal(db, p, entity_id)
    elif entity_type == "visit":
        from app.operations.gate import can_see_visit

        if not can_see_visit(db, p, entity_id):
            raise not_found("visit")
    elif entity_type in ("reception", "treatment"):
        from app.models import Reception, TreatmentOp

        model = Reception if entity_type == "reception" else TreatmentOp
        if not (p.has("stock.read") or p.has("site.read") or p.has("reception.manage")):
            raise not_found(entity_type)
        if db.get(model, entity_id) is None:
            raise not_found(entity_type)
    else:
        raise AppError(422, "validation_error", "Unknown entity type")


@router.post("/attachments", response_model=AttachmentOut, status_code=201)
def upload(
    request: Request,
    file: UploadFile = File(...),
    entity_type: str = Form(..., max_length=32),
    entity_id: uuid.UUID = Form(...),
    purpose: str = Form(..., max_length=32),
    client_sha256: str | None = Form(default=None, max_length=64),
    client_captured_at: datetime | None = Form(default=None),
    p: Principal = Depends(require("attachment.upload")),
    db: Session = USE_DB,
):
    if purpose not in PURPOSES:
        raise AppError(422, "validation_error", "Unknown purpose")
    if (entity_type == "visit") != (purpose in VISIT_PHOTOS):
        raise AppError(422, "validation_error", "Purpose does not match the entity")
    _check_entity(db, p, entity_type, entity_id)
    body = {
        "entity_type": entity_type,
        "entity_id": str(entity_id),
        "purpose": purpose,
        "client_sha256": client_sha256,
    }

    def run():
        head = file.file.read(4096)
        file.file.seek(0)
        kind = detect_type(head)
        if kind is None:
            raise AppError(415, "file_type_not_allowed", "Only JPEG, PNG, HEIC, PDF or XLSX")
        mime, ext = ALLOWED[kind]
        if purpose in IMAGE_ONLY and not mime.startswith("image/"):
            raise AppError(415, "photo_required", "A photo is required")
        settings = get_settings()
        storage = get_storage(settings)
        key = new_key(f"{entity_type}/{entity_id}", ext)
        try:
            stored = storage.put(key, file.file, mime)
        except StorageError as e:
            if "too large" in str(e):
                raise AppError(413, "file_too_large", "File too large") from e
            raise
        if client_sha256 and client_sha256.lower() != stored.sha256:
            # The phone and the server disagree: the copy queued on the phone must be kept.
            raise AppError(422, "checksum_mismatch", "File changed in transit; it will be resent")
        a = Attachment(
            entity_type=entity_type,
            entity_id=entity_id,
            purpose=purpose,
            storage_backend=storage.name,
            storage_key=stored.key,
            original_filename=(file.filename or "")[:255] or None,
            mime_type=mime,
            size_bytes=stored.size,
            sha256=stored.sha256,
            client_sha256=client_sha256,
            uploaded_by=p.user.id,
            client_captured_at=client_captured_at,
        )
        db.add(a)
        db.flush()
        record(
            db,
            actor=p.user,
            action="attachment.uploaded",
            entity_type=entity_type,
            entity_id=str(entity_id),
            after={"attachment": str(a.id), "purpose": purpose, "sha256": a.sha256},
        )
        return attachment_out(db, a)

    return idempotent(request, db, p.user, body, run, 201)


@router.get("/attachments/{attachment_id}/content")
def download(
    attachment_id: uuid.UUID,
    p: Principal = Depends(require("attachment.read")),
    db: Session = USE_DB,
):
    a = db.get(Attachment, attachment_id)
    if a is None:
        raise not_found("attachment")
    _check_entity(db, p, a.entity_type, a.entity_id)
    if a.purpose == "visit_id_card" and not p.has("visitor.read_id"):
        raise forbidden("missing_permission", "Missing permission: visitor.read_id")
    stream = get_storage(get_settings()).open(a.storage_key)

    def chunks():
        with stream:
            while block := stream.read(256 * 1024):
                yield block

    return StreamingResponse(
        chunks(),
        media_type=a.mime_type,
        headers={
            "Content-Disposition": "inline",
            "Content-Length": str(a.size_bytes),
            "Cache-Control": "private, max-age=3600",
        },
    )
