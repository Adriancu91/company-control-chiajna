"""Sign-in for the administrator's own Claude app (OAuth 2.1, authorization code + PKCE).

Claude connects with the administrator's Claude subscription; the company pays for no API and
keeps no Anthropic key. The person signs in to this app as usual (password, two-step code) and
agrees on the page /conector-claude. Only Claude's own callback addresses are accepted, so a
code can never be sent anywhere else. Every connection is a revocable session.
"""

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError, not_found
from app.core.security import create_token, decode_token, new_refresh_token, now_utc, sha256_hex
from app.models import AuthSession, ConnectorCode, User
from app.rbac.deps import Principal, require
from app.rbac.service import effective_permissions

MCP_PATH = "/api/mcp"
SCOPE = "control"
CLIENT_ID = "claude"
# Claude's hosted apps (web, desktop, phone) all return here; nothing else may receive a code.
REDIRECT_URIS = (
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
)
CODE_MINUTES = 5
REUSE_GRACE_SECONDS = 30
# Administrators only: the same permission that opens the app's settings.
PERMISSION = "settings.manage"

oauth_router = APIRouter(tags=["connector"], include_in_schema=False)
router = APIRouter(prefix="/connector", tags=["connector"])


def base_url(request: Request) -> str:
    return f"{request.url.scheme}://{request.url.netloc}"


def _oauth_error(code: str, detail: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": code, "error_description": detail}, status_code=status)


# ---------------------------------------------------------------- discovery


@oauth_router.get("/.well-known/oauth-protected-resource")
@oauth_router.get("/.well-known/oauth-protected-resource" + MCP_PATH)
def resource_metadata(request: Request) -> dict[str, Any]:
    base = base_url(request)
    return {
        "resource": base + MCP_PATH,
        "authorization_servers": [base],
        "scopes_supported": [SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "Company Control",
    }


@oauth_router.get("/.well-known/oauth-authorization-server")
def server_metadata(request: Request) -> dict[str, Any]:
    base = base_url(request)
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/conector-claude",
        "token_endpoint": f"{base}/api/oauth/token",
        "registration_endpoint": f"{base}/api/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": [SCOPE],
        "authorization_response_iss_parameter_supported": True,
    }


class RegisterIn(BaseModel):
    redirect_uris: list[str] = Field(min_length=1, max_length=10)


@oauth_router.post("/api/oauth/register", status_code=201)
def register(body: RegisterIn) -> Any:
    """Dynamic registration. There is one public client, Claude, so nothing is stored."""
    if any(u not in REDIRECT_URIS for u in body.redirect_uris):
        return _oauth_error("invalid_redirect_uri", "Only the Claude app may connect here")
    return {
        "client_id": CLIENT_ID,
        "client_name": "Claude",
        "redirect_uris": body.redirect_uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": SCOPE,
    }


# ---------------------------------------------------------------- consent (called by the PWA)


class AuthorizeIn(BaseModel):
    client_id: str = Field(max_length=255)
    redirect_uri: str = Field(max_length=255)
    code_challenge: str = Field(max_length=128)
    code_challenge_method: str = Field(max_length=10)
    state: str | None = Field(default=None, max_length=4096)
    resource: str | None = Field(default=None, max_length=255)


class AuthorizeOut(BaseModel):
    redirect_to: str


class Connection(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime


class ConnectorInfo(BaseModel):
    url: str
    connections: list[Connection]


@router.post("/authorize", response_model=AuthorizeOut)
def authorize(
    body: AuthorizeIn,
    request: Request,
    p: Principal = Depends(require(PERMISSION)),
    db: Session = USE_DB,
):
    base = base_url(request)
    if (
        body.client_id != CLIENT_ID
        or body.redirect_uri not in REDIRECT_URIS
        or body.code_challenge_method != "S256"
        or not re.fullmatch(r"[A-Za-z0-9_-]{43}", body.code_challenge)
        or (body.resource and body.resource.rstrip("/") not in (base, base + MCP_PATH))
    ):
        raise AppError(400, "connector_request_invalid", "Not a valid request from Claude")
    db.execute(
        delete(ConnectorCode).where(ConnectorCode.expires_at < now_utc() - timedelta(days=1))
    )
    code = secrets.token_urlsafe(32)
    db.add(
        ConnectorCode(
            code_hash=sha256_hex(code),
            user_id=p.user.id,
            redirect_uri=body.redirect_uri,
            code_challenge=body.code_challenge,
            expires_at=now_utc() + timedelta(minutes=CODE_MINUTES),
        )
    )
    query = {"code": code, "iss": base}
    if body.state is not None:
        query["state"] = body.state
    return AuthorizeOut(redirect_to=f"{body.redirect_uri}?{urlencode(query)}")


def _active(user_id: uuid.UUID) -> Any:
    return (
        select(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.kind == "connector",
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now_utc(),
        )
        .order_by(AuthSession.created_at.desc())
    )


@router.get("", response_model=ConnectorInfo)
def info(request: Request, p: Principal = Depends(require(PERMISSION)), db: Session = USE_DB):
    return ConnectorInfo(
        url=base_url(request) + MCP_PATH,
        connections=[
            Connection(id=s.id, created_at=s.created_at, last_used_at=s.last_used_at)
            for s in db.execute(_active(p.user.id)).scalars()
        ],
    )


@router.delete("/{session_id}", status_code=204)
def disconnect(
    session_id: uuid.UUID, p: Principal = Depends(require(PERMISSION)), db: Session = USE_DB
):
    s = db.execute(_active(p.user.id).where(AuthSession.id == session_id)).scalar_one_or_none()
    if s is None:
        raise not_found("connection")
    s.revoked_at, s.revoke_reason = now_utc(), "disconnected"
    record(
        db,
        actor=p.user,
        action="connector.disconnected",
        entity_type="user",
        entity_id=str(p.user.id),
    )


# ---------------------------------------------------------------- tokens (called by Claude)


def allowed(user: User | None) -> bool:
    return (
        user is not None
        and user.status == "active"
        and not user.must_change_password
        and PERMISSION in effective_permissions(user)
    )


def _tokens(sess: AuthSession, refresh: str) -> JSONResponse:
    minutes = get_settings().connector_token_minutes
    return JSONResponse(
        {
            "access_token": create_token(str(sess.user_id), "connector", minutes, sid=str(sess.id)),
            "token_type": "Bearer",
            "expires_in": minutes * 60,
            "refresh_token": refresh,
            "scope": SCOPE,
        },
        headers={"Cache-Control": "no-store"},
    )


def _expiry() -> datetime:
    return now_utc() + timedelta(days=get_settings().connector_days)


def _pkce_ok(verifier: str, challenge: str) -> bool:
    digest = hashlib.sha256(verifier.encode()).digest()
    return hmac.compare_digest(base64.urlsafe_b64encode(digest).rstrip(b"=").decode(), challenge)


@oauth_router.post("/api/oauth/token")
def token(
    request: Request,
    grant_type: str = Form(max_length=40),
    client_id: str = Form(default=CLIENT_ID, max_length=255),
    code: str = Form(default="", max_length=255),
    redirect_uri: str = Form(default="", max_length=255),
    code_verifier: str = Form(default="", max_length=128),
    refresh_token: str = Form(default="", max_length=255),
    db: Session = USE_DB,
):
    # Errors are returned, not raised: a revocation made here must be committed.
    if client_id != CLIENT_ID:
        return _oauth_error("invalid_client", "Unknown client", 401)
    if grant_type == "authorization_code":
        return _exchange(db, request, code, redirect_uri, code_verifier)
    if grant_type == "refresh_token":
        return _refresh(db, refresh_token)
    return _oauth_error("unsupported_grant_type", "Use authorization_code or refresh_token")


def _exchange(
    db: Session, request: Request, code: str, redirect_uri: str, verifier: str
) -> JSONResponse:
    bad = _oauth_error("invalid_grant", "The code is wrong, used or expired")
    row = db.execute(
        select(ConnectorCode).where(ConnectorCode.code_hash == sha256_hex(code)).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        return bad
    if row.session_id is not None:  # the same code twice: someone copied it
        old = db.get(AuthSession, row.session_id)
        if old is not None and old.revoked_at is None:
            old.revoked_at, old.revoke_reason = now_utc(), "code_reuse"
        return bad
    if (
        row.expires_at <= now_utc()
        or row.redirect_uri != redirect_uri
        or not _pkce_ok(verifier, row.code_challenge)
    ):
        return bad
    user = db.get(User, row.user_id)
    if user is None or not allowed(user):
        return bad
    raw = new_refresh_token()
    sess = AuthSession(
        user_id=user.id,
        kind="connector",
        refresh_token_hash=sha256_hex(raw),
        user_agent="Claude",
        ip=request.client.host if request.client else None,
        expires_at=_expiry(),
    )
    db.add(sess)
    db.flush()
    row.session_id = sess.id
    record(
        db,
        actor=user,
        action="connector.connected",
        entity_type="user",
        entity_id=str(user.id),
    )
    return _tokens(sess, raw)


def _refresh(db: Session, raw: str) -> JSONResponse:
    bad = _oauth_error("invalid_grant", "Connect Claude again")
    h = sha256_hex(raw)
    sess = db.execute(
        select(AuthSession)
        .where(
            AuthSession.kind == "connector",
            or_(AuthSession.refresh_token_hash == h, AuthSession.previous_token_hash == h),
        )
        .with_for_update()
    ).scalar_one_or_none()
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now_utc():
        return bad
    if not allowed(db.get(User, sess.user_id)):
        return bad
    if sess.refresh_token_hash == h:
        sess.previous_token_hash = h
        sess.last_used_at = now_utc()
        sess.expires_at = _expiry()
    elif sess.last_used_at < now_utc() - timedelta(seconds=REUSE_GRACE_SECONDS):
        # an old token long after its replacement: stolen, close the connection
        sess.revoked_at, sess.revoke_reason = now_utc(), "refresh_token_reuse"
        return bad
    new_raw = new_refresh_token()
    sess.refresh_token_hash = sha256_hex(new_raw)
    return _tokens(sess, new_raw)


def connector_session(db: Session, authorization: str) -> tuple[AuthSession, User] | None:
    """The live connection behind a bearer token, or None."""
    if not authorization.lower().startswith("bearer "):
        return None
    data = decode_token(authorization[7:].strip(), "connector")
    if not data:
        return None
    sess = db.get(AuthSession, data.get("sid"))
    if (
        sess is None
        or sess.kind != "connector"
        or sess.revoked_at is not None
        or sess.expires_at <= now_utc()
    ):
        return None
    user = db.get(User, sess.user_id)
    if user is None or not allowed(user):
        return None
    return sess, user
