"""Adrian 28.12: nothing waits for someone else's OK; the audit shows what happened.

With approvals off (the default), each step applies at once and is recorded as an automatic
approval by the person who did it. The four-eyes flows stay available behind the switch.
"""

import pytest

from app.models import OrgSetting
from tests.test_cargo_prices import new_category
from tests.test_security import Gate, _removal
from tests.test_transports import PDF, World


@pytest.fixture(autouse=True)
def instant(db):
    row = db.get(OrgSetting, "features")
    row.value = {"approvals": False}
    db.commit()


@pytest.fixture
def w(client):
    return World(client)


def test_transport_runs_from_draft_to_departure_without_waiting(w):
    copper = w.category
    w.price(copper, "30.00", approve=False)  # applies at once too
    t = w.create()
    tid = t["id"]
    w.post(f"/transports/{tid}/assign", w.lm)
    w.upload(tid, "document", w.rc, PDF, "aviz.pdf")
    w.cargo(tid)
    out = w.post(f"/transports/{tid}/submit-documentation", w.rc)
    assert out["status"] == "pending_seal_verification"
    assert out["documentation_approved_at"] is not None
    out = w.seal(tid)
    seal_id = out["seals"][-1]["id"]
    out = w.post(
        f"/seals/{seal_id}/verify-origin",
        w.gd,
        {"observed_number": "SG-100001", "integrity": "intact"},
    )
    assert out["status"] == "approved_for_departure"


def test_missing_price_does_not_hold_the_truck(w):
    t = w.create()
    tid = t["id"]
    w.post(f"/transports/{tid}/assign", w.lm)
    w.cargo(tid, category=new_category(w, "aluminiu"))
    out = w.post(f"/transports/{tid}/submit-documentation", w.rc)
    assert out["status"] == "pending_seal_verification"
    assert out["history"][-1]["reason"] == "price missing: continued"


def test_price_proposal_is_approved_at_once(w):
    sheet = w.price(w.category, "31.00", approve=False)
    new = next(v for v in sheet["versions"] if v["price"].startswith("31"))
    assert new["status"] == "approved"


def test_property_removal_is_approved_at_submit_and_checked_at_the_gate(client):
    g = Gate(client)
    r = _removal(g)
    r = g.post(f"/removals/{r['id']}/submit", g.lm, {"version": r["version"]})
    assert r["status"] == "approved" and r["approved_at"]
    r = g.post(f"/removals/{r['id']}/gate-check", g.gd, {"matches": True, "version": r["version"]})
    assert r["status"] == "completed"
