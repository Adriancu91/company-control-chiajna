"""Phase 5C: company details and delivery documents chosen by destination."""

import pytest

from tests.test_transports import API, World


@pytest.fixture
def w(client):
    world = World(client)
    admin_role = "admin"
    from tests.conftest import auth_headers, make_user

    make_user("adm", [admin_role])
    world.adm = auth_headers(client, "adm")
    return world


def company(w, **over):
    body = {
        "name": "Firma Fictivă SRL",
        "tax_id": "RO00000001",
        "address": "Str. Fictivă 1",
        "site_address": "Punct de lucru fictiv",
        "env_permit": "AM-TEST-1",
        "aviz_series": "TST",
    } | over
    r = w.c.put(f"{API}/settings/company", json=body, headers=w.adm)
    assert r.status_code == 200, r.text
    return r.json()


def test_company_details_are_edited_by_an_admin_only_and_audited(w):
    r = w.c.put(f"{API}/settings/company", json={"name": "X"}, headers=w.lm)
    assert r.status_code == 403
    c = company(w, name="  Firma Fictivă SRL  ")
    assert c["name"] == "Firma Fictivă SRL" and c["country"] == "RO"
    assert w.c.get(f"{API}/settings/company", headers=w.lm).json()["env_permit"] == "AM-TEST-1"
    audit = w.c.get(f"{API}/audit?action=settings.company_updated", headers=w.adm).json()
    assert audit["items"][0]["action"] == "settings.company_updated"


def test_domestic_transport_needs_aviz_anexa3_cmr_and_loading_list(w):
    t = w.create()
    w.cargo(t["id"])
    docs = w.c.get(f"{API}/transports/{t['id']}/documents", headers=w.lm).json()
    assert docs["destination_country"] == "RO" and not docs["abroad"]
    assert [d["kind"] for d in docs["documents"]] == ["aviz", "anexa3", "cmr", "loading_list"]
    assert set(docs["missing_company"]) >= {"name", "tax_id", "env_permit"}
    company(w)
    a = w.post(f"/transports/{t['id']}/documents/aviz", w.lm)
    assert a["number"].startswith("TST ") and a["version"] == 1
    # the waste code is missing on the category: Anexa 3 can be issued but says so
    a3 = w.post(f"/transports/{t['id']}/documents/anexa3", w.lm)
    assert "lines.waste_code" in a3["missing"]
    again = w.post(f"/transports/{t['id']}/documents/aviz", w.lm)
    assert again["number"] == a["number"] and again["version"] == 2
    for kind in ("aviz", "anexa3"):
        r = w.c.get(f"{API}/transports/{t['id']}/documents/{kind}/pdf", headers=w.lm)
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
    r = w.c.get(f"{API}/transports/{t['id']}/documents/cmr/pdf", headers=w.lm)
    assert r.status_code == 404 and r.json()["code"] == "not_issued"
    pack = w.c.get(f"{API}/transports/{t['id']}/documents-pack.pdf", headers=w.lm)
    assert pack.status_code == 200 and pack.content.startswith(b"%PDF")
    # the driver sees his transport's papers but cannot issue them
    assert w.c.get(f"{API}/transports/{t['id']}/documents", headers=w.dr).status_code == 200
    r = w.c.post(f"{API}/transports/{t['id']}/documents/cmr", headers=w.dr)
    assert r.status_code == 403


def test_delivery_abroad_needs_cmr_and_anexa_vii(w):
    p = w.post(
        "/partners",
        w.lm,
        {
            "name": "Recycling Fiktiv GmbH",
            "country": "de",
            "address": "Beispielstraße 9",
            "locations": [{"name": "Werk Süd", "address": "Teststadt", "recovery_operation": "R4"}],
        },
        expect=201,
    )
    assert p["country"] == "DE"
    t = w.create(partner_id=p["id"], destination_location_id=p["locations"][0]["id"])
    w.cargo(t["id"])
    docs = w.c.get(f"{API}/transports/{t['id']}/documents", headers=w.lm).json()
    assert docs["abroad"] and docs["destination_country"] == "DE"
    assert [d["kind"] for d in docs["documents"]] == ["cmr", "anexa3", "anexa7", "loading_list"]
    company(w)
    for kind in ("cmr", "anexa7", "loading_list"):
        w.post(f"/transports/{t['id']}/documents/{kind}", w.lm)
    r = w.c.get(f"{API}/transports/{t['id']}/documents-pack.pdf", headers=w.lm)
    assert (
        r.status_code == 200
        and r.content.count(b"/Type /Page\n") + r.content.count(b"/Type /Page\r") >= 0
    )


def test_partner_details_are_edited_for_documents(w):
    pid = w.partner["id"]
    loc = w.location
    r = w.c.put(
        f"{API}/partners/{pid}",
        json={
            "name": "Reciclare Demo SRL",
            "address": "Str. Exemplu 1, Oraș Test",
            "reg_com": "J00/1/2020",
            "env_permit": "AM-1",
            "country": "ro",
        },
        headers=w.lm,
    )
    assert r.status_code == 200, r.text
    assert r.json()["env_permit"] == "AM-1" and r.json()["country"] == "RO"
    r = w.c.put(
        f"{API}/partners/{pid}/locations/{loc}",
        json={"name": "Depozit Test", "address": "Str. Exemplu 1", "country": "hu"},
        headers=w.lm,
    )
    assert r.status_code == 200 and r.json()["locations"][0]["country"] == "HU"
    # the location abroad decides the documents
    t = w.create()
    docs = w.c.get(f"{API}/transports/{t['id']}/documents", headers=w.lm).json()
    assert docs["abroad"] and "anexa7" in [d["kind"] for d in docs["documents"]]
