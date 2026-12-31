from datetime import timedelta

import pyotp
from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.schemas import TokenOut, UserMe
from app.core.config import get_settings
from app.core.security import create_token, new_refresh_token, now_utc, sha256_hex
from app.models import AuthSession, User
from app.rbac.service import effective_permissions

REFRESH_COOKIE = "ccc_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def user_me(user: User) -> UserMe:
    return UserMe(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        language=user.language,
        mfa_enabled=user.mfa_enabled,
        must_change_password=user.must_change_password,
        roles=sorted(r.code for r in user.roles),
        permissions=sorted(effective_permissions(user)),
    )


def set_refresh_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=s.refresh_token_days * 86400,
        httponly=True,
        secure=s.cookie_secure,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
        domain=s.cookie_domain,
    )


def clear_refresh_cookie(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(
        REFRESH_COOKIE,
        path=REFRESH_COOKIE_PATH,
        domain=s.cookie_domain,
        secure=s.cookie_secure,
        httponly=True,
        samesite="strict",
    )


def start_session(db: Session, user: User, request: Request, response: Response) -> TokenOut:
    s = get_settings()
    raw = new_refresh_token()
    sess = AuthSession(
        user_id=user.id,
        refresh_token_hash=sha256_hex(raw),
        user_agent=(request.headers.get("user-agent") or "")[:255] or None,
        ip=request.client.host if request.client else None,
        expires_at=now_utc() + timedelta(days=s.refresh_token_days),
    )
    db.add(sess)
    db.flush()
    user.last_login_at = now_utc()
    set_refresh_cookie(response, raw)
    return issue_access(user, sess)


def issue_access(user: User, sess: AuthSession) -> TokenOut:
    s = get_settings()
    token = create_token(str(user.id), "access", s.access_token_minutes, sid=str(sess.id))
    return TokenOut(access_token=token, expires_in=s.access_token_minutes * 60, user=user_me(user))


def revoke_all_sessions(db: Session, user: User, reason: str) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now_utc(), revoke_reason=reason)
    )


REFRESH_REUSE_GRACE_SECONDS = 30


def rotate_refresh(db: Session, raw: str, response: Response) -> tuple[User, TokenOut] | None:
    h = sha256_hex(raw)
    sess = db.execute(
        select(AuthSession).where(AuthSession.refresh_token_hash == h, AuthSession.kind == "app")
    ).scalar_one_or_none()
    if sess is None:
        old = db.execute(
            select(AuthSession)
            .where(AuthSession.previous_token_hash == h, AuthSession.kind == "app")
            .with_for_update()
        ).scalar_one_or_none()
        if old is None:
            return None
        # The previous token, presented again within a few seconds of its rotation, is a
        # lost response (page reload or dropped connection while refreshing), not theft:
        # rotate again. Later reuse is treated as theft and revokes the whole family.
        grace = timedelta(seconds=REFRESH_REUSE_GRACE_SECONDS)
        if old.revoked_at is None and old.last_used_at >= now_utc() - grace:
            sess = old
        else:
            user = db.get(User, old.user_id)
            if user:
                revoke_all_sessions(db, user, "refresh_token_reuse")
            return None
    if sess.revoked_at is not None or sess.expires_at <= now_utc():
        return None
    user = db.get(User, sess.user_id)
    if user is None or user.status != "active":
        return None
    new_raw = new_refresh_token()
    if sess.refresh_token_hash == h:
        # Normal rotation. A grace re-rotation keeps the original time, so the window
        # cannot be stretched by presenting the old token again and again.
        sess.previous_token_hash = h
        sess.last_used_at = now_utc()
    sess.refresh_token_hash = sha256_hex(new_raw)
    set_refresh_cookie(response, new_raw)
    return user, issue_access(user, sess)


def verify_totp(user: User, code: str) -> bool:
    if not user.mfa_secret:
        return False
    totp = pyotp.TOTP(user.mfa_secret)
    now = now_utc()
    for offset in (-1, 0, 1):
        at = now + timedelta(seconds=30 * offset)
        counter = totp.timecode(at)
        if totp.at(at) == code.strip():
            if user.mfa_last_counter is not None and counter <= user.mfa_last_counter:
                return False  # replayed code
            user.mfa_last_counter = counter
            return True
    return False
