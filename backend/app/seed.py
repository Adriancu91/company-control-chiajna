"""Seed system roles/permissions and (optionally) FICTIONAL demo users.

Usage:
  python -m app.seed roles                     # permissions + system roles (idempotent)
  python -m app.seed admin <username>          # first admin; password from CCC_SEED_ADMIN_PASSWORD
  python -m app.seed demo                      # fictional demo users (refused in production)

All demo data is fictional. Never put real employee data in this file.
"""

import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import hash_password, validate_password_strength
from app.models import Partner, PartnerLocation, Role, User, UserRole, Vehicle
from app.rbac.catalog import DEFAULT_ROLE_PERMISSIONS, ROLE_NAMES
from app.rbac.service import set_role_permissions, sync_permission_catalog

DEMO_USERS = [
    # username, full name (fictional), role
    ("demo.admin", "Andrei Demo (Admin)", "admin"),
    ("demo.logistica", "Larisa Logistică", "logistics_manager"),
    ("demo.receptie", "Radu Recepție", "receptionist"),
    ("demo.comercial", "Corina Comercial", "commercial_negotiator"),
    ("demo.sofer", "Sorin Șofer", "driver"),
    ("demo.paza", "Paul Pază", "security_guard"),
    ("demo.livrare", "Liviu Livrare", "delivery_rep"),
    ("demo.aprobator", "Ana Aprobator", "management_approver"),
]


def seed_roles(db: Session) -> None:
    added = sync_permission_catalog(db)
    existing = {r.code: r for r in db.execute(select(Role)).scalars()}
    for code, (ro, en) in ROLE_NAMES.items():
        role = existing.get(code)
        if role is not None and added & DEFAULT_ROLE_PERMISSIONS[code]:
            # A permission introduced by a new release goes to the system roles whose
            # defaults include it; everything the administrator changed stays as it is.
            current = {p.code for p in role.permissions}
            set_role_permissions(db, role, current | (added & DEFAULT_ROLE_PERMISSIONS[code]))
        if role is None:
            role = Role(code=code, name_ro=ro, name_en=en, is_system=True)
            db.add(role)
            db.flush()
            # Defaults are applied only when the role is first created; later edits by the
            # administrator are preserved.
            set_role_permissions(db, role, DEFAULT_ROLE_PERMISSIONS[code])
    db.flush()


DEMO_PARTNERS = [
    # name, city, locations (all fictional)
    ("Reciclare Demo SRL", "Oraș Test", [("Depozit Nord", "Str. Exemplu 1")]),
    ("Metal Test SA", "Localitate Demo", [("Hala 2", "Zona Industrială 7")]),
]
DEMO_VEHICLES = [
    ("B01TST", "truck"),
    ("B02TST", "trailer"),
    ("B03TST", "truck"),
    ("B04TST", "trailer"),
]


def seed_demo_nomenclature(db: Session) -> None:
    """Fictional partners and vehicles so a transport can be simulated end to end."""
    for name, city, locations in DEMO_PARTNERS:
        if db.execute(select(Partner).where(Partner.name == name)).first():
            continue
        partner = Partner(name=name, city=city, type="recycler")
        partner.locations = [PartnerLocation(name=n, address=a) for n, a in locations]
        db.add(partner)
    for registration, kind in DEMO_VEHICLES:
        if not db.execute(select(Vehicle).where(Vehicle.registration == registration)).first():
            db.add(Vehicle(registration=registration, kind=kind))
    db.flush()


def _create_user(
    db: Session, username: str, full_name: str, role_code: str, password: str, must_change: bool
) -> User | None:
    if db.execute(select(User).where(User.username == username)).first():
        return None
    role = db.execute(select(Role).where(Role.code == role_code)).scalar_one()
    u = User(
        username=username,
        full_name=full_name,
        password_hash=hash_password(password),
        must_change_password=must_change,
    )
    db.add(u)
    db.flush()
    db.add(UserRole(user_id=u.id, role_id=role.id))
    db.flush()
    db.refresh(u)
    record(
        db,
        actor=None,
        action="user.seeded",
        entity_type="user",
        entity_id=str(u.id),
        after={"username": username, "roles": [role_code]},
    )
    return u


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    with get_sessionmaker()() as db:
        seed_roles(db)
        if cmd == "admin":
            username = argv[1] if len(argv) > 1 else "admin"
            password = os.environ.get("CCC_SEED_ADMIN_PASSWORD", "")
            if validate_password_strength(password):
                print("Set CCC_SEED_ADMIN_PASSWORD (>=10 chars, upper+lower+digit).")
                return 1
            created = _create_user(db, username, "Administrator", "admin", password, True)
            print("admin created" if created else "admin already exists")
        elif cmd == "demo":
            if get_settings().env == "production":
                print("Refusing to create demo users in production.")
                return 1
            password = os.environ.get("CCC_DEMO_PASSWORD", "")
            if validate_password_strength(password):
                print("Set CCC_DEMO_PASSWORD (>=10 chars, upper+lower+digit).")
                return 1
            for username, name, role in DEMO_USERS:
                _create_user(db, username, name, role, password, False)
            seed_demo_nomenclature(db)
            print(f"{len(DEMO_USERS)} fictional demo users, partners and vehicles ensured")
        elif cmd != "roles":
            print(__doc__)
            return 2
        db.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
