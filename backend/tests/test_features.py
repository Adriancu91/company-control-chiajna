"""Gradual rollout: parts of the app switched off by an administrator vanish for everyone else."""

from app.operations.features import AREAS
from app.rbac.catalog import PERMISSIONS
from tests.conftest import auth_headers, make_user

API = "/api/v1"


def test_areas_name_real_permissions():
    known = {p.code for p in PERMISSIONS}
    for perms in AREAS.values():
        assert set(perms) <= known


def test_switching_a_part_off_hides_it_for_everyone_but_admins(client):
    make_user("adm", ["admin"])
    make_user("rc", ["receptionist"])
    adm, rc = auth_headers(client, "adm"), auth_headers(client, "rc")
    me = client.get(f"{API}/auth/me", headers=rc).json()
    assert "reception.manage" in me["permissions"]
    assert client.get(f"{API}/settings/features", headers=rc).json()["transport"] is True

    body = client.get(f"{API}/settings/features", headers=adm).json() | {"reception": False}
    assert client.put(f"{API}/settings/features", json=body, headers=rc).status_code == 403
    r = client.put(f"{API}/settings/features", json=body, headers=adm)
    assert r.status_code == 200 and r.json()["reception"] is False

    me = client.get(f"{API}/auth/me", headers=rc).json()
    assert "reception.manage" not in me["permissions"]
    assert client.get(f"{API}/reception-options", headers=rc).status_code == 403
    # administrators still see everything, to prepare the next step
    assert "reception.manage" in client.get(f"{API}/auth/me", headers=adm).json()["permissions"]

    client.put(f"{API}/settings/features", json=body | {"reception": True}, headers=adm)
    assert "reception.manage" in client.get(f"{API}/auth/me", headers=rc).json()["permissions"]
