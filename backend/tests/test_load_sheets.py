"""Outgoing load sheets: the person loading the truck finalizes, the goods leave the stock,
the office gets the data and marks the documents as made."""

from tests.conftest import auth_headers, make_user
from tests.test_site import Site


def test_truck_load_ships_stock_and_goes_to_the_office(client):
    s = Site(client)
    s.reception([("fier", "600.00", None)])  # 600 kg of iron in stock
    make_user("of", ["management_approver"])
    body = {
        "direction": "out",
        "partner_id": s.partner,
        "vehicle_plate": "b 10 liv",
        "driver_name": "Șofer Client",
        "gross_kg": "15000",
        "tare_kg": "14000",
        "deductions": [{"kind": "pallets", "kg": "150"}],
        "lines": [{"category_id": s.cat["fier"], "kg": "850"}],
    }
    r = s.post("/receptions", s.rc, body, expect=201)
    assert r["code"].startswith("FL-") and r["direction"] == "out"
    assert r["check"]["ok"] is True  # 1000 net = 850 iron + 150 pallets
    assert set(r["photos_missing"]) == {"load_tare", "load_gross", "plate_photo", "driver_docs"}
    opts = s.get("/reception-options", s.rc)
    assert float(opts["stock_kg"][s.cat["fier"]]) == 600

    # finalizing without the driver's papers is allowed; 250 kg were not in the app's stock
    r = s.post(f"/receptions/{r['id']}/finalize", s.rc, {"version": r["version"]})
    assert r["status"] == "finalized" and r["actions"] == ["docs_done"]
    assert float(r["lines"][0]["short_kg"]) == 250
    assert r["siatd"] is None
    summ = s.get("/stock/summary", s.lm)
    assert all(g["category"]["id"] != s.cat["fier"] for g in summ["groups"])  # none left

    # the office sees it in its list and marks the documents as made
    docs = s.get("/receptions?scope=docs", s.rc)
    assert [x["code"] for x in docs] == [r["code"]]
    of = auth_headers(client, "of")
    done = s.post(f"/receptions/{r['id']}/docs-done", of)
    assert done["docs_done_at"] and done["docs_done_by"]["name"]
    assert s.get("/receptions?scope=docs", s.rc) == []
    # a driver cannot
    s.post(f"/receptions/{r['id']}/docs-done", s.dr, expect=403)
    # receptions stay receptions in the lists
    assert all(x["direction"] == "in" for x in s.get("/receptions?direction=in", s.rc))
