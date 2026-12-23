"""Seed system roles/permissions and (optionally) FICTIONAL demo users.

Usage:
  python -m app.seed roles                     # permissions + system roles (idempotent)
  python -m app.seed admin <username>          # first admin; password from CCC_SEED_ADMIN_PASSWORD
  python -m app.seed demo                      # fictional demo users (refused in production)
  python -m app.seed demo-data                 # at start: newer fictional data if demo users exist

All demo data is fictional. Never put real employee data in this file.
"""

import os
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import hash_password, validate_password_strength
from app.models import (
    CargoCategory,
    CommercialPrice,
    OrgSetting,
    Partner,
    PartnerLocation,
    PriceVersion,
    Reception,
    ReceptionLine,
    Role,
    SecurityPost,
    SecurityShift,
    SiteZone,
    StockLot,
    User,
    UserRole,
    Vehicle,
    VehicleAccessException,
    Visit,
    Visitor,
)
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
    ("demo.paza2", "Petra Pază", "security_guard"),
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
    ("Recycling Fiktiv GmbH", "Teststadt", [("Werk Süd", "Beispielstraße 9")]),
]
# details printed on delivery documents (FICTIONAL): address, country, register no., permit, R-code
DEMO_PARTNER_DETAILS = {
    "Reciclare Demo SRL": ("Str. Exemplu 1, Oraș Test", "RO", "J00/000/2020", "AM-TEST-001", "R4"),
    "Metal Test SA": (
        "Zona Industrială 7, Localitate Demo",
        "RO",
        "J00/111/2019",
        "AM-TEST-002",
        "R4",
    ),
    "Recycling Fiktiv GmbH": ("Beispielstraße 9, Teststadt", "DE", "HRB 00000", None, "R4"),
}
# FICTIONAL company profile for demo installs; the real one is typed in Admin on the server
DEMO_COMPANY = {
    "name": "Firma Demo Reciclare SRL",
    "tax_id": "RO00000000",
    "reg_com": "J00/0000/2026",
    "address": "Str. Fictivă 1, Localitate Demo",
    "country": "RO",
    "site_name": "Punct de lucru Demo",
    "site_address": "Str. Fictivă 1, Localitate Demo",
    "env_permit": "AM-DEMO-000/2026",
    "phone": "0700 000 000",
    "email": "contact@exemplu.test",
    "contact_person": "Persoană Demo",
    "aviz_series": "DEMO",
    "default_recovery_operation": "R4",
}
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
    db.flush()
    for name, (address, country, reg, permit, rcode) in DEMO_PARTNER_DETAILS.items():
        x = db.execute(select(Partner).where(Partner.name == name)).scalar_one_or_none()
        if x is not None and x.address is None:
            x.address, x.country, x.reg_com, x.env_permit = address, country, reg, permit
            for loc in x.locations:
                loc.recovery_operation = loc.recovery_operation or rcode
    if db.get(OrgSetting, "company") is None:
        db.add(OrgSetting(key="company", value=DEMO_COMPANY))
    for registration, kind in DEMO_VEHICLES:
        if not db.execute(select(Vehicle).where(Vehicle.registration == registration)).first():
            db.add(Vehicle(registration=registration, kind=kind))
    db.flush()


DEMO_CATEGORIES = [
    # code, ro, en (fictional demo nomenclature)
    ("fier_vechi", "Fier vechi", "Scrap iron"),
    ("cupru", "Cupru", "Copper"),
    ("aluminiu", "Aluminiu", "Aluminium"),
    ("carton", "Carton", "Cardboard"),
]
# FICTIONAL prices for the demo only (partner, category, RON per kg, days valid or None).
# Metal Test SA has no price for scrap iron on purpose: it shows the "price missing" block.
DEMO_PRICES = [
    ("Reciclare Demo SRL", "fier_vechi", "1.20", None),
    ("Reciclare Demo SRL", "cupru", "32.50", 10),
    ("Reciclare Demo SRL", "carton", "0.45", None),
    ("Metal Test SA", "aluminiu", "6.80", None),
]


def seed_demo_prices(db: Session) -> None:
    for code, ro, en in DEMO_CATEGORIES:
        if not db.execute(select(CargoCategory).where(CargoCategory.code == code)).first():
            db.add(CargoCategory(code=code, name_ro=ro, name_en=en, default_unit="kg"))
    db.flush()
    negotiator = db.execute(select(User).where(User.username == "demo.comercial")).scalar_one()
    approver = db.execute(select(User).where(User.username == "demo.aprobator")).scalar_one()
    start = date(date.today().year, 1, 1)
    for partner_name, code, price, days in DEMO_PRICES:
        partner = db.execute(select(Partner).where(Partner.name == partner_name)).scalar_one()
        cat = db.execute(select(CargoCategory).where(CargoCategory.code == code)).scalar_one()
        if db.execute(
            select(CommercialPrice).where(
                CommercialPrice.partner_id == partner.id, CommercialPrice.category_id == cat.id
            )
        ).first():
            continue
        sheet = CommercialPrice(partner_id=partner.id, category_id=cat.id)
        db.add(sheet)
        db.flush()
        db.add(
            PriceVersion(
                commercial_price_id=sheet.id,
                version_no=1,
                price=Decimal(price),
                currency="RON",
                unit="kg",
                negotiated_at=start,
                valid_from=start,
                valid_to=date.today() + timedelta(days=days) if days else None,
                negotiator_user_id=negotiator.id,
                status="approved",
                approved_by=approver.id,
                approved_at=datetime.now(UTC),
                notes="Preț fictiv pentru demo",
            )
        )
    db.flush()


def seed_demo_security(db: Session) -> None:
    """A guard post, a week of fictional shifts (with deliberate gaps), one visitor waiting.

    The current shift starts at the next half hour, so it can be started right away in the demo.
    """
    if db.execute(select(SecurityPost)).first():
        return
    users = {u.username: u for u in db.execute(select(User)).scalars()}
    manager, guard1, guard2 = users["demo.aprobator"], users["demo.paza"], users["demo.paza2"]
    post = SecurityPost(name="Poarta principală")
    db.add(post)
    db.flush()
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    # the next half hour, so the guard can start it right away (30 minutes early is allowed)
    first = now.replace(minute=0) + timedelta(minutes=30 if now.minute < 30 else 60)
    # three completed days before, then the coming days; Saturday/Sunday nights left uncovered
    for day in range(-3, 6):
        for half, guard in ((0, guard1), (1, guard2)):
            start = first + timedelta(days=day, hours=12 * half)
            if day >= 3 and half == 1:
                continue  # gap: nobody planned (shows up in the coverage report)
            sh = SecurityShift(
                post_id=post.id,
                planned_user_id=guard.id,
                planned_start=start,
                planned_end=start + timedelta(hours=12),
                created_by=manager.id,
            )
            if start < now:
                late = timedelta(minutes=5 if day != -2 else 40)
                sh.status, sh.actual_user_id = "completed", guard.id
                sh.actual_start = start + late
                sh.actual_end = min(start + timedelta(hours=12), now)
                sh.handover_notes = (
                    "Poarta 2 se închide greu; cheia de rezervă e la recepție (demo)."
                    if sh.actual_end == now
                    else "Fără evenimente deosebite (demo)."
                )
            db.add(sh)
    visitor = Visitor(full_name="Mihai Vizitator", company="Service Fictiv SRL")
    db.add(visitor)
    db.flush()
    db.add(
        Visit(
            code="VIZ-DEMO-0001",
            visitor_id=visitor.id,
            purpose="meeting",
            host_user_id=users["demo.receptie"].id,
            entry_at=now - timedelta(minutes=3),
            entry_guard_id=guard1.id,
            authorization_status="pending",
        )
    )
    db.add(
        VehicleAccessException(
            employee_user_id=users["demo.sofer"].id,
            vehicle_registration="B123DEM",
            reason="Mașină personală, tura de noapte (demo).",
            valid_from=date.today() - timedelta(days=10),
            valid_to=date.today() + timedelta(days=80),
            status="approved",
            requested_by=users["demo.sofer"].id,
            approved_by=manager.id,
            approved_at=now,
        )
    )
    db.flush()


# Phase 5A: the site, WEEE categories and some stock (all fictional).
DEMO_ZONES = [
    # code, name, kind, capacity kg
    ("POARTA", "Poartă", "gate", None),
    ("CANTAR", "Cântar", "scale", None),
    ("DEP-DEEE", "Depozit DEEE", "warehouse", "60000"),
    ("CONT", "Zonă containere fracții", "containers", "40000"),
    ("HALA", "Hală tratare", "treatment", None),
    ("BIROU", "Birou", "office", None),
    ("PARCARE", "Parcare", "parking", None),
]
DEMO_WEEE_CATEGORIES = [
    # code, ro, en, kind, waste code (illustrative)
    ("frigidere", "Frigidere și congelatoare", "Fridges and freezers", "equipment", "20 01 23*"),
    ("ee_mari", "Echipamente mari", "Large equipment", "equipment", "20 01 36"),
    ("ee_mici", "Echipamente mici", "Small equipment", "equipment", "20 01 36"),
    ("it_tc", "IT și telecomunicații", "IT and telecom", "equipment", "20 01 35*"),
    ("cabluri", "Cabluri", "Cables", "component", "17 04 11"),
    ("motoare", "Motoare și compresoare", "Motors and compressors", "component", "16 02 16"),
    ("placi_el", "Plăci electronice", "Circuit boards", "component", "16 02 16"),
    ("plastic", "Plastic", "Plastic", "fraction", "19 12 04"),
    ("sticla", "Sticlă", "Glass", "fraction", "19 12 05"),
    ("pierderi", "Pierderi tehnologice", "Process losses", "fraction", None),
]
DEMO_FRACTION_CODES = {"fier_vechi", "cupru", "aluminiu", "carton"}


def seed_demo_site(db: Session) -> None:
    """Zones, WEEE categories, a finalized reception and some fractions in stock."""
    from app.operations.stock import local_today, new_container, new_lot

    for i, (code, name, kind, cap) in enumerate(DEMO_ZONES):
        if not db.execute(select(SiteZone).where(SiteZone.code == code)).first():
            db.add(
                SiteZone(
                    code=code,
                    name=name,
                    kind=kind,
                    sort=i * 10,
                    capacity_kg=Decimal(cap) if cap else None,
                )
            )
    for code, ro, en, kind, waste in DEMO_WEEE_CATEGORIES:
        if not db.execute(select(CargoCategory).where(CargoCategory.code == code)).first():
            db.add(CargoCategory(code=code, name_ro=ro, name_en=en, kind=kind, waste_code=waste))
    for c in db.execute(
        select(CargoCategory).where(CargoCategory.code.in_(DEMO_FRACTION_CODES))
    ).scalars():
        c.kind = "fraction"
    if not db.execute(select(Partner).where(Partner.name == "Colector DEEE Fictiv SRL")).first():
        db.add(Partner(name="Colector DEEE Fictiv SRL", city="Oraș Test", type="supplier"))
    db.flush()
    if db.execute(select(StockLot.id)).first():
        return
    user = db.execute(select(User).where(User.username == "demo.receptie")).scalar_one()
    zone = {z.code: z.id for z in db.execute(select(SiteZone)).scalars()}
    cat = {c.code: c.id for c in db.execute(select(CargoCategory)).scalars()}
    partner = db.execute(
        select(Partner).where(Partner.name == "Colector DEEE Fictiv SRL")
    ).scalar_one()
    r = Reception(
        code="FR-DEMO-0001",
        day=local_today(),
        partner_id=partner.id,
        vehicle_plate="B99DEM",
        driver_name="Șofer Fictiv",
        gross_kg=Decimal("14260"),
        tare_kg=Decimal("11980"),
        deductions=[{"kind": "wood", "kg": "60.00"}],
        ticket_number="TC-DEMO-1",
        created_by=user.id,
        status="finalized",
        finalized_by=user.id,
        finalized_at=datetime.now(UTC),
    )
    db.add(r)
    db.flush()
    lines = [
        ("frigidere", "1240.00", 6, "pallet"),
        ("ee_mici", "640.00", None, "bigbag"),
        ("it_tc", "340.00", None, "box"),
    ]
    for i, (code, kg, pcs, ctype) in enumerate(lines, start=1):
        cont = new_container(db, user, ctype, zone["DEP-DEEE"])
        lot = new_lot(
            db,
            user,
            category_id=cat[code],
            kg=Decimal(kg),
            pieces=pcs,
            zone_id=zone["DEP-DEEE"],
            container_id=cont.id,
            source="reception",
            reception_id=r.id,
            ref=r.code,
        )
        db.add(
            ReceptionLine(
                reception_id=r.id,
                line_no=i,
                category_id=cat[code],
                kg=Decimal(kg),
                pieces=pcs,
                zone_id=zone["DEP-DEEE"],
                container_type=ctype,
                lot_id=lot.id,
            )
        )
    for code, kg, ctype in [
        ("fier_vechi", "2380.00", "skip"),
        ("cupru", "185.50", "bigbag"),
        ("plastic", "910.00", "bigbag"),
        ("cabluri", "420.00", "bigbag"),
    ]:
        cont = new_container(db, user, ctype, zone["CONT"])
        new_lot(
            db,
            user,
            category_id=cat[code],
            kg=Decimal(kg),
            pieces=None,
            zone_id=zone["CONT"],
            container_id=cont.id,
            source="opening",
            ref="STOC-INITIAL",
        )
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
            seed_demo_prices(db)
            seed_demo_security(db)
            seed_demo_site(db)
            print(f"{len(DEMO_USERS)} fictional demo users, partners, vehicles, prices ensured")
        elif cmd == "demo-data":
            # Runs at every container start (docker-entrypoint.sh): a test server that already
            # has the demo users gets the fictional data of newer phases. Never in production.
            if get_settings().env == "production":
                return 0
            if db.execute(select(User.id).where(User.username == DEMO_USERS[0][0])).first() is None:
                return 0
            seed_demo_nomenclature(db)
            seed_demo_prices(db)
            seed_demo_security(db)
            seed_demo_site(db)
            print("fictional demo data refreshed")
        elif cmd != "roles":
            print(__doc__)
            return 2
        db.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
