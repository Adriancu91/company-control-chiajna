from tests.conftest import PASSWORD, auth_headers, make_user


def _create(client, admin, username="ana.p", roles=("driver",), pw="Temp-Parola-1"):
    return client.post(
        "/api/v1/users",
        headers=admin,
        json={
            "username": username,
            "full_name": "Ana P",
            "role_codes": list(roles),
            "temporary_password": pw,
        },
    )


def test_create_user_forces_password_change(client, admin):
    r = _create(client, admin)
    assert r.status_code == 201
    assert r.json()["must_change_password"] is True
    login = client.post(
        "/api/v1/auth/login", json={"username": "ana.p", "password": "Temp-Parola-1"}
    )
    assert login.json()["user"]["must_change_password"] is True


def test_duplicate_username_rejected(client, admin):
    _create(client, admin)
    assert _create(client, admin, username="ANA.P").status_code == 409


def test_weak_temporary_password_rejected(client, admin):
    assert _create(client, admin, pw="parola").status_code == 400


def test_unknown_role_rejected(client, admin):
    assert _create(client, admin, roles=("superuser",)).status_code == 400


def test_invalid_username_rejected(client, admin):
    assert _create(client, admin, username="a b; drop").status_code == 422


def test_optimistic_locking(client, admin):
    u = make_user("ion", ["driver"])
    assert (
        client.patch(
            f"/api/v1/users/{u.id}", headers=admin, json={"full_name": "Ion A", "version": 1}
        ).status_code
        == 200
    )
    r = client.patch(
        f"/api/v1/users/{u.id}", headers=admin, json={"full_name": "Ion B", "version": 1}
    )
    assert r.status_code == 409 and r.json()["code"] == "version_conflict"


def test_suspend_revokes_sessions_and_reactivate(client, admin):
    u = make_user("ion", ["driver"])
    h = auth_headers(client, "ion")
    assert client.post(f"/api/v1/users/{u.id}/suspend", headers=admin).status_code == 200
    r = client.get("/api/v1/auth/me", headers=h)
    assert r.status_code == 401
    assert client.post(f"/api/v1/users/{u.id}/reactivate", headers=admin).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "ion", "password": PASSWORD}
        ).status_code
        == 200
    )


def test_reset_password_revokes_sessions(client, admin):
    u = make_user("ion", ["driver"])
    h = auth_headers(client, "ion")
    r = client.post(
        f"/api/v1/users/{u.id}/reset-password",
        headers=admin,
        json={"temporary_password": "Temp-Parola-2"},
    )
    assert r.status_code == 200 and r.json()["must_change_password"]
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401


def test_set_roles(client, admin):
    u = make_user("ion", ["driver"])
    r = client.put(
        f"/api/v1/users/{u.id}/roles",
        headers=admin,
        json={"role_codes": ["driver", "security_guard"]},
    )
    assert r.status_code == 200
    assert {x["code"] for x in r.json()["roles"]} == {"driver", "security_guard"}
    assert "visitor.register" in r.json()["effective_permissions"]


def test_custom_role_lifecycle(client, admin):
    r = client.post(
        "/api/v1/roles",
        headers=admin,
        json={
            "code": "sef_tura",
            "name_ro": "Șef tură",
            "name_en": "Shift lead",
            "permissions": ["shift.read", "shift.manage"],
        },
    )
    assert r.status_code == 201
    role = r.json()
    u = make_user("ion", [])
    client.put(f"/api/v1/users/{u.id}/roles", headers=admin, json={"role_codes": ["sef_tura"]})
    assert client.delete(f"/api/v1/roles/{role['id']}", headers=admin).status_code == 409
    client.put(f"/api/v1/users/{u.id}/roles", headers=admin, json={"role_codes": []})
    assert client.delete(f"/api/v1/roles/{role['id']}", headers=admin).status_code == 204


def test_system_role_cannot_be_deleted(client, admin):
    role = next(
        x for x in client.get("/api/v1/roles", headers=admin).json() if x["code"] == "driver"
    )
    assert client.delete(f"/api/v1/roles/{role['id']}", headers=admin).status_code == 409


def test_list_users_search(client, admin):
    make_user("ion.popa", ["driver"])
    make_user("maria", ["driver"])
    r = client.get("/api/v1/users?q=popa", headers=admin)
    assert [u["username"] for u in r.json()] == ["ion.popa"]
