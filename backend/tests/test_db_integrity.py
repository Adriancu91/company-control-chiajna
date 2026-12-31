import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.models import User
from tests.conftest import alembic_config, make_user


def test_username_unique(db):
    make_user("ion", [])
    db.add(User(username="ion", full_name="X", password_hash=hash_password("Abcdefgh12")))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


@pytest.mark.parametrize("col,value", [("status", "deleted"), ("language", "fr")])
def test_check_constraints(db, col, value):
    u = make_user("ion", [])
    with pytest.raises(IntegrityError):
        db.execute(text(f"UPDATE users SET {col}=:v WHERE id=:i"), {"v": value, "i": u.id})
    db.rollback()


def test_role_in_use_cannot_be_deleted_at_db_level(db):
    make_user("ion", ["driver"])
    with pytest.raises(IntegrityError):
        db.execute(text("DELETE FROM roles WHERE code='driver'"))
    db.rollback()


def test_audit_actor_fk_restricts_user_delete(client, admin, db):
    with pytest.raises(IntegrityError):
        db.execute(text("DELETE FROM users WHERE username='admin1'"))
    db.rollback()


def test_migrations_downgrade_and_upgrade_cleanly():
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
