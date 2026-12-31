"""Existing stock: estimated opening lots, then counts that correct the stock and keep history."""

from tests.test_site import Site


def test_opening_stock_then_counts_correct_it(client):
    s = Site(client)
    z, cat = s.zone["DEP"], s.cat["fier"]
    lot = s.post(
        "/stock/opening",
        s.lm,
        {"category_id": cat, "zone_id": z, "kg": "10000", "note": "grămada de lângă hală"},
        expect=201,
    )
    assert lot["estimated"] is True and lot["source"] == "opening"
    summ = s.get("/stock/summary", s.lm)
    assert float(summ["estimated_kg"]) == 10000 and float(summ["total_kg"]) == 10000
    # only people who manage stock may type it in
    s.post("/stock/opening", s.gd, {"category_id": cat, "zone_id": z, "kg": "1"}, expect=403)

    # count finds less: the difference leaves the stock, the zone is no longer an estimate
    prev = s.get(f"/stock/count-preview?zone_id={z}&category_id={cat}", s.lm)
    assert float(prev["system_kg"]) == 10000 and float(prev["estimated_kg"]) == 10000
    c = s.post(
        "/stock/counts",
        s.lm,
        {"category_id": cat, "zone_id": z, "counted_kg": "8750.5"},
        expect=201,
    )
    assert float(c["diff_kg"]) == -1249.5
    summ = s.get("/stock/summary", s.lm)
    assert float(summ["total_kg"]) == 8750.5 and float(summ["estimated_kg"]) == 0

    # count finds more: a new lot for the surplus
    c = s.post(
        "/stock/counts", s.lm, {"category_id": cat, "zone_id": z, "counted_kg": "9000"}, expect=201
    )
    assert float(c["diff_kg"]) == 249.5
    assert float(s.get("/stock/summary", s.lm)["total_kg"]) == 9000
    hist = s.get("/stock/counts", s.lm)
    assert [float(h["diff_kg"]) for h in hist] == [249.5, -1249.5]


def test_stock_history_and_moves_follow_the_lots(client):
    s = Site(client)
    z, cat = s.zone["DEP"], s.cat["fier"]
    lot = s.post(
        "/stock/opening", s.lm, {"category_id": cat, "zone_id": z, "kg": "1000"}, expect=201
    )
    s.post(
        "/stock/counts", s.lm, {"category_id": cat, "zone_id": z, "counted_kg": "900"}, expect=201
    )
    hist = s.get("/stock/history", s.lm)
    assert len(hist) == 7
    # the last day always equals the live stock; nothing was on site before today
    assert float(hist[-1]["kg"]) == float(s.get("/stock/summary", s.lm)["total_kg"]) == 900
    assert float(hist[0]["kg"]) == 0
    # a blocked lot leaves the usable stock, in the history too
    s.post(
        f"/stock/lots/{lot['id']}/action",
        s.lm,
        {
            "action": "block",
            "reason": "umed",
            "version": s.get(f"/stock/lots/{lot['id']}", s.lm)["version"],
        },
    )
    assert float(s.get("/stock/history?days=2", s.lm)[-1]["kg"]) == 0
    moves = s.get("/stock/moves?limit=1", s.lm)
    assert [(m["action"], m["lot_code"], float(m["kg"])) for m in moves] == [
        ("block", lot["code"], 900)
    ]
