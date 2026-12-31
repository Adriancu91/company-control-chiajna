"""Notifications: inbox for whoever follows the site, Web Push to phones that allowed it."""

from app.core.db import get_sessionmaker
from app.operations import notifications as nt
from tests.test_security import API, Gate


def _inbox(g, headers):
    return g.get("/notifications", headers)


def test_gate_entry_and_incident_reach_management_not_the_guard(client):
    g = Gate(client)
    g.visit(vehicle_registration="B 77 NOT")
    box = _inbox(g, g.ap)
    assert box["unread"] >= 1
    assert any(n["category"] == "gate" and "B77NOT" in n["title"] for n in box["items"])
    # the guard who did it is not told about his own action
    assert not any(n["category"] == "gate" for n in _inbox(g, g.gd)["items"])
    g.post("/notifications/read-all", g.ap)
    assert g.get("/notifications/unread", g.ap)["unread"] == 0


def test_preferences_silence_a_kind_of_news(client):
    g = Gate(client)
    prefs = g.get("/notifications/prefs", g.ap)["categories"]
    assert prefs["gate"] is True and prefs["incident"] is True
    r = client.put(f"{API}/notifications/prefs", json={"categories": {"gate": False}}, headers=g.ap)
    assert r.status_code == 200 and r.json()["categories"]["gate"] is False
    g.visit(vehicle_registration="B 78 NOT")
    assert not any("B78NOT" in n["title"] for n in _inbox(g, g.ap)["items"])


def test_phone_subscription_and_push_sending(client, monkeypatch):
    g = Gate(client)
    info = g.get("/notifications/push", g.ap)
    assert info["enabled"] and len(info["public_key"]) > 80 and info["subscriptions"] == 0
    # the key pair is made once and kept
    assert g.get("/notifications/push", g.ap)["public_key"] == info["public_key"]
    sub = {
        "endpoint": "https://push.example.test/abc123",
        "keys": {"p256dh": "k" * 87, "auth": "a" * 22},
    }
    assert g.post("/notifications/push", g.ap, sub, 201)["subscriptions"] == 1
    g.post("/notifications/push", g.ap, {"endpoint": "http://insecure.test/x", "keys": {}}, 422)

    calls = []

    def fake_send(s, payload, keys):
        calls.append(payload)
        return 201

    monkeypatch.setattr(nt, "_send_one", fake_send)
    g.post("/notifications/test", g.ap, None, 201)
    with get_sessionmaker()() as db:
        assert nt.send_pending(db) >= 1
        db.commit()
    assert any(c["title"].startswith("🔔") for c in calls)

    # a phone that removed the app answers 410: the subscription is dropped
    monkeypatch.setattr(nt, "_send_one", lambda s, p, k: 410)
    g.post("/notifications/test", g.ap, None, 201)
    with get_sessionmaker()() as db:
        nt.send_pending(db)
        db.commit()
    assert g.get("/notifications/push", g.ap)["subscriptions"] == 0
