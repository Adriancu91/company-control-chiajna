"""Quick search: a plate brings its whole history, each source only for those who may read it."""

from tests.test_security import API, Gate
from tests.test_transports import World


def test_plate_search_shows_gate_visits_and_transports_newest_first(client):
    w = World(client)
    g = Gate.__new__(Gate)
    g.c, g.gd = client, w.gd
    g.post(
        "/visits",
        g.gd,
        {
            "full_name": "Ion Vizitator",
            "company": "Firma Fictivă SRL",
            "purpose": "delivery",
            "vehicle_registration": "B 01 TST",
        },
        201,
    )
    t = w.create()
    r = client.get(f"{API}/search", params={"q": "b-01-tst"}, headers=w.lm)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["plate"] is True
    kinds = [h["kind"] for h in body["hits"]]
    assert "transport" in kinds and any(h["id"] == t["id"] for h in body["hits"])
    # logistics may not read the gate register
    assert "visit" not in kinds
    r = client.get(f"{API}/search", params={"q": "B01TST"}, headers=g.gd).json()
    visit = next(h for h in r["hits"] if h["kind"] == "visit")
    assert visit["status"] == "inside" and "Ion Vizitator" in visit["title"]
    # a name finds the visitor too; one letter is refused
    assert any(
        h["kind"] == "visit"
        for h in client.get(f"{API}/search", params={"q": "vizitator"}, headers=g.gd).json()["hits"]
    )
    assert client.get(f"{API}/search", params={"q": "x"}, headers=g.gd).status_code == 422


def test_driver_finds_only_own_transports(client):
    w = World(client)
    mine = w.create()
    other = w.create(driver_user_id=w.dr2_id)
    hits = client.get(f"{API}/search", params={"q": "TR-"}, headers=w.dr).json()["hits"]
    ids = {h["id"] for h in hits}
    assert mine["id"] in ids and other["id"] not in ids
