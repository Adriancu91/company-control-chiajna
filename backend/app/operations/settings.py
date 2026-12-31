"""Company and work point details, edited by an administrator on the server.

They are printed on delivery documents. The repository only ever holds fictional demo values
(seeded on demo installs); real details are typed in on the server, never committed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.db import USE_DB
from app.core.errors import forbidden
from app.models import OrgSetting
from app.rbac.deps import Principal, get_active_principal, require

router = APIRouter(tags=["settings"])

COMPANY = "company"


class CompanySettings(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    tax_id: str | None = Field(default=None, max_length=32)
    reg_com: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    country: str = Field(default="RO", min_length=2, max_length=2)
    site_name: str | None = Field(default=None, max_length=200)
    site_address: str | None = Field(default=None, max_length=300)
    env_permit: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=120)
    contact_person: str | None = Field(default=None, max_length=200)
    aviz_series: str | None = Field(default=None, max_length=10)
    default_recovery_operation: str | None = Field(default=None, max_length=8)


# what a delivery document cannot do without
REQUIRED_COMPANY = ("name", "tax_id", "address", "site_address", "env_permit")


def company(db: Session) -> CompanySettings:
    row = db.get(OrgSetting, COMPANY)
    return CompanySettings(**(row.value if row else {}))


def save_company(db: Session, value: CompanySettings, actor_id=None) -> CompanySettings:
    row = db.get(OrgSetting, COMPANY)
    data = value.model_dump(mode="json")
    if row is None:
        db.add(OrgSetting(key=COMPANY, value=data, updated_by=actor_id))
    else:
        row.value, row.updated_by = data, actor_id
    db.flush()
    return value


@router.get("/settings/company", response_model=CompanySettings)
def get_company(p: Principal = Depends(get_active_principal), db: Session = USE_DB):
    if not (p.has("settings.manage") or p.has("transport.read") or p.has("site.read")):
        raise forbidden("missing_permission", "Missing permission: settings.manage")
    return company(db)


@router.put("/settings/company", response_model=CompanySettings)
def put_company(
    body: CompanySettings,
    p: Principal = Depends(require("settings.manage")),
    db: Session = USE_DB,
):
    before = company(db).model_dump(mode="json")
    clean = CompanySettings(
        **{
            k: (v.strip() or None) if isinstance(v, str) and k != "country" else v
            for k, v in body.model_dump().items()
        }
    )
    clean.country = body.country.upper()
    save_company(db, clean, p.user.id)
    record(
        db,
        actor=p.user,
        action="settings.company_updated",
        entity_type="settings",
        entity_id=COMPANY,
        before=before,
        after=clean.model_dump(mode="json"),
    )
    return clean
