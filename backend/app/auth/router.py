from datetime import timedelta

import pyotp
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.auth.ratelimit import login_limiter
from app.auth.schemas import (
    ChangePasswordIn,
    LanguageIn,
    LoginIn,
    MfaCodeIn,
    MfaDisableIn,
    MfaSetupOut,
    MfaVerifyIn,
    TokenOut,
    UserMe,
)
from app.auth.service import (
    REFRESH_COOKIE,
    clear_refresh_cookie,
    revoke_all_sessions,
    rotate_refresh,
    start_session,
    user_me,
    verify_totp,
)
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.security import (
    create_token,
    decode_token,
    hash_password,
    now_utc,
    password_needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.models import User
from app.rbac.deps import Principal, get_principal

router = APIRouter(prefix="/auth", tags=["auth"])

CSRF_HEADER = "x-ccc-csrf"


def _invalid_credentials() -> AppError:
    return AppError(401, "invalid_credentials", "Invalid username or password")


def _require_csrf(request: Request) -> None:
    # Custom header cannot be sent cross-site without a CORS preflight.
    if request.headers.get(CSRF_HEADER) != "1":
        raise AppError(403, "csrf_failed", "Missing CSRF header")


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    if not login_limiter.hit(f"ip:{ip}", s.login_rate_per_ip, s.login_rate_window_seconds):
        raise AppError(429, "rate_limited", "Too many login attempts, try again later")

    user = db.execute(
        select(User).where(func.lower(User.username) == body.username.strip().lower())
    ).scalar_one_or_none()
    now = now_utc()
    if user is not None and user.locked_until is not None and user.locked_until > now:
        verify_password(body.password, None)  # equalise timing
        raise AppError(
            423,
            "account_locked",
            "Account temporarily locked",
            locked_until=user.locked_until.isoformat(),
        )

    ok = verify_password(body.password, user.password_hash if user else None)
    if not ok or user is None:
        if user is not None:
            user.failed_login_count += 1
            if user.failed_login_count >= s.login_max_failures:
                user.locked_until = now + timedelta(minutes=s.login_lock_minutes)
                user.failed_login_count = 0
                record(
                    db,
                    actor=None,
                    action="auth.account_locked",
                    entity_type="user",
                    entity_id=str(user.id),
                )
            record(
                db,
                actor=None,
                action="auth.login_failed",
                entity_type="user",
                entity_id=str(user.id),
            )
            db.commit()
        raise _invalid_credentials()

    if user.status != "active":
        record(
            db,
            actor=None,
            action="auth.login_suspended",
            entity_type="user",
            entity_id=str(user.id),
        )
        db.commit()
        raise AppError(403, "account_suspended", "Account suspended")

    user.failed_login_count = 0
    user.locked_until = None
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)

    if user.mfa_enabled:
        token = create_token(str(user.id), "mfa", s.mfa_token_minutes)
        return TokenOut(mfa_required=True, mfa_token=token)

    out = start_session(db, user, request, response)
    record(db, actor=user, action="auth.login", entity_type="user", entity_id=str(user.id))
    return out


@router.post("/mfa/verify", response_model=TokenOut)
def mfa_verify(
    body: MfaVerifyIn, request: Request, response: Response, db: Session = Depends(get_db)
):
    s = get_settings()
    ip = request.client.host if request.client else "unknown"
    if not login_limiter.hit(f"ip:{ip}", s.login_rate_per_ip, s.login_rate_window_seconds):
        raise AppError(429, "rate_limited", "Too many attempts, try again later")
    data = decode_token(body.mfa_token, "mfa")
    if not data:
        raise AppError(401, "mfa_token_invalid", "MFA step expired, log in again")
    user = db.get(User, data["sub"])
    if user is None or user.status != "active" or not user.mfa_enabled:
        raise AppError(401, "mfa_token_invalid", "MFA step expired, log in again")
    if not verify_totp(user, body.code):
        record(db, actor=None, action="auth.mfa_failed", entity_type="user", entity_id=str(user.id))
        db.commit()
        raise AppError(401, "mfa_code_invalid", "Invalid code")
    out = start_session(db, user, request, response)
    record(
        db,
        actor=user,
        action="auth.login",
        entity_type="user",
        entity_id=str(user.id),
        after={"mfa": True},
    )
    return out


@router.post("/refresh", response_model=TokenOut)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    _require_csrf(request)
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise AppError(401, "not_authenticated", "No session")
    result = rotate_refresh(db, raw, response)
    if result is None:
        db.commit()  # persist a possible reuse-revocation
        clear_refresh_cookie(response)
        raise AppError(401, "session_revoked", "Session expired")
    return result[1]


@router.post("/logout", status_code=204)
def logout(
    response: Response, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    p.session.revoked_at = now_utc()
    p.session.revoke_reason = "logout"
    record(db, actor=p.user, action="auth.logout", entity_type="user", entity_id=str(p.user.id))
    clear_refresh_cookie(response)
    response.status_code = 204
    return None


@router.get("/me", response_model=UserMe)
def me(p: Principal = Depends(get_principal)):
    return user_me(p.user)


@router.post("/language", response_model=UserMe)
def set_language(
    body: LanguageIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    p.user.language = body.language
    return user_me(p.user)


@router.post("/password", status_code=204)
def change_password(
    body: ChangePasswordIn,
    response: Response,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    if not verify_password(body.current_password, p.user.password_hash):
        raise AppError(400, "invalid_current_password", "Current password is incorrect")
    problem = validate_password_strength(body.new_password)
    if problem:
        raise AppError(400, problem, "New password does not meet the policy")
    if verify_password(body.new_password, p.user.password_hash):
        raise AppError(400, "password_reused", "New password must differ from the current one")
    p.user.password_hash = hash_password(body.new_password)
    p.user.must_change_password = False
    p.user.version += 1
    # Revoke every other session; keep the current one.
    from sqlalchemy import update

    from app.models import AuthSession

    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == p.user.id,
            AuthSession.id != p.session.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=now_utc(), revoke_reason="password_changed")
    )
    record(
        db,
        actor=p.user,
        action="auth.password_changed",
        entity_type="user",
        entity_id=str(p.user.id),
    )
    response.status_code = 204
    return None


@router.post("/mfa/setup", response_model=MfaSetupOut)
def mfa_setup(p: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    if p.user.mfa_enabled:
        raise AppError(409, "mfa_already_enabled", "MFA already enabled")
    secret = pyotp.random_base32()
    p.user.mfa_secret = secret
    p.user.mfa_last_counter = None
    uri = pyotp.TOTP(secret).provisioning_uri(
        name=p.user.username, issuer_name="Company Control Chiajna"
    )
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


@router.post("/mfa/enable", response_model=UserMe)
def mfa_enable(
    body: MfaCodeIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    if p.user.mfa_enabled:
        raise AppError(409, "mfa_already_enabled", "MFA already enabled")
    if not p.user.mfa_secret or not verify_totp(p.user, body.code):
        raise AppError(400, "mfa_code_invalid", "Invalid code")
    p.user.mfa_enabled = True
    record(
        db, actor=p.user, action="auth.mfa_enabled", entity_type="user", entity_id=str(p.user.id)
    )
    return user_me(p.user)


@router.post("/mfa/disable", response_model=UserMe)
def mfa_disable(
    body: MfaDisableIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
):
    if not verify_password(body.password, p.user.password_hash):
        raise AppError(400, "invalid_current_password", "Password is incorrect")
    p.user.mfa_enabled = False
    p.user.mfa_secret = None
    p.user.mfa_last_counter = None
    record(
        db, actor=p.user, action="auth.mfa_disabled", entity_type="user", entity_id=str(p.user.id)
    )
    return user_me(p.user)


__all__ = ["router", "revoke_all_sessions"]
