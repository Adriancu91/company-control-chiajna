"""SIATD deadlines: WEEE receipts must be confirmed in the national system in 15 days."""

from datetime import timedelta

from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.jobs import siatd_reminders
from app.models import CargoCategory, Notification, Reception
from app.operations.siatd import flow_of
from app.operations.stock import local_today
from tests.test_site import Site


def test_flow_is_read_from_the_waste_code():
    assert flow_of("20 01 23*") == "weee"
    assert flow_of("160214") == "weee"
    assert flow_of("16 06 01*") == "batteries"
    assert flow_of("15 01 02") == "packaging"
    assert flow_of("16 01 03") == "tyres"
    assert flow_of("17 04 05") is None  # iron and steel: not a SIATD flow
    assert flow_of(None) is None


def test_weee_reception_shows_deadline_alert_reminder_and_confirmation(client):
    s = Site(client)
    with get_sessionmaker()() as db:
        cat = db.execute(
            select(CargoCategory).where(CargoCategory.code == "frigidere")
        ).scalar_one()
        cat.waste_code = "20 01 23*"
        db.commit()
    r = s.reception([("frigidere", "600.00", None)], finalize=False)
    assert r["siatd"] is None  # draft: nothing to confirm yet
    r = s.post(
        f"/receptions/{r['id']}/finalize",
        s.rc,
        {"version": r["version"], "diff_explanation": "test"},
    )
    assert r["siatd"]["flow"] == "weee" and r["siatd"]["days"] == 15
    assert r["siatd"]["days_left"] == 15 and r["siatd"]["confirmed_at"] is None

    # 13 days later: 2 days left -> alert on the site and one reminder (not two)
    with get_sessionmaker()() as db:
        rec = db.get(Reception, r["id"])
        rec.day = local_today() - timedelta(days=13)
        db.commit()
    pend = s.get("/siatd/pending", s.rc)
    assert [x["reception_code"] for x in pend] == [r["code"]] and pend[0]["days_left"] == 2
    alerts = s.get("/site/alerts", s.ap)
    assert any(a["kind"] == "siatd_due" and a["days_left"] == 2 for a in alerts)
    with get_sessionmaker()() as db:
        assert siatd_reminders(db) == 1
        assert siatd_reminders(db) == 0
        db.commit()
        assert db.execute(select(Notification).where(Notification.title.like("SIATD%"))).first()

    # the receptionist records the SIATD code: it leaves the list; others cannot
    s.post(f"/receptions/{r['id']}/siatd", s.dr, {"code": "ST-123456"}, expect=403)
    s.post(f"/receptions/{r['id']}/siatd", s.rc, {"code": "ST-123456"}, expect=204)
    assert s.get("/siatd/pending", s.rc) == []
    done = s.get(f"/receptions/{r['id']}", s.rc)
    assert done["siatd"]["code"] == "ST-123456" and done["siatd"]["confirmed_at"]
