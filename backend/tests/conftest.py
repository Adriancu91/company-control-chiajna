import os

os.environ.setdefault("CCC_ENV", "testing")
os.environ.setdefault("CCC_DATABASE_URL", "postgresql+psycopg://ccc:ccc@localhost:5432/ccc_test")
os.environ.setdefault("CCC_JWT_SECRET", "test-secret-not-used-anywhere-else-0123456789")
os.environ.setdefault("CCC_LOGIN_RATE_PER_IP", "1000")

import tempfile  # noqa: E402
from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

os.environ.setdefault("CCC_STORAGE_LOCAL_PATH", tempfile.mkdtemp(prefix="ccc-files-"))

from app.auth.ratelimit import login_limiter  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.db import get_engine, get_sessionmaker  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import OrgSetting, Role, User, UserRole  # noqa: E402
from app.seed import seed_roles  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASSWORD = "Parola-Test-2027"

TABLES = [
    "site_day_closes",
    "treatment_outputs",
    "treatment_inputs",
    "stock_moves",
    "reception_lines",
    "stock_lots",
    "treatment_ops",
    "treatment_sessions",
    "receptions",
    "stock_containers",
    "site_zones",
    "security_logs",
    "security_shifts",
    "security_posts",
    "property_removal_items",
    "property_removal_requests",
    "vehicle_access_exceptions",
    "visits",
    "visitors",
    "transport_price_snapshots",
    "weighing_records",
    "cargo_items",
    "price_versions",
    "commercial_prices",
    "cargo_categories",
    "idempotency_keys",
    "incident_status_history",
    "incidents",
    "delivery_verifications",
    "deliveries",
    "approvals",
    "seal_verifications",
    "seals",
    "transport_status_history",
    "transports",
    "attachments",
    "vehicles",
    "partner_locations",
    "partners",
    "code_counters",
    "user_roles",
    "user_permission_overrides",
    "role_permissions",
    "connector_codes",
    "sessions",
    "audit_events",
    "users",
    "roles",
    "permissions",
]

APPEND_ONLY = [
    "audit_events",
    "transport_status_history",
    "incident_status_history",
    "seal_verifications",
    "weighing_records",
    "security_logs",
    "stock_moves",
]


def alembic_config() -> Config:
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    return cfg


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> Iterator[None]:
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield


def _clean() -> None:
    with get_engine().begin() as conn:
        # The table owner may disable triggers; the runtime role in production is NOT the owner.
        for t in APPEND_ONLY:
            conn.execute(text(f"ALTER TABLE {t} DISABLE TRIGGER USER"))
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
        for t in APPEND_ONLY:
            conn.execute(text(f"ALTER TABLE {t} ENABLE TRIGGER USER"))


@pytest.fixture(autouse=True)
def clean_db(migrated_db) -> Iterator[None]:
    _clean()
    login_limiter.reset()
    with get_sessionmaker()() as db:
        seed_roles(db)
        # Most tests exercise the four-eyes flows; test_instant.py covers the default (off).
        db.add(OrgSetting(key="features", value={"approvals": True}))
        db.commit()
    yield


@pytest.fixture
def db():
    with get_sessionmaker()() as s:
        yield s


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(), base_url="https://testserver")


def make_user(
    username: str,
    roles: list[str],
    *,
    password: str = PASSWORD,
    must_change: bool = False,
    status: str = "active",
) -> User:
    with get_sessionmaker()() as db:
        u = User(
            username=username,
            full_name=username.title(),
            password_hash=hash_password(password),
            must_change_password=must_change,
            status=status,
        )
        db.add(u)
        db.flush()
        for code in roles:
            role = db.query(Role).filter_by(code=code).one()
            db.add(UserRole(user_id=u.id, role_id=role.id))
        db.commit()
        db.refresh(u)
        return u


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict:
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def auth_headers(client: TestClient, username: str, password: str = PASSWORD) -> dict:
    return {"Authorization": f"Bearer {login(client, username, password)['access_token']}"}


@pytest.fixture
def admin(client):
    make_user("admin1", ["admin"])
    return auth_headers(client, "admin1")


__all__ = ["PASSWORD", "auth_headers", "get_settings", "login", "make_user"]
