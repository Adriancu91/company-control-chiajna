from datetime import timedelta

import pyotp
from sqlalchemy import select, text

from app.models import AuthSession, User
from tests.conftest import PASSWORD, auth_headers, login, make_user

CSRF = {"X-CCC-CSRF": "1"}


def test_login_success_returns_token_and_cookie(client):
    make_user("ion", ["driver"])
    r = client.post("/api/v1/auth/login", json={"username": "ion", "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] and body["user"]["username"] == "ion"
    assert "transport.read" in body["user"]["permissions"]
    cookie = r.headers["set-cookie"]
    assert "ccc_refresh=" in cookie and "HttpOnly" in cookie and "Secure" in cookie
    assert "samesite=strict" in cookie.lower() and "Path=/api/v1/auth" in cookie


def test_login_username_case_insensitive(client):
    make_user("maria", ["driver"])
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "MARIA", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_login_wrong_password_and_unknown_user_same_error(client):
    make_user("ion", ["driver"])
    a = client.post("/api/v1/auth/login", json={"username": "ion", "password": "Gresit-123x"})
    b = client.post("/api/v1/auth/login", json={"username": "nimeni", "password": "Gresit-123x"})
    assert a.status_code == b.status_code == 401
    assert a.json()["code"] == b.json()["code"] == "invalid_credentials"


def test_account_lockout_after_failures(client, db):
    make_user("ion", ["driver"])
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"username": "ion", "password": "Gresit-123x"})
    r = client.post("/api/v1/auth/login", json={"username": "ion", "password": PASSWORD})
    assert r.status_code == 423 and r.json()["code"] == "account_locked"
    u = db.execute(select(User).where(User.username == "ion")).scalar_one()
    assert u.locked_until is not None


def test_ip_rate_limit(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "login_rate_per_ip", 3)
    for _ in range(3):
        client.post("/api/v1/auth/login", json={"username": "x", "password": "y"})
    r = client.post("/api/v1/auth/login", json={"username": "x", "password": "y"})
    assert r.status_code == 429


def test_suspended_user_cannot_login(client):
    make_user("ion", ["driver"], status="suspended")
    r = client.post("/api/v1/auth/login", json={"username": "ion", "password": PASSWORD})
    assert r.status_code == 403 and r.json()["code"] == "account_suspended"


def test_me_requires_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code
        == 401
    )


def test_tampered_token_rejected(client):
    make_user("ion", ["driver"])
    token = login(client, "ion")["access_token"]
    head, payload, sig = token.split(".")
    bad = f"{head}.{payload}.{sig[:-2]}AA"
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad}"}).status_code == 401
    )


def test_refresh_rotates_and_requires_csrf_header(client):
    make_user("ion", ["driver"])
    login(client, "ion")
    assert client.post("/api/v1/auth/refresh").status_code == 403
    r1 = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert r1.status_code == 200 and r1.json()["access_token"]
    r2 = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert r2.status_code == 200


def test_refresh_token_reuse_revokes_all_sessions(client, db):
    make_user("ion", ["driver"])
    login(client, "ion")
    old = client.cookies.get("ccc_refresh")
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200
    # Attacker replays the old token later than the short grace window
    db.execute(text("UPDATE sessions SET last_used_at = now() - interval '5 minutes'"))
    db.commit()
    client.cookies.clear()
    client.cookies.set("ccc_refresh", old)
    r = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert r.status_code == 401
    sessions = db.execute(select(AuthSession)).scalars().all()
    assert sessions and all(s.revoked_at is not None for s in sessions)


def test_lost_refresh_response_is_not_treated_as_theft(client, db):
    """A reload while refreshing re-sends the previous cookie a moment later."""
    make_user("ion", ["driver"])
    login(client, "ion")
    old = client.cookies.get("ccc_refresh")
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200
    client.cookies.clear()
    client.cookies.set("ccc_refresh", old)
    r = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert r.status_code == 200 and r.json()["access_token"]
    assert all(s.revoked_at is None for s in db.execute(select(AuthSession)).scalars())
    # the newest cookie keeps working; the replaced one does not
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200


def test_logout_revokes_session(client):
    make_user("ion", ["driver"])
    h = auth_headers(client, "ion")
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 204
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_must_change_password_blocks_other_endpoints(client):
    make_user("nou", ["admin"], must_change=True)
    h = auth_headers(client, "nou")
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200
    r = client.get("/api/v1/users", headers=h)
    assert r.status_code == 403 and r.json()["code"] == "password_change_required"
    weak = client.post(
        "/api/v1/auth/password",
        headers=h,
        json={"current_password": PASSWORD, "new_password": "scurt"},
    )
    assert weak.status_code == 400 and weak.json()["code"] == "password_too_short"
    same = client.post(
        "/api/v1/auth/password",
        headers=h,
        json={"current_password": PASSWORD, "new_password": PASSWORD},
    )
    assert same.status_code == 400
    ok = client.post(
        "/api/v1/auth/password",
        headers=h,
        json={"current_password": PASSWORD, "new_password": "Noua-Parola-2027"},
    )
    assert ok.status_code == 204
    assert client.get("/api/v1/users", headers=h).status_code == 200


def test_password_change_revokes_other_sessions(client):
    make_user("ion", ["driver"])
    other = auth_headers(client, "ion")
    mine = auth_headers(client, "ion")
    client.post(
        "/api/v1/auth/password",
        headers=mine,
        json={"current_password": PASSWORD, "new_password": "Noua-Parola-2027"},
    )
    assert client.get("/api/v1/auth/me", headers=other).status_code == 401
    assert client.get("/api/v1/auth/me", headers=mine).status_code == 200


def test_mfa_full_flow_and_replay_protection(client, db):
    make_user("ion", ["driver"])
    h = auth_headers(client, "ion")
    setup = client.post("/api/v1/auth/mfa/setup", headers=h).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    totp = pyotp.TOTP(setup["secret"])
    assert (
        client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": "000000"}).status_code
        == 400
    )
    assert (
        client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": totp.now()}).status_code
        == 200
    )

    step1 = client.post("/api/v1/auth/login", json={"username": "ion", "password": PASSWORD})
    assert step1.json()["mfa_required"] is True and step1.json()["access_token"] is None
    mfa_token = step1.json()["mfa_token"]
    # The same code used for enabling cannot be replayed
    replay = client.post(
        "/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": totp.now()}
    )
    assert replay.status_code == 401
    # A code from the next time step is accepted once
    import app.auth.service as svc

    real_now = svc.now_utc
    later = real_now() + timedelta(seconds=60)
    svc.now_utc = lambda: later
    try:
        ok = client.post(
            "/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": totp.at(later)}
        )
        assert ok.status_code == 200 and ok.json()["access_token"]
    finally:
        svc.now_utc = real_now


def test_mfa_token_cannot_be_used_as_access_token(client):
    make_user("ion", ["driver"])
    h = auth_headers(client, "ion")
    secret = client.post("/api/v1/auth/mfa/setup", headers=h).json()["secret"]
    client.post("/api/v1/auth/mfa/enable", headers=h, json={"code": pyotp.TOTP(secret).now()})
    mfa_token = client.post(
        "/api/v1/auth/login", json={"username": "ion", "password": PASSWORD}
    ).json()["mfa_token"]
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {mfa_token}"}).status_code
        == 401
    )


def test_password_hash_is_argon2id(db):
    make_user("ion", ["driver"])
    u = db.execute(select(User).where(User.username == "ion")).scalar_one()
    assert u.password_hash.startswith("$argon2id$")
