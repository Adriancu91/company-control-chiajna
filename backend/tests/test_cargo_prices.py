"""Phase 3: cargo lines and weighings (Module C), commercial prices (Module D),
automatic price application and the weight discrepancy alert at destination."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.operations.transports import tolerance_kg
from tests.test_transports import API, PDF, World


@pytest.fixture
def w(client):
    return World(client)


def submitted(w, gross="12480", tare="8210", category=None, **create):
    t = w.create(**create)
    tid = t["id"]
    w.post(f"/transports/{tid}/assign", w.lm)
    w.upload(tid, "document", w.rc, PDF, "aviz.pdf")
    w.cargo(tid, gross, tare, category=category)
    return w.post(f"/transports/{tid}/submit-documentation", w.rc)


def new_category(w, code):
    r = w.c.post(
        f"{API}/cargo-categories",
        json={"code": code, "name_ro": code.title(), "name_en": code.title()},
        headers=w.lm,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


# ---------------------------------------------------------------- cargo lines


def test_net_weight_is_computed_and_every_weighing_is_kept(w):
    t = w.create()
    tid = t["id"]
    w.post(f"/transports/{tid}/assign", w.lm)
    out = w.cargo(tid, "12480", "8210")
    line = out["cargo"][0]
    assert line["net_weight"] == "4270.00" and line["line_no"] == 1
    assert [x["kind"] for x in line["weighings"]] == ["gross", "tare"]
    assert all(x["source"] == "manual" for x in line["weighings"])
    # correcting the gross weight keeps the earlier weighing as evidence
    out = w.c.patch(
        f"{API}/cargo/{line['id']}",
        json={
            "category_id": w.category,
            "gross_weight": "12500",
            "tare_weight": "8210",
            "ticket_number": "BC-0001",
            "ticket_attachment_id": line["ticket_attachment_id"],
            "version": line["version"],
        },
        headers=w.rc,
    ).json()
    line = out["cargo"][0]
    assert line["net_weight"] == "4290.00"
    assert [x["weight_kg"] for x in line["weighings"]] == ["12480.00", "8210.00", "12500.00"]
    assert out["net_weight_total"] == "4290.00"


def test_tare_above_gross_is_refused_by_api_and_database(w, db):
    tid = w.create()["id"]
    r = w.c.post(
        f"{API}/transports/{tid}/cargo",
        json={"category_id": w.category, "gross_weight": "100", "tare_weight": "200"},
        headers=w.rc,
    )
    assert r.status_code == 422 and r.json()["code"] == "tare_exceeds_gross"
    out = w.cargo(tid)
    with pytest.raises(Exception, match="ck_cargo_gross_ge_tare"):
        db.execute(
            text("UPDATE cargo_items SET tare_weight = 99999 WHERE id = :i"),
            {"i": out["cargo"][0]["id"]},
        )
    db.rollback()


def test_weighings_are_append_only(w, db):
    tid = w.create()["id"]
    w.cargo(tid)
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("UPDATE weighing_records SET weight_kg = 1"))
    db.rollback()
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("DELETE FROM weighing_records"))
    db.rollback()


def test_submit_needs_complete_cargo_lines(w):
    tid = w.create()["id"]
    w.post(f"/transports/{tid}/assign", w.lm)
    w.upload(tid, "document", w.rc, PDF, "aviz.pdf")
    r = w.c.post(f"{API}/transports/{tid}/submit-documentation", headers=w.rc)
    assert r.json()["code"] == "cargo_missing"
    # a line without tare (the scale ticket photo is optional)
    w.post(
        f"/transports/{tid}/cargo",
        w.rc,
        {"category_id": w.category, "gross_weight": "5000"},
        expect=201,
    )
    r = w.c.post(f"{API}/transports/{tid}/submit-documentation", headers=w.rc)
    body = r.json()
    assert body["code"] == "cargo_incomplete"
    assert set(body["lines"]["1"]) == {"tare_weight"}


def test_cargo_is_locked_after_submit_and_reopened_on_rejection(w):
    out = submitted(w)
    tid, line = out["id"], out["cargo"][0]
    assert line["status"] == "submitted" and "edit_cargo" not in out["actions"]
    r = w.c.post(
        f"{API}/transports/{tid}/cargo",
        json={"category_id": w.category, "gross_weight": "1", "tare_weight": "0"},
        headers=w.rc,
    )
    assert r.status_code == 409
    out = w.post(
        f"/transports/{tid}/documentation-decision",
        w.ap,
        {"decision": "rejected", "comment": "Bon de cântar ilizibil"},
    )
    assert out["status"] == "pending_documentation"
    assert out["cargo"][0]["status"] == "draft"
    assert "edit_cargo" in w.c.get(f"{API}/transports/{tid}", headers=w.rc).json()["actions"]


def test_scale_ticket_must_belong_to_the_transport(w):
    a = w.create()["id"]
    b = w.create()["id"]
    ticket = w.upload(b, "ticket_origin", w.rc, PDF, "bon.pdf")
    r = w.c.post(
        f"{API}/transports/{a}/cargo",
        json={
            "category_id": w.category,
            "gross_weight": "10",
            "tare_weight": "1",
            "ticket_attachment_id": ticket["id"],
        },
        headers=w.rc,
    )
    assert r.status_code == 422 and r.json()["code"] == "attachment_invalid"


def test_excel_scale_ticket_is_accepted(w):
    tid = w.create()["id"]
    xlsx = b"PK\x03\x04" + b"\x00" * 26 + b"[Content_Types].xml" + b"\x00" * 64 + b"xl/"
    att = w.upload(tid, "ticket_origin", w.rc, xlsx, "bon.xlsx")
    assert att["mime_type"].startswith("application/vnd.openxmlformats")


def test_driver_cannot_edit_cargo(w):
    tid = w.create()["id"]
    r = w.c.post(
        f"{API}/transports/{tid}/cargo",
        json={"category_id": w.category},
        headers=w.dr,
    )
    assert r.status_code == 403


# ---------------------------------------------------------------- prices


def test_approved_price_is_applied_and_value_estimated(w):
    out = submitted(w)
    out = w.post(f"/transports/{out['id']}/documentation-decision", w.ap, {"decision": "approved"})
    assert out["status"] == "pending_seal_verification"
    assert out["price_status"] == "ok"
    snap = out["prices"][0]
    assert snap["flag"] == "ok" and snap["price"] == "1.2000"
    # 4 270 kg x 1.20 RON/kg
    assert out["estimated_value"] == "5124.0000" and out["currency"] == "RON"
    assert snap["estimated_value"] == "5124.00"


def test_missing_price_holds_transport_until_approved(w):
    copper = new_category(w, "cupru")
    out = submitted(w, category=copper)
    tid = out["id"]
    out = w.post(f"/transports/{tid}/documentation-decision", w.ap, {"decision": "approved"})
    assert out["status"] == "pending_price_approval"
    assert out["price_status"] == "blocked" and out["prices"][0]["flag"] == "missing"
    assert out["documentation_approved_at"] is not None
    assert "decide_documentation" not in out["actions"]
    # the negotiator sees it on the to-do list
    todo = w.c.get(f"{API}/transports?todo=true", headers=w.cm).json()
    assert [x["id"] for x in todo] == [tid]
    # a proposed (unapproved) price does not unblock it
    sheet = w.price(copper, "30.00", approve=False)
    out = w.post(f"/transports/{tid}/recompute-prices", w.ap)
    assert out["status"] == "pending_price_approval"
    assert out["prices"][0]["flag"] == "unapproved"
    # approving the price moves the waiting transport on by itself
    vid = sheet["versions"][0]["id"]
    w.post(f"/price-versions/{vid}/decision", w.ap, {"decision": "approved"})
    out = w.c.get(f"{API}/transports/{tid}", headers=w.ap).json()
    assert out["status"] == "pending_seal_verification"
    assert out["history"][-1]["reason"] == "documentation and prices approved"


def test_expired_price_is_flagged(w):
    cat = new_category(w, "aluminiu")
    w.price(cat, "6.80", "2020-01-01", "2020-12-31")
    out = submitted(w, category=cat)
    out = w.post(f"/transports/{out['id']}/documentation-decision", w.ap, {"decision": "approved"})
    assert out["prices"][0]["flag"] == "expired"


def test_price_uses_the_version_valid_on_the_transport_date(w):
    cat = new_category(w, "carton")
    w.price(cat, "0.40", "2020-01-01")
    future = date.today() + timedelta(days=30)
    w.price(cat, "0.55", future.isoformat())
    # today: v2 (0.55) superseded v1 only from its start date
    now = submitted(w, category=cat)
    now = w.post(f"/transports/{now['id']}/documentation-decision", w.ap, {"decision": "approved"})
    assert now["prices"][0]["price"] == "0.4000"
    later = submitted(
        w,
        category=cat,
        scheduled_at=datetime.combine(future, datetime.min.time(), UTC).isoformat(),
    )
    later = w.post(
        f"/transports/{later['id']}/documentation-decision", w.ap, {"decision": "approved"}
    )
    assert later["prices"][0]["price"] == "0.5500"


def test_negotiator_cannot_approve_own_price(w, db):
    cat = new_category(w, "plastic")
    sheet = w.price(cat, "1.00", approve=False)
    vid = sheet["versions"][0]["id"]
    r = w.c.post(
        f"{API}/price-versions/{vid}/decision", json={"decision": "approved"}, headers=w.cm
    )
    assert r.status_code == 403  # no price.approve and not their own anyway
    with pytest.raises(Exception, match="ck_price_not_self"):
        db.execute(
            text(
                "UPDATE price_versions SET status='approved', approved_by=negotiator_user_id"
                " WHERE id = :i"
            ),
            {"i": vid},
        )
    db.rollback()


def test_price_decision_needs_comment_to_reject_and_is_online_only(w):
    cat = new_category(w, "sticla")
    vid = w.price(cat, "0.10", approve=False)["versions"][0]["id"]
    r = w.c.post(
        f"{API}/price-versions/{vid}/decision",
        json={"decision": "approved"},
        headers=w.ap | {"X-CCC-Queued": "1"},
    )
    assert r.json()["code"] == "online_required"
    r = w.c.post(
        f"{API}/price-versions/{vid}/decision", json={"decision": "rejected"}, headers=w.ap
    )
    assert r.json()["code"] == "comment_required"
    sheet = w.post(
        f"/price-versions/{vid}/decision", w.ap, {"decision": "rejected", "comment": "Prea mic"}
    )
    assert sheet["versions"][0]["status"] == "rejected" and sheet["current"] is None


def test_approved_price_is_immutable_and_changes_create_versions(w, db):
    sheets = w.c.get(f"{API}/prices", headers=w.cm).json()
    v1 = sheets[0]["versions"][0]
    assert v1["status"] == "approved" and v1["version_no"] == 1
    with pytest.raises(Exception, match="immutable"):
        db.execute(text("UPDATE price_versions SET price = 9 WHERE id = :i"), {"i": v1["id"]})
    db.rollback()
    with pytest.raises(Exception, match="cannot be deleted"):
        db.execute(text("DELETE FROM price_versions WHERE id = :i"), {"i": v1["id"]})
    db.rollback()
    # only one version may wait for approval at a time
    w.price(w.category, "1.35", date.today().isoformat(), approve=False)
    r = w.c.post(
        f"{API}/price-versions",
        json={
            "partner_id": w.partner["id"],
            "category_id": w.category,
            "price": "1.40",
            "negotiated_at": "2026-01-01",
            "valid_from": "2026-01-01",
        },
        headers=w.cm,
    )
    assert r.json()["code"] == "price_pending_exists"
    sheet = w.c.get(f"{API}/prices?pending=true", headers=w.ap).json()[0]
    assert "decide" in sheet["actions"]
    vid = next(v["id"] for v in sheet["versions"] if v["status"] == "pending_approval")
    sheet = w.post(f"/price-versions/{vid}/decision", w.ap, {"decision": "approved"})
    statuses = {v["version_no"]: v["status"] for v in sheet["versions"]}
    assert statuses == {1: "superseded", 2: "approved"}
    assert sheet["current"]["price"] == "1.3500"


def test_database_refuses_overlapping_approved_versions(w, db):
    sheet = w.c.get(f"{API}/prices", headers=w.cm).json()[0]
    with pytest.raises(Exception, match="ex_price_versions_no_overlap"):
        db.execute(
            text(
                "INSERT INTO price_versions (id, commercial_price_id, version_no, price, currency,"
                " unit, negotiated_at, valid_from, negotiator_user_id, status, approved_by)"
                " VALUES (gen_random_uuid(), :s, 9, 2, 'RON', 'kg', '2021-01-01', '2021-01-01',"
                " :n, 'approved', :a)"
            ),
            {"s": sheet["id"], "n": w.cm_id, "a": w.ap_id},
        )
    db.rollback()


def test_prices_are_hidden_from_operational_roles(w, client):
    out = submitted(w)
    tid = out["id"]
    w.post(f"/transports/{tid}/documentation-decision", w.ap, {"decision": "approved"})
    rc = w.c.get(f"{API}/transports/{tid}", headers=w.rc).json()
    assert rc["prices"][0]["flag"] == "ok"
    assert rc["prices"][0]["price"] is None and rc["estimated_value"] is None
    assert w.c.get(f"{API}/prices", headers=w.rc).status_code == 403
    assert w.c.get(f"{API}/prices", headers=w.dr).status_code == 403
    cm = w.c.get(f"{API}/transports/{tid}", headers=w.cm).json()
    assert cm["prices"][0]["price"] == "1.2000" and cm["estimated_value"] == "5124.0000"


def test_expiring_prices_are_listed(w):
    cat = new_category(w, "cupru")
    soon = (date.today() + timedelta(days=5)).isoformat()
    w.price(cat, "32.50", "2020-01-01", soon)
    out = w.c.get(f"{API}/prices/expiring", headers=w.cm).json()
    assert len(out) == 1 and out[0]["category"]["code"] == "cupru"
    assert out[0]["current"]["expiring"] is True


# ---------------------------------------------------------------- weight at destination


@pytest.mark.parametrize(
    ("expected", "limit"),
    [("4000", "20.00"), ("10000", "50.00"), ("20000", "50.00"), ("1000", "5.00")],
)
def test_weight_tolerance_is_the_stricter_of_half_percent_and_50kg(expected, limit):
    assert tolerance_kg(Decimal(expected)) == Decimal(limit)


def test_weight_difference_over_limit_raises_incident(w):
    tid = w.to_arrived("SG-700")["id"]
    # 4 270 kg loaded, limit = min(21.35, 50) = 21.35 kg; 4 240 kg received = 30 kg short
    out = w.verify_destination(tid, "SG-700", "4240")
    assert out["status"] == "incident_reported"
    v = out["delivery"]["verification"]
    assert v["quantities_ok"] is False and v["difference_kg"] == "30.00"
    assert v["expected_net_weight"] == "4270.00" and v["difference_pct"] == "0.703"
    # (no stock was received in this test, so leaving also raised a stock_shortage incident)
    weight = [i for i in out["incidents"] if i["category"] != "stock_shortage"]
    assert [i["category"] for i in weight] == ["weight_discrepancy"]
    inc = w.c.get(f"{API}/incidents/{weight[0]['id']}", headers=w.ap).json()
    assert "30.00 kg" in inc["description"]


def test_destination_needs_its_scale_ticket(w):
    tid = w.to_arrived("SG-701")["id"]
    photo = w.upload(tid, "seal_destination", w.rp)
    wrong = w.upload(tid, "ticket_origin", w.rc, PDF, "bon.pdf")
    r = w.c.post(
        f"{API}/transports/{tid}/destination-verification",
        json={
            "observed_seal_number": "SG-701",
            "integrity": "intact",
            "photo_attachment_id": photo["id"],
            "received_net_weight": "4270",
            "ticket_attachment_id": wrong["id"],
        },
        headers=w.rp,
    )
    assert r.status_code == 422 and r.json()["code"] == "attachment_invalid"


def test_categories_need_nomenclature_permission(w):
    r = w.c.post(
        f"{API}/cargo-categories",
        json={"code": "x", "name_ro": "X", "name_en": "X"},
        headers=w.rc,
    )
    assert r.status_code == 403
    assert len(w.c.get(f"{API}/cargo-categories", headers=w.rc).json()) == 1
