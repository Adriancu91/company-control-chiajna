"""RBAC: default matrix (checked against the documentation), overrides, SoD, admin guard."""

import re
from pathlib import Path

import pytest

from app.rbac.catalog import DEFAULT_ROLE_PERMISSIONS, PERMISSION_CODES, ROLE_NAMES
from tests.conftest import auth_headers, make_user

DOC = Path(__file__).resolve().parents[2] / "docs" / "architecture" / "03-permisiuni.md"
DOC_ROLE_ORDER = [
    "admin",
    "logistics_manager",
    "receptionist",
    "commercial_negotiator",
    "driver",
    "security_guard",
    "delivery_rep",
    "management_approver",
]


def _expand_codes(cell: str) -> list[str]:
    tokens = re.findall(r"`([a-z_.]+)`", cell)
    codes, prefix = [], ""
    for t in tokens:
        if "." in t:
            prefix = t.split(".")[0]
            codes.append(t)
        else:
            codes.append(f"{prefix}.{t}")
    return codes


def parse_doc_matrix() -> dict[str, set[str]]:
    granted: dict[str, set[str]] = {r: set() for r in DOC_ROLE_ORDER}
    section = DOC.read_text(encoding="utf-8").split("## 3. Matricea implicită")[1]
    section = section.split("### Observații")[0]
    for line in section.splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        codes = _expand_codes(cells[0])
        for role, cell in zip(DOC_ROLE_ORDER, cells[1:], strict=True):
            if cell.startswith("—"):
                continue
            chosen = codes
            if "citire" in cell:  # "(doar citire)" -> only *.read codes of the row
                chosen = [c for c in codes if c.endswith(".read")]
            granted[role].update(chosen)
    return granted


def test_documented_matrix_codes_exist():
    doc = parse_doc_matrix()
    assert len(doc["admin"]) > 30 and doc["driver"]  # the parser really read the table
    for role, codes in doc.items():
        assert codes <= PERMISSION_CODES, (role, codes - PERMISSION_CODES)


@pytest.mark.parametrize("role", DOC_ROLE_ORDER)
def test_default_roles_cover_documented_matrix(role):
    """Every permission granted in the documented matrix is granted by default."""
    doc = parse_doc_matrix()[role]
    missing = doc - DEFAULT_ROLE_PERMISSIONS[role]
    assert not missing, f"{role} missing documented permissions: {sorted(missing)}"


@pytest.mark.parametrize("role", DOC_ROLE_ORDER)
def test_default_roles_grant_nothing_documented_as_forbidden(role):
    doc = parse_doc_matrix()
    documented_any = set().union(*doc.values())
    extra = (DEFAULT_ROLE_PERMISSIONS[role] & documented_any) - doc[role]
    assert not extra, f"{role} has permissions the matrix forbids: {sorted(extra)}"


def test_role_catalog_complete():
    assert set(ROLE_NAMES) == set(DOC_ROLE_ORDER) == set(DEFAULT_ROLE_PERMISSIONS)


# Endpoint matrix for Phase 1 endpoints: role -> expected status
ENDPOINTS = [
    ("get", "/api/v1/users", "user.read"),
    ("get", "/api/v1/roles", "user.read"),
    ("get", "/api/v1/permissions", "user.read"),
    ("get", "/api/v1/audit", "audit.read"),
]


@pytest.mark.parametrize("role", DOC_ROLE_ORDER)
@pytest.mark.parametrize("method,path,perm", ENDPOINTS)
def test_endpoint_access_by_role(client, role, method, path, perm):
    make_user(f"u_{role}", [role])
    h = auth_headers(client, f"u_{role}")
    r = getattr(client, method)(path, headers=h)
    expected = 200 if perm in DEFAULT_ROLE_PERMISSIONS[role] else 403
    assert r.status_code == expected, (role, path, r.text)


@pytest.mark.parametrize("role", [r for r in DOC_ROLE_ORDER if r != "admin"])
def test_non_admin_cannot_create_users(client, role):
    make_user(f"u_{role}", [role])
    h = auth_headers(client, f"u_{role}")
    r = client.post(
        "/api/v1/users",
        headers=h,
        json={"username": "x.y", "full_name": "X Y", "temporary_password": "Temp-Parola-1"},
    )
    assert r.status_code == 403


def test_deny_override_wins_over_role(client, admin):
    u = make_user("sef", ["management_approver"])
    assert client.get("/api/v1/audit", headers=auth_headers(client, "sef")).status_code == 200
    r = client.put(
        f"/api/v1/users/{u.id}/overrides",
        headers=admin,
        json={"overrides": [{"permission": "audit.read", "effect": "deny"}]},
    )
    assert r.status_code == 200
    assert "audit.read" not in r.json()["effective_permissions"]
    assert client.get("/api/v1/audit", headers=auth_headers(client, "sef")).status_code == 403


def test_grant_override_independent_of_job_title(client, admin):
    u = make_user("sofer", ["driver"])
    client.put(
        f"/api/v1/users/{u.id}/overrides",
        headers=admin,
        json={"overrides": [{"permission": "audit.read", "effect": "grant", "reason": "test"}]},
    )
    assert client.get("/api/v1/audit", headers=auth_headers(client, "sofer")).status_code == 200


def test_unknown_permission_rejected(client, admin):
    u = make_user("sofer", ["driver"])
    r = client.put(
        f"/api/v1/users/{u.id}/overrides",
        headers=admin,
        json={"overrides": [{"permission": "god.mode", "effect": "grant"}]},
    )
    assert r.status_code == 400


def test_last_admin_cannot_lose_admin_rights(client, db):
    me = make_user("admin1", ["admin"])
    h = auth_headers(client, "admin1")
    r = client.put(f"/api/v1/users/{me.id}/roles", headers=h, json={"role_codes": ["driver"]})
    assert r.status_code == 409 and r.json()["code"] == "last_admin"
    r = client.put(
        f"/api/v1/users/{me.id}/overrides",
        headers=h,
        json={"overrides": [{"permission": "role.manage", "effect": "deny"}]},
    )
    assert r.status_code == 409
    roles = client.get("/api/v1/roles", headers=h).json()
    admin_role = next(x for x in roles if x["code"] == "admin")
    r = client.patch(
        f"/api/v1/roles/{admin_role['id']}",
        headers=h,
        json={"permissions": ["user.read"], "version": admin_role["version"]},
    )
    assert r.status_code == 409
    # Still an admin afterwards
    assert client.get("/api/v1/users", headers=h).status_code == 200


def test_admin_can_transfer_admin_rights(client):
    me = make_user("admin1", ["admin"])
    make_user("admin2", ["admin"])
    h = auth_headers(client, "admin1")
    r = client.put(f"/api/v1/users/{me.id}/roles", headers=h, json={"role_codes": ["driver"]})
    assert r.status_code == 200


def test_cannot_suspend_self(client):
    me = make_user("admin1", ["admin"])
    h = auth_headers(client, "admin1")
    assert client.post(f"/api/v1/users/{me.id}/suspend", headers=h).status_code == 409


def test_role_permission_change_applies_immediately(client, admin):
    make_user("pazn", ["security_guard"])
    h = auth_headers(client, "pazn")
    assert client.get("/api/v1/users", headers=h).status_code == 403
    role = next(
        x
        for x in client.get("/api/v1/roles", headers=admin).json()
        if x["code"] == "security_guard"
    )
    r = client.patch(
        f"/api/v1/roles/{role['id']}",
        headers=admin,
        json={"permissions": role["permissions"] + ["user.read"], "version": role["version"]},
    )
    assert r.status_code == 200
    assert client.get("/api/v1/users", headers=h).status_code == 200


def test_separation_of_duties_helper():
    from app.core.errors import AppError
    from app.rbac.deps import ensure_not_self

    class U:
        id = "abc"

    with pytest.raises(AppError) as e:
        ensure_not_self(U(), "abc")
    assert e.value.code == "self_approval"
    ensure_not_self(U(), "other", None)
