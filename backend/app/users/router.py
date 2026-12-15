import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.auth.service import revoke_all_sessions
from app.core.db import get_db
from app.core.errors import AppError, not_found
from app.core.security import hash_password, validate_password_strength
from app.models import Permission, Role, User, UserRole
from app.rbac.catalog import PERMISSION_CODES
from app.rbac.deps import Principal, require
from app.rbac.service import (
    admin_guard_ok,
    effective_permissions,
    set_role_permissions,
    set_user_overrides,
)
from app.users.schemas import (
    OverrideItem,
    PermissionOut,
    ResetPasswordIn,
    RoleCreate,
    RoleOut,
    RoleRef,
    RoleUpdate,
    UserCreate,
    UserOut,
    UserOverridesIn,
    UserRolesIn,
    UserUpdate,
)

router = APIRouter(tags=["users"])


def _user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id,
        username=u.username,
        full_name=u.full_name,
        email=u.email,
        phone=u.phone,
        language=u.language,
        status=u.status,
        mfa_enabled=u.mfa_enabled,
        must_change_password=u.must_change_password,
        last_login_at=u.last_login_at,
        locked_until=u.locked_until,
        roles=[
            RoleRef(id=r.id, code=r.code, name_ro=r.name_ro, name_en=r.name_en)
            for r in sorted(u.roles, key=lambda r: r.code)
        ],
        overrides=[
            OverrideItem(permission=o.permission.code, effect=o.effect, reason=o.reason)
            for o in sorted(u.overrides, key=lambda o: o.permission.code)
        ],
        effective_permissions=sorted(effective_permissions(u)),
        version=u.version,
    )


def _snapshot(u: User) -> dict:
    return {
        "username": u.username,
        "full_name": u.full_name,
        "email": u.email,
        "phone": u.phone,
        "language": u.language,
        "status": u.status,
        "roles": sorted(r.code for r in u.roles),
        "overrides": sorted(f"{o.effect}:{o.permission.code}" for o in u.overrides),
    }


def _get_user(db: Session, user_id: uuid.UUID) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise not_found("user")
    return u


def _roles_by_code(db: Session, codes: list[str]) -> list[Role]:
    roles = list(db.execute(select(Role).where(Role.code.in_(codes))).scalars())
    missing = set(codes) - {r.code for r in roles}
    if missing:
        raise AppError(400, "unknown_role", f"Unknown roles: {', '.join(sorted(missing))}")
    return roles


def _check_admin_guard(db: Session) -> None:
    db.flush()
    db.expire_all()
    if not admin_guard_ok(db):
        raise AppError(
            409, "last_admin", "At least one active user must keep user and role administration"
        )


def _check_version(entity_version: int, given: int) -> None:
    if entity_version != given:
        raise AppError(
            409,
            "version_conflict",
            "The record was changed by someone else",
            current_version=entity_version,
        )


# ---------- Users ----------


@router.get("/users", response_model=list[UserOut])
def list_users(
    q: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None, pattern="^(active|suspended)$"),
    p: Principal = Depends(require("user.read")),
    db: Session = Depends(get_db),
):
    stmt = select(User).order_by(User.full_name)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(func.lower(User.username).like(like), func.lower(User.full_name).like(like))
        )
    if status:
        stmt = stmt.where(User.status == status)
    return [_user_out(u) for u in db.execute(stmt).scalars()]


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(
    user_id: uuid.UUID, p: Principal = Depends(require("user.read")), db: Session = Depends(get_db)
):
    return _user_out(_get_user(db, user_id))


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(
    body: UserCreate, p: Principal = Depends(require("user.manage")), db: Session = Depends(get_db)
):
    if db.execute(select(User).where(func.lower(User.username) == body.username.lower())).first():
        raise AppError(409, "username_taken", "Username already exists")
    problem = validate_password_strength(body.temporary_password)
    if problem:
        raise AppError(400, problem, "Temporary password does not meet the policy")
    roles = _roles_by_code(db, body.role_codes)
    u = User(
        username=body.username,
        full_name=body.full_name,
        email=body.email,
        phone=body.phone,
        language=body.language,
        password_hash=hash_password(body.temporary_password),
        must_change_password=True,
        created_by=p.user.id,
    )
    db.add(u)
    db.flush()
    for r in roles:
        db.add(UserRole(user_id=u.id, role_id=r.id, assigned_by=p.user.id))
    db.flush()
    db.refresh(u)
    record(
        db,
        actor=p.user,
        action="user.created",
        entity_type="user",
        entity_id=str(u.id),
        after=_snapshot(u),
    )
    return _user_out(u)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    p: Principal = Depends(require("user.manage")),
    db: Session = Depends(get_db),
):
    u = _get_user(db, user_id)
    _check_version(u.version, body.version)
    before = _snapshot(u)
    data = body.model_dump(exclude_unset=True, exclude={"version"})
    for k, v in data.items():
        setattr(u, k, v)
    u.version += 1
    record(
        db,
        actor=p.user,
        action="user.updated",
        entity_type="user",
        entity_id=str(u.id),
        before=before,
        after=_snapshot(u),
    )
    return _user_out(u)


@router.put("/users/{user_id}/roles", response_model=UserOut)
def set_user_roles(
    user_id: uuid.UUID,
    body: UserRolesIn,
    p: Principal = Depends(require("user.manage", "role.manage")),
    db: Session = Depends(get_db),
):
    u = _get_user(db, user_id)
    before = _snapshot(u)
    roles = _roles_by_code(db, body.role_codes)
    db.query(UserRole).filter(UserRole.user_id == u.id).delete()
    for r in roles:
        db.add(UserRole(user_id=u.id, role_id=r.id, assigned_by=p.user.id))
    _check_admin_guard(db)
    u = _get_user(db, user_id)
    u.version += 1
    record(
        db,
        actor=p.user,
        action="user.roles_changed",
        entity_type="user",
        entity_id=str(u.id),
        before=before,
        after=_snapshot(u),
    )
    return _user_out(u)


@router.put("/users/{user_id}/overrides", response_model=UserOut)
def set_overrides(
    user_id: uuid.UUID,
    body: UserOverridesIn,
    p: Principal = Depends(require("user.manage", "role.manage")),
    db: Session = Depends(get_db),
):
    u = _get_user(db, user_id)
    before = _snapshot(u)
    unknown = {o.permission for o in body.overrides} - PERMISSION_CODES
    if unknown:
        raise AppError(400, "unknown_permission", f"Unknown: {', '.join(sorted(unknown))}")
    set_user_overrides(
        db, u, {o.permission: (o.effect, o.reason) for o in body.overrides}, p.user.id
    )
    _check_admin_guard(db)
    u = _get_user(db, user_id)
    u.version += 1
    record(
        db,
        actor=p.user,
        action="user.overrides_changed",
        entity_type="user",
        entity_id=str(u.id),
        before=before,
        after=_snapshot(u),
    )
    return _user_out(u)


@router.post("/users/{user_id}/suspend", response_model=UserOut)
def suspend_user(
    user_id: uuid.UUID,
    p: Principal = Depends(require("user.manage")),
    db: Session = Depends(get_db),
):
    u = _get_user(db, user_id)
    if u.id == p.user.id:
        raise AppError(409, "cannot_suspend_self", "You cannot suspend your own account")
    before = _snapshot(u)
    u.status = "suspended"
    u.version += 1
    revoke_all_sessions(db, u, "suspended")
    _check_admin_guard(db)
    u = _get_user(db, user_id)
    record(
        db,
        actor=p.user,
        action="user.suspended",
        entity_type="user",
        entity_id=str(u.id),
        before=before,
        after=_snapshot(u),
    )
    return _user_out(u)


@router.post("/users/{user_id}/reactivate", response_model=UserOut)
def reactivate_user(
    user_id: uuid.UUID,
    p: Principal = Depends(require("user.manage")),
    db: Session = Depends(get_db),
):
    u = _get_user(db, user_id)
    before = _snapshot(u)
    u.status = "active"
    u.failed_login_count = 0
    u.locked_until = None
    u.version += 1
    record(
        db,
        actor=p.user,
        action="user.reactivated",
        entity_type="user",
        entity_id=str(u.id),
        before=before,
        after=_snapshot(u),
    )
    return _user_out(u)


@router.post("/users/{user_id}/reset-password", response_model=UserOut)
def reset_password(
    user_id: uuid.UUID,
    body: ResetPasswordIn,
    p: Principal = Depends(require("user.manage")),
    db: Session = Depends(get_db),
):
    u = _get_user(db, user_id)
    problem = validate_password_strength(body.temporary_password)
    if problem:
        raise AppError(400, problem, "Temporary password does not meet the policy")
    u.password_hash = hash_password(body.temporary_password)
    u.must_change_password = True
    u.failed_login_count = 0
    u.locked_until = None
    u.version += 1
    revoke_all_sessions(db, u, "password_reset")
    record(db, actor=p.user, action="user.password_reset", entity_type="user", entity_id=str(u.id))
    return _user_out(u)


# ---------- Roles & permissions ----------


def _role_out(db: Session, r: Role) -> RoleOut:
    count = db.execute(
        select(func.count()).select_from(UserRole).where(UserRole.role_id == r.id)
    ).scalar_one()
    return RoleOut(
        id=r.id,
        code=r.code,
        name_ro=r.name_ro,
        name_en=r.name_en,
        is_system=r.is_system,
        permissions=sorted(p.code for p in r.permissions),
        user_count=count,
        version=r.version,
    )


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(p: Principal = Depends(require("user.read")), db: Session = Depends(get_db)):
    rows = db.execute(select(Permission).order_by(Permission.module, Permission.code)).scalars()
    return [
        PermissionOut(
            code=x.code,
            module=x.module,
            description_ro=x.description_ro,
            description_en=x.description_en,
        )
        for x in rows
    ]


@router.get("/roles", response_model=list[RoleOut])
def list_roles(p: Principal = Depends(require("user.read")), db: Session = Depends(get_db)):
    return [_role_out(db, r) for r in db.execute(select(Role).order_by(Role.code)).scalars()]


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(
    body: RoleCreate, p: Principal = Depends(require("role.manage")), db: Session = Depends(get_db)
):
    if db.execute(select(Role).where(Role.code == body.code)).first():
        raise AppError(409, "role_code_taken", "Role code already exists")
    unknown = set(body.permissions) - PERMISSION_CODES
    if unknown:
        raise AppError(400, "unknown_permission", f"Unknown: {', '.join(sorted(unknown))}")
    r = Role(code=body.code, name_ro=body.name_ro, name_en=body.name_en, is_system=False)
    db.add(r)
    db.flush()
    set_role_permissions(db, r, set(body.permissions))
    record(
        db,
        actor=p.user,
        action="role.created",
        entity_type="role",
        entity_id=str(r.id),
        after={"code": r.code, "permissions": sorted(body.permissions)},
    )
    return _role_out(db, r)


@router.patch("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: uuid.UUID,
    body: RoleUpdate,
    p: Principal = Depends(require("role.manage")),
    db: Session = Depends(get_db),
):
    r = db.get(Role, role_id)
    if r is None:
        raise not_found("role")
    _check_version(r.version, body.version)
    before = {
        "name_ro": r.name_ro,
        "name_en": r.name_en,
        "permissions": sorted(x.code for x in r.permissions),
    }
    if body.name_ro is not None:
        r.name_ro = body.name_ro
    if body.name_en is not None:
        r.name_en = body.name_en
    if body.permissions is not None:
        unknown = set(body.permissions) - PERMISSION_CODES
        if unknown:
            raise AppError(400, "unknown_permission", f"Unknown: {', '.join(sorted(unknown))}")
        set_role_permissions(db, r, set(body.permissions))
        _check_admin_guard(db)
        r = db.get(Role, role_id)
        assert r is not None
    r.version += 1
    record(
        db,
        actor=p.user,
        action="role.updated",
        entity_type="role",
        entity_id=str(r.id),
        before=before,
        after={
            "name_ro": r.name_ro,
            "name_en": r.name_en,
            "permissions": sorted(x.code for x in r.permissions),
        },
    )
    return _role_out(db, r)


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(
    role_id: uuid.UUID,
    p: Principal = Depends(require("role.manage")),
    db: Session = Depends(get_db),
):
    r = db.get(Role, role_id)
    if r is None:
        raise not_found("role")
    if r.is_system:
        raise AppError(409, "system_role", "System roles cannot be deleted")
    in_use = db.execute(
        select(func.count()).select_from(UserRole).where(UserRole.role_id == r.id)
    ).scalar_one()
    if in_use:
        raise AppError(409, "role_in_use", "Role is assigned to users")
    record(
        db,
        actor=p.user,
        action="role.deleted",
        entity_type="role",
        entity_id=str(r.id),
        before={"code": r.code},
    )
    db.delete(r)
    return None
