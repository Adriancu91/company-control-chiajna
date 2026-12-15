import uuid

from pydantic import BaseModel, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class MfaVerifyIn(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=8)


class UserMe(BaseModel):
    id: uuid.UUID
    username: str
    full_name: str
    language: str
    mfa_enabled: bool
    must_change_password: bool
    roles: list[str]
    permissions: list[str]


class TokenOut(BaseModel):
    access_token: str | None = None
    token_type: str = "bearer"  # noqa: S105
    expires_in: int | None = None
    mfa_required: bool = False
    mfa_token: str | None = None
    user: UserMe | None = None


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class MfaDisableIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class LanguageIn(BaseModel):
    language: str = Field(pattern="^(ro|en)$")
