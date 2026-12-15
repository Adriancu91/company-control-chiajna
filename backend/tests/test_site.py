"""Phase 5A: zones, stock lots, reception sheets, WEEE treatment balance, day close."""

from datetime import timedelta

import pytest
from sqlalchemy import text

from app.core.db import get_sessionmaker
from app.models import Incident, Partner
from app.operations.stock import local_today
from tests.conftest import auth_headers, make_user

API = "/api/v1"


class Site:
    def __init__(self, client):
        self.c = client
        for name, role in [
            ("rc", "receptionist"),
            ("lm", "logistics_manager"),
            ("ap", "management_approver"),
            ("gd", "security_guard"),
            ("dr", "driver"),
            ("cn", "commercial_negotiator"),
        ]:
            make_user(name, [role])
            setattr(self, name, auth_headers(client, name))
        admin = make_user("adm", ["admin"])
        self.adm = auth_headers(client, "adm")
        with get_sessionmaker()() as db:
            partner = Partner(name="Colector Fictiv SRL", type="supplier", created_by=admin.id)
            db.add(partner)
            db.commit()
            self.partner = str(partner.id)
        self.cat = {}
        for code, kind in [
            ("frigidere", "equipment"),
            ("fier", "fraction"),
            ("plastic", "fraction"),
            ("pierderi", "fraction"),
        ]:
            self.cat[code] = self.post(
                "/cargo-categories",
                self.adm,
                {"code": code, "name_ro": code.title(), "name_en": code, "kind": kind},
                expect=201,
            )["id"]
        self.zone = {}
        for code, kind in [("DEP", "warehouse"), ("HALA", "treatment"), ("CONT", "containers")]:
            self.zone[code] = self.post(
                "/site-zones",
                self.adm,
                {"code": code, "name": code.title(), "kind": kind},
                expect=201,
            )["id"]

    def req(self, method, path, headers, json=None, expect=200):
        r = self.c.request(method, f"{API}{path}", json=json, headers=headers)
        assert r.status_code == expect, r.text
        return r.json() if r.content else None

    def post(self, path, headers, json=None, expect=200):
        return self.req("POST", path, headers, json, expect)

    def put(self, path, headers, json=None, expect=200):
        return self.req("PUT", path, headers, json, expect)

    def get(self, path, headers, expect=200):
        return self.req("GET", path, headers, expect=expect)

    def reception(
        self,
        lines,
        gross="1000.00",
        tare="400.00",
        deductions=None,
        finalize=True,
        explanation=None,
    ):
        r = self.post(
            "/receptions",
            self.rc,
            {
                "partner_id": self.partner,
                "vehicle_plate": "b 99 fic",
                "driver_name": "Șofer Fictiv",
                "gross_kg": gross,
                "tare_kg": tare,
                "deductions": deductions or [],
                "lines": [
                    {
                        "category_id": self.cat[c],
                        "kg": kg,
                        "zone_id": self.zone["DEP"],
                        "container_type": ct,
                    }
                    for c, kg, ct in lines
                ],
            },
            expect=201,
        )
        if finalize:
            r = self.post(
                f"/receptions/{r['id']}/finalize",
                self.rc,
                {"version": r["version"], "diff_explanation": explanation},
            )
        return r


@pytest.fixture
def s(client):
    return Site(client)


def test_reception_creates_lots_and_history(s):
    r = s.reception(
        [("frigidere", "580.00", "pallet")], deductions=[{"kind": "wood", "kg": "20.00"}]
    )
    assert r["status"] == "finalized"
    assert r["vehicle_plate"] == "B99FIC"
    assert r["check"]["ok"] is True and r["check"]["diff_kg"] == "0.00"
    lot_id = r["lines"][0]["lot"]["id"]
    lot = s.get(f"/stock/lots/{lot_id}", s.rc)
    assert lot["kg"] == "580.00" and lot["status"] == "available"
    assert lot["container"] is not None and lot["source_code"] == r["code"]
    assert [m["action"] for m in lot["moves"]] == ["created"]
    # a scanned container QR finds the lot
    found = s.get(f"/stock/lookup?code={lot['container']['name']}", s.rc)
    assert [x["id"] for x in found] == [lot_id]


def test_reception_cannot_finalize_incomplete(s):
    r = s.post("/receptions", s.rc, {"partner_id": s.partner, "lines": []}, expect=201)
    assert set(r["blocking"]) == {"vehicle_missing", "weighing_missing", "lines_missing"}
    res = s.post(f"/receptions/{r['id']}/finalize", s.rc, {"version": r["version"]}, expect=409)
    assert res["code"] == "reception_incomplete"
    # gross below tare is refused
    s.put(
        f"/receptions/{r['id']}",
        s.rc,
        {
            "partner_id": s.partner,
            "gross_kg": "100.00",
            "tare_kg": "200.00",
            "version": r["version"],
        },
        expect=422,
    )


def test_reception_weight_difference_needs_explanation_and_raises_incident(s):
    # truck net 600 kg, lines 500 kg: 100 kg difference > min(3 kg, 50 kg)
    r = s.reception([("frigidere", "500.00", None)], finalize=False)
    assert r["check"]["ok"] is False and r["check"]["diff_kg"] == "100.00"
    assert "diff_explanation_missing" in r["blocking"]
    s.post(f"/receptions/{r['id']}/finalize", s.rc, {"version": r["version"]}, expect=409)
    done = s.post(
        f"/receptions/{r['id']}/finalize",
        s.rc,
        {"version": r["version"], "diff_explanation": "Apă în carcase (fictiv)"},
    )
    assert done["status"] == "finalized"
    assert [i["category"] for i in done["incidents"]] == ["weight_discrepancy"]


def test_stock_permissions(s):
    s.get("/stock/summary", s.cn)  # negotiator reads stock
    s.get("/stock/summary", s.dr, expect=403)
    s.get("/site/now", s.gd)  # the guard sees the site board
    s.get("/stock/lots", s.dr, expect=403)
    s.post("/receptions", s.gd, {"partner_id": s.partner}, expect=403)
    s.post("/treatment-ops", s.gd, {"kind": "dismantling"}, expect=403)
    s.post(f"/site/day/{local_today().isoformat()}/close", s.rc, {}, expect=403)


def test_lot_in_one_place_only_and_container_moves_together(s):
    r = s.reception([("frigidere", "300.00", "skip"), ("frigidere", "300.00", None)])
    lot_a = s.get(f"/stock/lots/{r['lines'][0]['lot']['id']}", s.rc)
    s.post(
        f"/stock/lots/{lot_a['id']}/action",
        s.rc,
        {"action": "reserve", "version": lot_a["version"]},
        expect=422,
    )  # reason needed
    res = s.post(
        f"/stock/lots/{lot_a['id']}/action",
        s.rc,
        {"action": "reserve", "reason": "Client fictiv", "version": lot_a["version"]},
    )
    assert res[0]["status"] == "reserved"
    lot_a = s.get(f"/stock/lots/{lot_a['id']}", s.rc)
    err = s.post(
        f"/stock/lots/{lot_a['id']}/action",
        s.rc,
        {"action": "block", "reason": "x", "version": lot_a["version"]},
        expect=409,
    )
    assert err["code"] == "lot_reserved"
    # a reserved lot cannot go into treatment
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    err = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"lot_id": lot_a["id"], "version": op["version"]},
        expect=409,
    )
    assert err["code"] == "lot_reserved"
    # moving the container moves the lot, with history
    moved = s.post(
        f"/stock/lots/{lot_a['id']}/action",
        s.rc,
        {"action": "move", "zone_id": s.zone["CONT"], "version": lot_a["version"]},
    )
    assert moved[0]["zone"]["id"] == s.zone["CONT"]
    actions = [m["action"] for m in s.get(f"/stock/lots/{lot_a['id']}", s.rc)["moves"]]
    assert actions == ["created", "reserve", "moved"]


def test_treatment_balance_must_be_exact(s):
    r = s.reception([("frigidere", "600.00", None)])
    lot_id = r["lines"][0]["lot"]["id"]
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    assert op["zone"]["id"] == s.zone["HALA"]
    # take part of the lot: a new lot is split off
    op = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"lot_id": lot_id, "kg": "400.00", "version": op["version"]},
    )
    taken = op["inputs"][0]["lot"]["id"]
    assert taken != lot_id
    rest = s.get(f"/stock/lots/{lot_id}", s.rc)
    assert rest["kg"] == "200.00" and rest["status"] == "available"
    assert s.get(f"/stock/lots/{taken}", s.rc)["parent"]["id"] == lot_id
    for cat, kg in [("fier", "250.00"), ("plastic", "120.00")]:
        op = s.post(
            f"/treatment-ops/{op['id']}/outputs",
            s.rc,
            {
                "category_id": s.cat[cat],
                "kg": kg,
                "zone_id": s.zone["CONT"],
                "container_type": "bigbag",
                "version": op["version"],
            },
        )
    assert op["balance"] == {"in_kg": "400.00", "out_kg": "370.00", "rest_kg": "30.00", "ok": False}
    assert op["blocking"] == ["balance_rest"]
    err = s.post(f"/treatment-ops/{op['id']}/close", s.rc, {"version": op["version"]}, expect=409)
    assert err["code"] == "balance_not_ok" and err["rest_kg"] == "30.00"
    # too much out is refused too
    over = s.post(
        f"/treatment-ops/{op['id']}/outputs",
        s.rc,
        {
            "category_id": s.cat["pierderi"],
            "kg": "31.00",
            "zone_id": s.zone["HALA"],
            "version": op["version"],
        },
    )
    assert over["blocking"] == ["balance_excess"]
    bad = next(o for o in over["outputs"] if o["kg"] == "31.00")
    op = s.post(
        f"/treatment-ops/{op['id']}/outputs/{bad['id']}/remove", s.rc, {"version": over["version"]}
    )
    op = s.post(
        f"/treatment-ops/{op['id']}/outputs",
        s.rc,
        {
            "category_id": s.cat["pierderi"],
            "kg": "30.00",
            "zone_id": s.zone["HALA"],
            "version": op["version"],
        },
    )
    assert op["balance"]["ok"] is True
    assert [o["pct"] for o in op["outputs"]] == ["62.5", "30.0", "7.5"]
    closed = s.post(f"/treatment-ops/{op['id']}/close", s.rc, {"version": op["version"]})
    assert closed["status"] == "closed"
    assert all(o["lot"] for o in closed["outputs"])
    assert s.get(f"/stock/lots/{taken}", s.rc)["status"] == "consumed"
    summary = s.get("/stock/summary", s.rc)
    assert summary["total_kg"] == "600.00"  # 200 left + 400 now as fractions
    assert summary["by_kind"] == {"equipment": "200.00", "fraction": "400.00"}


def test_treatment_cancel_returns_lots(s):
    r = s.reception([("frigidere", "600.00", None)])
    lot_id = r["lines"][0]["lot"]["id"]
    op = s.post("/treatment-ops", s.rc, {"kind": "sorting"}, expect=201)
    op = s.post(
        f"/treatment-ops/{op['id']}/inputs", s.rc, {"lot_id": lot_id, "version": op["version"]}
    )
    assert s.get(f"/stock/lots/{lot_id}", s.rc)["status"] == "in_treatment"
    # the same lot cannot be taken twice
    op2 = s.post("/treatment-ops", s.rc, {"kind": "sorting"}, expect=201)
    s.post(
        f"/treatment-ops/{op2['id']}/inputs",
        s.rc,
        {"lot_id": lot_id, "version": op2["version"]},
        expect=409,
    )
    s.post(
        f"/treatment-ops/{op['id']}/cancel", s.rc, {"version": op["version"], "reason": "greșit"}
    )
    assert s.get(f"/stock/lots/{lot_id}", s.rc)["status"] == "available"


def test_treatment_only_on_its_day(s):
    r = s.reception([("frigidere", "100.00", None)], gross="500.00", tare="400.00")
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    with get_sessionmaker()() as db:
        db.execute(text("UPDATE treatment_sessions SET day = day - 1"))
        db.commit()
    err = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"lot_id": r["lines"][0]["lot"]["id"], "version": op["version"]},
        expect=409,
    )
    assert err["code"] == "not_today"
    alerts = s.get("/site/alerts", s.lm)
    assert "treatment_open_past" in [a["kind"] for a in alerts]


def test_day_close_rules(s):
    today = local_today().isoformat()
    draft = s.post("/receptions", s.rc, {"partner_id": s.partner}, expect=201)
    status = s.get("/site/day", s.ap)
    assert status["closed"] is False and status["blocking"] == [f"reception_draft:{draft['code']}"]
    err = s.post(f"/site/day/{today}/close", s.ap, {}, expect=409)
    assert err["code"] == "day_not_ready"
    s.post(
        f"/receptions/{draft['id']}/cancel", s.rc, {"version": draft["version"], "reason": "test"}
    )
    s.reception([("frigidere", "600.00", None)])
    done = s.post(f"/site/day/{today}/close", s.ap, {"notes": "Totul în regulă (fictiv)"})
    assert done["closed"] is True
    assert done["summary"]["receptions"] == 1 and done["summary"]["received_kg"] == "600.00"
    s.post(f"/site/day/{today}/close", s.ap, {}, expect=409)
    # nothing more can be recorded on a closed day
    err = s.post("/receptions", s.rc, {"partner_id": s.partner}, expect=409)
    assert err["code"] == "day_closed"
    s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=409)
    # a future day cannot be closed
    tomorrow = (local_today() + timedelta(days=1)).isoformat()
    s.post(f"/site/day/{tomorrow}/close", s.ap, {}, expect=409)
    journal = s.get("/site/journal", s.gd)
    actions = [e["action"] for e in journal]
    assert "reception.finalized" in actions and "day.closed" in actions


def test_site_now_and_stock_moves_are_append_only(s):
    s.reception([("frigidere", "600.00", "pallet")])
    now = s.get("/site/now", s.gd)
    assert now["stock_kg"] == "600.00"
    assert now["incidents"] == []  # guard sees only what incident.read allows
    dep = next(z for z in now["zones"] if z["code"] == "DEP")
    assert dep["lots"] == 1 and dep["containers"] == 1
    with get_sessionmaker()() as db:
        with pytest.raises(Exception, match="append-only"):
            db.execute(text("UPDATE stock_moves SET reason = 'x'"))
        db.rollback()
        assert db.query(Incident).count() == 0


def test_first_treatment_ops_of_the_day_can_start_at_once(s):
    # Regression (found by the e2e run): two people starting the day's first operation together
    # must both get an operation in the same day session, not a 500 on the unique day.
    from concurrent.futures import ThreadPoolExecutor

    def start(_):
        r = s.c.post(f"{API}/treatment-ops", json={"kind": "sorting"}, headers=s.rc)
        return r.status_code, r.json()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(start, range(4)))
    assert [code for code, _ in results] == [201] * 4, results
    assert len({body["code"] for _, body in results}) == 4
    with get_sessionmaker()() as db:
        n = db.execute(text("select count(*) from treatment_sessions")).scalar_one()
    assert n == 1


def test_treatment_from_stock_without_lot_takes_oldest_lots_and_blocks_them(s):
    a = s.reception([("frigidere", "300.00", None)], gross="700.00", tare="400.00")
    b = s.reception([("frigidere", "200.00", None)], gross="600.00", tare="400.00")
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    opts = s.get("/treatment-options", s.rc)
    fr = next(c for c in opts["input_categories"] if c["category"]["id"] == s.cat["frigidere"])
    assert fr["kg"] == "500.00" and fr["lots"] == 2
    # more than there is: refused, nothing taken
    s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"category_id": s.cat["frigidere"], "kg": "600", "version": op["version"]},
        expect=409,
    )
    op = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"category_id": s.cat["frigidere"], "kg": "350", "version": op["version"]},
    )
    assert [i["kg"] for i in op["inputs"]] == ["300.00", "50.00"]
    first = a["lines"][0]["lot"]["id"]
    second = b["lines"][0]["lot"]["id"]
    assert s.get(f"/stock/lots/{first}", s.rc)["status"] == "in_treatment"
    assert s.get(f"/stock/lots/{second}", s.rc)["kg"] == "150.00"
    # a started lot is out of stock and counted as blocked until the operation ends
    summary = s.get("/stock/summary", s.rc)
    assert summary["total_kg"] == "150.00"
    assert summary["blocked_kg"] == "350.00" and summary["blocked_lots"] == 2


def test_quick_category_from_reception(s):
    c = s.post(
        "/reception-options/categories",
        s.rc,
        {
            "name": "Boilere și centrale",
            "kind": "equipment",
            "waste_code": "20 01 36",
            "product_code": "PRD-77",
            "ref_lot": "FZ-12",
        },
        expect=201,
    )
    assert c["code"] == "boilere_si_centrale" and c["product_code"] == "PRD-77"
    assert c["ref_lot"] == "FZ-12"
    s.post("/reception-options/categories", s.rc, {"name": "boilere și  centrale"}, expect=409)
    s.post("/reception-options/categories", s.gd, {"name": "Altceva"}, expect=403)


def test_live_board_counts_the_day_and_shows_the_feed(s):
    s.reception([("frigidere", "300.00", None)], gross="700.00", tare="400.00")
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"category_id": s.cat["frigidere"], "kg": "100", "version": op["version"]},
    )
    live = s.get("/site/live", s.ap)
    assert live["today"]["receptions"] == 1
    assert live["today"]["received_kg"] == "300.00"
    assert live["today"]["trucks_out"] == 0 and live["today"]["shipped_kg"] == "0"
    assert live["held_kg"] == "100.00"
    assert live["now"]["stock_kg"] == "200.00"
    assert live["feed"], "the day's activity is listed, newest first"
    s.get("/site/live", s.dr, expect=403)


def test_documents_download_as_pdf_with_the_same_access_rules(s):
    r = s.reception([("frigidere", "300.00", "pallet")], gross="700.00", tare="400.00")
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    op = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"category_id": s.cat["frigidere"], "kg": "100", "version": op["version"]},
    )
    lot = r["lines"][0]["lot"]["id"]
    for path in (
        f"/receptions/{r['id']}/pdf",
        f"/treatment-ops/{op['id']}/pdf",
        f"/site/day/{local_today().isoformat()}/pdf",
        f"/stock/lots/{lot}/label.pdf",
    ):
        res = s.c.get(f"{API}{path}", headers=s.rc)
        assert res.status_code == 200, (path, res.text)
        assert res.headers["content-type"] == "application/pdf"
        assert res.headers["content-disposition"].startswith("attachment;")
        assert res.content.startswith(b"%PDF")
        # the driver sees none of these documents
        assert s.c.get(f"{API}{path}", headers=s.dr).status_code in (403, 404), path


def test_category_stock_shows_where_each_kilogram_came_from(s):
    a = s.reception([("frigidere", "300.00", None)], gross="700.00", tare="400.00")
    s.reception([("frigidere", "200.00", None)], gross="600.00", tare="400.00")
    # part of the first lot is dismantled into iron; the split keeps the purchase as origin
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling"}, expect=201)
    op = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"category_id": s.cat["frigidere"], "kg": "100", "version": op["version"]},
    )
    op = s.post(
        f"/treatment-ops/{op['id']}/outputs",
        s.rc,
        {
            "category_id": s.cat["fier"],
            "kg": "100",
            "zone_id": s.zone["DEP"],
            "version": op["version"],
        },
    )
    s.post(f"/treatment-ops/{op['id']}/close", s.rc, {"version": op["version"]})
    fr = s.get(f"/stock/categories/{s.cat['frigidere']}/origin", s.rc)
    assert fr["kg"] == "400.00"
    assert [(x["source"], x["kg"]) for x in fr["lines"]] == [
        ("reception", "200.00"),
        ("reception", "200.00"),
    ]
    assert fr["lines"][0]["code"] == a["code"]  # same weight: by document number
    assert {x["label"] for x in fr["lines"]} == {"Colector Fictiv SRL"}
    fe = s.get(f"/stock/categories/{s.cat['fier']}/origin", s.rc)
    assert len(fe["lines"]) == 1
    line = fe["lines"][0]
    assert line["source"] == "treatment" and line["label"] == "Dezmembrare"
    assert line["code"] == op["code"] and line["kg"] == "100.00"
    assert line["input_lots"] == [a["lines"][0]["lot"]["name"]]
    s.get(f"/stock/categories/{s.cat['fier']}/origin", s.dr, expect=403)


def test_new_supplier_and_carrier_from_the_reception_are_remembered(s):
    sup = s.post("/reception-options/partners", s.rc, {"name": "Furnizor  Nou Fictiv"}, expect=201)
    car = s.post(
        "/reception-options/partners",
        s.rc,
        {"name": "Transport Fictiv SRL", "type": "carrier"},
        expect=201,
    )
    # the same name again (any letter case) is refused, so nothing is doubled
    r = s.c.post(
        f"{API}/reception-options/partners", json={"name": "furnizor nou fictiv"}, headers=s.rc
    )
    assert r.status_code == 409 and r.json()["code"] == "partner_exists"
    assert sup["name"] == "Furnizor Nou Fictiv"
    s.post("/reception-options/partners", s.dr, {"name": "Altul Fictiv"}, expect=403)
    rec = s.post(
        "/receptions",
        s.rc,
        {
            "partner_id": sup["id"],
            "carrier_id": car["id"],
            "vehicle_plate": "if 22 trn",
            "driver_name": "Șofer Transportator",
            "lines": [],
        },
        expect=201,
    )
    assert rec["carrier"]["name"] == "Transport Fictiv SRL"
    opts = s.get("/reception-options", s.rc)
    assert sup["id"] in [p["id"] for p in opts["partners"]]
    assert [c["id"] for c in opts["carriers"]] == [car["id"]]
    truck = next(v for v in opts["recent_vehicles"] if v["plate"] == "IF22TRN")
    assert truck["driver_name"] == "Șofer Transportator" and truck["carrier_id"] == car["id"]
