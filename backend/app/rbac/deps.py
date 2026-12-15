from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError, forbidden
from app.core.security import decode_token, now_utc
from app.models import AuthSession, User
from app.rbac.service import effective_permissions


@dataclass
class Principal:
    user: User
    session: AuthSession
    permissions: set[str]

    def has(self, code: str) -> bool:
        return code in self.permissions


def _unauthorized(code: str = "not_authenticated") -> AppError:
    return AppError(401, code, "Authentication required")


def get_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise _unauthorized()
    data = decode_token(auth[7:].strip(), "access")
    if not data:
        raise _unauthorized("invalid_token")
    sess = db.get(AuthSession, data.get("sid"))
    if sess is None or sess.revoked_at is not None or sess.expires_at <= now_utc():
        raise _unauthorized("session_revoked")
    user = db.get(User, sess.user_id)
    if user is None or str(user.id) != data.get("sub"):
        raise _unauthorized("invalid_token")
    if user.status != "active":
        raise _unauthorized("account_suspended")
    return Principal(user=user, session=sess, permissions=effective_permissions(user))


def get_active_principal(p: Principal = Depends(get_principal)) -> Principal:
    """Principal that is not blocked by a pending password change."""
    if p.user.must_change_password:
        raise forbidden("password_change_required", "Password change required")
    return p


def require(*codes: str) -> Callable[..., Principal]:
    def dep(p: Principal = Depends(get_active_principal)) -> Principal:
        missing = [c for c in codes if not p.has(c)]
        if missing:
            raise forbidden("missing_permission", f"Missing permission: {', '.join(missing)}")
        return p

    return dep


def ensure_not_self(actor: User, *other_user_ids: object, code: str = "self_approval") -> None:
    """Separation of duties: the actor may not act on an operation they created/requested."""
    if any(str(actor.id) == str(o) for o in other_user_ids if o is not None):
        raise forbidden(code, "You cannot approve or verify your own operation")
