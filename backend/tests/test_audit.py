import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.audit.service import record, verify_chain
from app.core.db import get_engine
from app.models import AuditEvent
from tests.conftest import PASSWORD, auth_headers, make_user


def _events(db, action=None):
    stmt = select(AuditEvent).order_by(AuditEvent.id)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    return db.execute(stmt).scalars().all()


def test_login_and_user_creation_are_audited(client, admin, db):
    r = client.post(
        "/api/v1/users",
        headers=admin,
        json={
            "username": "ana.p",
            "full_name": "Ana P",
            "role_codes": ["driver"],
            "temporary_password": "Temp-Parola-1",
        },
    )
    assert r.status_code == 201
    created = _events(db, "user.created")
    assert len(created) == 1
    ev = created[0]
    assert ev.entity_id == r.json()["id"]
    assert ev.actor_roles == ["admin"]
    assert ev.after["roles"] == ["driver"]
    assert ev.request_id and ev.occurred_at is not None
    assert _events(db, "auth.login")


def test_failed_login_audited(client, db):
    make_user("ion", ["driver"])
    client.post("/api/v1/auth/login", json={"username": "ion", "password": "Gresit-123x"})
    assert len(_events(db, "auth.login_failed")) == 1


def test_update_records_before_and_after(client, admin, db):
    u = make_user("ion", ["driver"])
    r = client.patch(
        f"/api/v1/users/{u.id}", headers=admin, json={"full_name": "Ion Nou", "version": 1}
    )
    assert r.status_code == 200
    ev = _events(db, "user.updated")[-1]
    assert ev.before["full_name"] == "Ion" and ev.after["full_name"] == "Ion Nou"


def test_secrets_never_stored_in_audit(client, admin, db):
    u = make_user("ion", ["driver"])
    client.post(
        f"/api/v1/users/{u.id}/reset-password",
        headers=admin,
        json={"temporary_password": "Temp-Parola-9"},
    )
    for ev in _events(db):
        blob = f"{ev.before}{ev.after}"
        assert "Temp-Parola-9" not in blob and "$argon2" not in blob


def test_audit_is_append_only_update_blocked(client, admin, db):
    ev = _events(db)[0]
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("UPDATE audit_events SET action='x' WHERE id=:i"), {"i": ev.id})
    db.rollback()


def test_audit_is_append_only_delete_and_truncate_blocked(client, admin, db):
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("DELETE FROM audit_events"))
    db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        db.execute(text("TRUNCATE audit_events"))
    db.rollback()


def test_no_api_route_modifies_audit(client):
    from app.main import create_app

    paths = create_app().openapi()["paths"]
    audit = {p: set(ops) for p, ops in paths.items() if p.startswith("/api/v1/audit")}
    assert audit
    for p, methods in audit.items():
        assert methods <= {"get"}, p


def test_hash_chain_valid_and_detects_tampering(client, admin, db):
    make_user("ion", ["driver"])
    client.post("/api/v1/auth/login", json={"username": "ion", "password": PASSWORD})
    ok, broken = verify_chain(db)
    assert ok and broken is None
    r = client.get("/api/v1/audit/verify", headers=admin)
    assert r.json() == {"ok": True, "first_broken_id": None}

    # Simulate someone with owner rights editing the table directly
    target = _events(db)[1].id
    with get_engine().begin() as conn:
        conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER USER"))
        conn.execute(text("UPDATE audit_events SET action='forged' WHERE id=:i"), {"i": target})
        conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER USER"))
    db.expire_all()
    ok, broken = verify_chain(db)
    assert not ok and broken == target


def test_chain_links_events(db):
    a = record(db, actor=None, action="test.a", entity_type="t")
    b = record(db, actor=None, action="test.b", entity_type="t")
    db.commit()
    assert b.prev_hash == a.hash and a.hash != b.hash


def test_audit_list_filters_and_pagination(client, admin):
    for i in range(5):
        make_user(f"u{i}", ["driver"])
        client.post("/api/v1/auth/login", json={"username": f"u{i}", "password": PASSWORD})
    r = client.get("/api/v1/audit?action=auth.login&limit=2", headers=admin)
    body = r.json()
    assert r.status_code == 200 and len(body["items"]) == 2 and body["next_before_id"]
    assert all(i["action"].startswith("auth.login") for i in body["items"])
    r2 = client.get(
        f"/api/v1/audit?action=auth.login&limit=2&before_id={body['next_before_id']}", headers=admin
    )
    assert r2.json()["items"][0]["id"] < body["items"][-1]["id"]


def test_audit_requires_permission(client):
    make_user("ion", ["driver"])
    assert client.get("/api/v1/audit", headers=auth_headers(client, "ion")).status_code == 403
