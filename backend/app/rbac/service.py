import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.models import Permission, Role, RolePermission, User, UserPermissionOverride, UserRole
from app.rbac.catalog import ADMIN_GUARD_PERMISSIONS, PERMISSIONS


def effective_permissions(user: User) -> set[str]:
    perms: set[str] = set()
    for role in user.roles:
        perms.update(p.code for p in role.permissions)
    for ov in user.overrides:
        if ov.effect == "grant":
            perms.add(ov.permission.code)
    for ov in user.overrides:
        if ov.effect == "deny":
            perms.discard(ov.permission.code)
    if "settings.manage" not in perms:
        # gradual rollout: parts of the app switched off by an administrator do not exist
        # for anyone else (screens, notifications and the API alike)
        from app.operations.features import disabled_permissions

        perms -= disabled_permissions(object_session(user))
    return perms


def sync_permission_catalog(db: Session) -> set[str]:
    """Insert/update permissions defined in code (idempotent). Returns the newly added codes."""
    existing = {p.code: p for p in db.execute(select(Permission)).scalars()}
    added: set[str] = set()
    for d in PERMISSIONS:
        p = existing.get(d.code)
        if p is None:
            db.add(
                Permission(code=d.code, module=d.module, description_ro=d.ro, description_en=d.en)
            )
            added.add(d.code)
        else:
            p.module, p.description_ro, p.description_en = d.module, d.ro, d.en
    db.flush()
    # On a fresh database nothing existed yet: roles get their full defaults when created.
    return added if existing else set()


def users_with_permission(db: Session, code: str) -> set[uuid.UUID]:
    """Active users who effectively hold `code`."""
    result: set[uuid.UUID] = set()
    for u in db.execute(select(User).where(User.status == "active")).scalars():
        if code in effective_permissions(u):
            result.add(u.id)
    return result


def admin_guard_ok(db: Session) -> bool:
    """At least one active user must keep every admin-guard permission."""
    holders: set[uuid.UUID] | None = None
    for code in ADMIN_GUARD_PERMISSIONS:
        h = users_with_permission(db, code)
        holders = h if holders is None else holders & h
    return bool(holders)


def refresh_user(db: Session, user: User) -> User:
    db.flush()
    db.expire(user, ["roles", "overrides"])
    return user


def role_ids_for(db: Session, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.execute(select(UserRole.role_id).where(UserRole.user_id == user_id)).scalars())


def set_role_permissions(db: Session, role: Role, codes: set[str]) -> None:
    perm_ids = dict(db.execute(select(Permission.code, Permission.id)).all())
    db.query(RolePermission).filter(RolePermission.role_id == role.id).delete()
    for c in sorted(codes):
        db.add(RolePermission(role_id=role.id, permission_id=perm_ids[c]))
    db.flush()
    db.expire(role, ["permissions"])


def set_user_overrides(
    db: Session, user: User, overrides: dict[str, tuple[str, str | None]], actor_id: uuid.UUID
) -> None:
    perm_ids = dict(db.execute(select(Permission.code, Permission.id)).all())
    db.query(UserPermissionOverride).filter(UserPermissionOverride.user_id == user.id).delete()
    for code, (effect, reason) in sorted(overrides.items()):
        db.add(
            UserPermissionOverride(
                user_id=user.id,
                permission_id=perm_ids[code],
                effect=effect,
                reason=reason,
                set_by=actor_id,
            )
        )
    db.flush()
    db.expire(user, ["overrides"])
