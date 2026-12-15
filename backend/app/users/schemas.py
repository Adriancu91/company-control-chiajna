import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RoleRef(BaseModel):
    id: uuid.UUID
    code: str
    name_ro: str
    name_en: str


class OverrideItem(BaseModel):
    permission: str
    effect: Literal["grant", "deny"]
    reason: str | None = Field(default=None, max_length=255)


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    email: str | None
    phone: str | None
    language: str
    status: str
    mfa_enabled: bool
    must_change_password: bool
    last_login_at: datetime | None
    locked_until: datetime | None
    roles: list[RoleRef]
    overrides: list[OverrideItem]
    effective_permissions: list[str]
    version: int


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    language: Literal["ro", "en"] = "ro"
    role_codes: list[str] = Field(default_factory=list)
    temporary_password: str = Field(min_length=1, max_length=256)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    language: Literal["ro", "en"] | None = None
    version: int


class UserRolesIn(BaseModel):
    role_codes: list[str]


class UserOverridesIn(BaseModel):
    overrides: list[OverrideItem]


class ResetPasswordIn(BaseModel):
    temporary_password: str = Field(min_length=1, max_length=256)


class PermissionOut(BaseModel):
    code: str
    module: str
    description_ro: str
    description_en: str


class RoleOut(BaseModel):
    id: uuid.UUID
    code: str
    name_ro: str
    name_en: str
    is_system: bool
    permissions: list[str]
    user_count: int
    version: int


class RoleCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    name_ro: str = Field(min_length=2, max_length=120)
    name_en: str = Field(min_length=2, max_length=120)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name_ro: str | None = Field(default=None, min_length=2, max_length=120)
    name_en: str | None = Field(default=None, min_length=2, max_length=120)
    permissions: list[str] | None = None
    version: int
