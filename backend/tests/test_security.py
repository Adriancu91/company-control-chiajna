"""Phase 4: gate (visitors, personal vehicles), property removals, guard shifts, incidents."""

import io
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.core.db import get_sessionmaker
from app.jobs import ANONYMISED_NAME, anonymize_visitors, check_shifts
from app.models import AuditEvent, Incident, SecurityShift
from app.operations.shifts import compute_coverage
from tests.conftest import auth_headers, make_user

API = "/api/v1"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 200
QUEUED = {"X-CCC-Queued": "1"}


class Gate:
    def __init__(self, client):
        self.c = client
        for name, role in [
            ("gd", "security_guard"),
            ("gd2", "security_guard"),
            ("rc", "receptionist"),
            ("lm", "logistics_manager"),
            ("lm2", "logistics_manager"),
            ("dr", "driver"),
            ("dr2", "driver"),
            ("ap", "management_approver"),
            ("ap2", "management_approver"),
        ]:
            u = make_user(name, [role])
            setattr(self, f"{name}_id", str(u.id))
            setattr(self, name, auth_headers(client, name))

    def req(self, method, path, headers, json=None, expect=200, **kw):
        r = self.c.request(method, f"{API}{path}", json=json, headers=headers, **kw)
        assert r.status_code == expect, r.text
        return r.json() if r.content else None

    def post(self, path, headers, json=None, expect=200, **kw):
        return self.req("POST", path, headers, json, expect, **kw)

    def get(self, path, headers, expect=200):
        return self.req("GET", path, headers, expect=expect)

    def photo(self, entity_type, entity_id, purpose, headers, expect=201):
        r = self.c.post(
            f"{API}/attachments",
            data={"entity_type": entity_type, "entity_id": entity_id, "purpose": purpose},
            files={"file": ("foto.jpg", io.BytesIO(JPEG), "application/octet-stream")},
            headers=headers,
        )
        assert r.status_code == expect, r.text
        return r.json()

    def visit(self, purpose="delivery", host=None, **extra):
        body = {"full_name": "Ion Vizitator", "company": "Firma Fictivă SRL", "purpose": purpose}
        if host:
            body["host_user_id"] = host
        body.update(extra)
        return self.post("/visits", self.gd, body, 201)


@pytest.fixture
def g(client):
    return Gate(client)


# ---------------------------------------------------------------- visitors


def test_delivery_visitor_enters_and_leaves_without_authorization(g):
    v = g.visit(vehicle_registration="b 99 abc")
    assert v["authorization_status"] == "not_required"
    assert v["code"].startswith("VIZ-")
    assert v["vehicle_registration"] == "B99ABC"
    inside = g.get("/visits?scope=inside", g.gd)
    assert [x["id"] for x in inside] == [v["id"]]
    out = g.post(f"/visits/{v['id']}/exit", g.gd, {})
    assert out["exit_at"] and out["exit_guard"]["id"] == g.gd_id
    assert g.get("/visits?scope=inside", g.gd) == []
    g.post(f"/visits/{v['id']}/exit", g.gd, {}, 409)


def test_meeting_needs_the_person_visited_to_authorize(g):
    r = g.c.post(
        f"{API}/visits", json={"full_name": "Ana Test", "purpose": "meeting"}, headers=g.gd
    )
    assert r.status_code == 422 and r.json()["code"] == "host_required"
    v = g.visit("meeting", host=g.rc_id)
    assert v["authorization_status"] == "pending"
    pending = g.get("/visits?scope=pending", g.rc)
    assert [x["id"] for x in pending] == [v["id"]] and pending[0]["can_authorize"]
    # the guard has no authorization right; approvals never come from the offline queue
    g.post(f"/visits/{v['id']}/authorization", g.gd, {"decision": "authorized"}, 403)
    g.post(
        f"/visits/{v['id']}/authorization",
        {**g.rc, **QUEUED},
        {"decision": "authorized"},
        409,
    )
    done = g.post(f"/visits/{v['id']}/authorization", g.rc, {"decision": "authorized"})
    assert done["authorization_status"] == "authorized"
    assert done["authorized_by"]["id"] == g.rc_id
    g.post(f"/visits/{v['id']}/authorization", g.ap, {"decision": "refused"}, 409)


def test_offline_entry_keeps_phone_time_and_is_not_duplicated(g):
    phone = (datetime.now(UTC) - timedelta(minutes=7)).isoformat()
    headers = {**g.gd, "Idempotency-Key": "visit-offline-1", **QUEUED}
    body = {"full_name": "Offline Vizitator", "purpose": "delivery", "client_at": phone}
    a = g.post("/visits", headers, body, 201)
    b = g.post("/visits", headers, body, 201)
    assert a["id"] == b["id"] and a["entry_client_at"]
    assert len(g.get("/visits?scope=inside", g.gd)) == 1


def test_returning_visitor_is_found_and_reused(g):
    v = g.visit()
    g.post(f"/visits/{v['id']}/exit", g.gd, {})
    found = g.get("/visitors?q=fictiv", g.gd)
    assert found[0]["id"] == v["visitor"]["id"] and found[0]["last_visit_at"]
    again = g.post("/visits", g.gd2, {"visitor_id": v["visitor"]["id"], "purpose": "delivery"}, 201)
    assert again["visitor"]["full_name"] == "Ion Vizitator"


def test_visitor_data_needs_gate_rights(g):
    g.visit()
    g.get("/visits?scope=inside", g.dr, 403)
    g.post("/visits", g.dr, {"full_name": "X Y Z", "purpose": "delivery"}, 403)
    g.get("/visitors?q=Ion", g.dr, 403)


def test_audit_log_holds_no_visitor_personal_data(g):
    g.visit("meeting", host=g.rc_id, id_document_last4="1234")
    with get_sessionmaker()() as db:
        for ev in db.execute(select(AuditEvent)).scalars():
            blob = f"{ev.before}{ev.after}"
            assert "Ion Vizitator" not in blob and "1234" not in blob


def test_visitor_data_is_anonymised_after_retention(g):
    old = g.visit()
    g.post(f"/visits/{old['id']}/exit", g.gd, {})
    inside = g.post("/visits", g.gd, {"full_name": "Încă Înăuntru", "purpose": "delivery"}, 201)
    recent = g.post("/visits", g.gd, {"full_name": "Vizită Recentă", "purpose": "delivery"}, 201)
    g.post(f"/visits/{recent['id']}/exit", g.gd, {})
    with get_sessionmaker()() as db:
        long_ago = datetime.now(UTC) - timedelta(days=100)
        db.execute(text("UPDATE visitors SET created_at = :t"), {"t": long_ago})
        db.execute(
            text("UPDATE visits SET entry_at = :t, exit_at = :t WHERE id IN (:a)"),
            {"t": long_ago, "a": old["id"]},
        )
        db.execute(
            text("UPDATE visits SET entry_at = :t WHERE id = :b"),
            {"t": long_ago, "b": inside["id"]},
        )
        db.commit()
        assert anonymize_visitors(db) == 1
        db.commit()
        assert anonymize_visitors(db) == 0
    v = g.get(f"/visits/{old['id']}", g.gd)
    assert v["visitor"]["full_name"] == ANONYMISED_NAME and v["visitor"]["anonymized"]
    assert v["visitor"]["company"] is None and v["vehicle_registration"] is None
    assert g.get(f"/visits/{inside['id']}", g.gd)["visitor"]["full_name"] == "Încă Înăuntru"
    assert g.get(f"/visits/{recent['id']}", g.gd)["visitor"]["full_name"] == "Vizită Recentă"
    assert g.get("/visitors?q=Ion", g.gd) == []


def test_unauthorized_visitor_incident_from_the_gate(g):
    v = g.visit("meeting", host=g.rc_id)
    inc = g.post(
        "/incidents",
        g.gd,
        {
            "category": "unauthorized_visitor",
            "description": "Vizitatorul a intrat fără autorizare (test).",
            "source_type": "visit",
            "source_id": v["id"],
        },
        201,
    )
    assert inc["source_code"] == v["code"] and inc["responsible"]["id"] == g.rc_id
    assert g.get(f"/visits/{v['id']}", g.gd)["incidents"][0]["code"] == inc["code"]
    g.post(
        "/incidents",
        g.dr,
        {
            "category": "other",
            "description": "Nu am acces la vizită.",
            "source_type": "visit",
            "source_id": v["id"],
        },
        404,
    )


# ---------------------------------------------------------------- personal vehicles


def test_personal_car_enters_only_with_an_approved_valid_exception(g, client):
    g.post("/vehicles", g.lm, {"registration": "B-77-FIR", "kind": "van", "owner": "company"}, 201)
    assert g.get("/gate/vehicle-check?registration=b77fir", g.gd)["result"] == "company_vehicle"
    assert g.get("/gate/vehicle-check?registration=IF12ABC", g.gd)["result"] == "none"
    today = date.today()
    e = g.post(
        "/vehicle-exceptions",
        g.dr,
        {
            "vehicle_registration": "if-12-abc",
            "reason": "Program prelungit, fără transport public (test).",
            "valid_from": str(today),
            "valid_to": str(today + timedelta(days=30)),
        },
        201,
    )
    assert e["status"] == "pending" and e["employee"]["id"] == g.dr_id
    assert g.get("/gate/vehicle-check?registration=IF12ABC", g.gd)["result"] == "none"
    g.post(f"/vehicle-exceptions/{e['id']}/decision", g.dr, {"decision": "approved"}, 403)
    g.post(
        f"/vehicle-exceptions/{e['id']}/decision",
        {**g.ap, **QUEUED},
        {"decision": "approved"},
        409,
    )
    ok = g.post(f"/vehicle-exceptions/{e['id']}/decision", g.ap, {"decision": "approved"})
    assert ok["status"] == "approved"
    check = g.get("/gate/vehicle-check?registration=IF12ABC", g.gd)
    assert check["result"] == "exception" and check["detail"] == "Dr"
    g.post(f"/vehicle-exceptions/{e['id']}/decision", g.ap2, {"decision": "revoked"})
    assert g.get("/gate/vehicle-check?registration=IF12ABC", g.gd)["result"] == "none"
    # an approver cannot approve their own car
    own = g.post(
        "/vehicle-exceptions",
        g.ap,
        {
            "vehicle_registration": "B-55-APR",
            "reason": "Mașina proprie (test).",
            "valid_from": str(today),
            "valid_to": str(today),
        },
        201,
    )
    g.post(f"/vehicle-exceptions/{own['id']}/decision", g.ap, {"decision": "approved"}, 403)
    # a driver only sees their own requests
    assert {x["id"] for x in g.get("/vehicle-exceptions", g.dr2)} == set()


# ---------------------------------------------------------------- property removals


def _removal(g, headers=None):
    return g.post(
        "/removals",
        headers or g.lm,
        {
            "reason": "Laptop defect trimis la service (test).",
            "destination": "Service Fictiv SRL",
            "items": [{"description": "Laptop fictiv", "quantity": "1", "unit": "buc"}],
        },
        201,
    )


def test_property_removal_full_flow(g):
    r = _removal(g)
    assert r["status"] == "draft" and set(r["actions"]) == {"edit", "submit", "cancel"}
    v = r["version"]
    res = g.c.post(f"{API}/removals/{r['id']}/submit", json={"version": v}, headers=g.lm)
    assert res.status_code == 422 and res.json()["code"] == "photo_required"
    g.photo("removal", r["id"], "removal_before", g.lm)
    r = g.post(f"/removals/{r['id']}/submit", g.lm, {"version": v})
    assert r["status"] == "pending_approval"
    # the guard cannot let goods out before approval
    gate_photo = g.photo("removal", r["id"], "removal_gate", g.gd)
    g.post(
        f"/removals/{r['id']}/gate-check",
        g.gd,
        {"matches": True, "gate_photo_id": gate_photo["id"], "version": r["version"]},
        409,
    )
    g.post(
        f"/removals/{r['id']}/decision",
        {**g.ap, **QUEUED},
        {"decision": "approved", "version": r["version"]},
        409,
    )
    r = g.post(
        f"/removals/{r['id']}/decision", g.ap, {"decision": "approved", "version": r["version"]}
    )
    assert r["status"] == "approved" and r["approved_by"]["id"] == g.ap_id
    assert g.get("/removals?scope=gate", g.gd)[0]["actions"] == ["gate_check"]
    r = g.post(
        f"/removals/{r['id']}/gate-check",
        g.gd,
        {"matches": True, "gate_photo_id": gate_photo["id"], "version": r["version"]},
    )
    assert r["status"] == "completed" and r["gate_checked_by"]["id"] == g.gd_id


def test_removal_rules_self_approval_and_mismatch(g):
    r = _removal(g, g.ap)
    g.photo("removal", r["id"], "removal_before", g.ap)
    r = g.post(f"/removals/{r['id']}/submit", g.ap, {"version": r["version"]})
    g.post(
        f"/removals/{r['id']}/decision",
        g.ap,
        {"decision": "approved", "version": r["version"]},
        403,
    )
    res = g.c.post(
        f"{API}/removals/{r['id']}/decision",
        json={"decision": "rejected", "version": r["version"]},
        headers=g.ap2,
    )
    assert res.status_code == 422 and res.json()["code"] == "comment_required"
    r = g.post(
        f"/removals/{r['id']}/decision", g.ap2, {"decision": "approved", "version": r["version"]}
    )
    gate_photo = g.photo("removal", r["id"], "removal_gate", g.gd)
    r = g.post(
        f"/removals/{r['id']}/gate-check",
        g.gd,
        {
            "matches": False,
            "notes": "Ies două laptopuri, nu unul.",
            "gate_photo_id": gate_photo["id"],
            "version": r["version"],
        },
    )
    assert r["status"] == "approved" and r["incidents"][0]["category"] == "unapproved_removal"
    with get_sessionmaker()() as db, pytest.raises(Exception, match="ck_removal_approver"):
        db.execute(
            text("UPDATE property_removal_requests SET approved_by = requested_by WHERE id = :i"),
            {"i": r["id"]},
        )
        db.flush()


def test_removals_are_private_to_requester_and_gate(g):
    r = _removal(g, g.dr)
    g.get(f"/removals/{r['id']}", g.dr2, 404)
    assert g.get("/removals", g.dr2) == []
    g.get(f"/removals/{r['id']}", g.dr)
    # drafts stay with the requester
    assert g.get("/removals", g.ap) == []
    g.photo("removal", r["id"], "removal_before", g.dr2, 404)


# ---------------------------------------------------------------- shifts


def _post(g):
    return g.post("/security-posts", g.ap, {"name": "Poarta principală"}, 201)


def _plan(g, post, user, start, hours=12, expect=201):
    return g.post(
        "/shifts",
        g.ap,
        {
            "post_id": post["id"],
            "planned_user_id": user,
            "planned_start": start.isoformat(),
            "planned_end": (start + timedelta(hours=hours)).isoformat(),
        },
        expect,
    )


def test_shift_planning_rejects_overlaps_and_non_guards(g):
    post = _post(g)
    start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=1)
    _plan(g, post, g.gd_id, start)
    res = g.c.post(
        f"{API}/shifts",
        json={
            "post_id": post["id"],
            "planned_user_id": g.gd2_id,
            "planned_start": (start + timedelta(hours=6)).isoformat(),
            "planned_end": (start + timedelta(hours=18)).isoformat(),
        },
        headers=g.ap,
    )
    assert res.status_code == 409 and res.json()["code"] == "shift_overlap"
    _plan(g, post, g.dr_id, start + timedelta(hours=12), expect=422)
    _plan(g, post, g.gd2_id, start + timedelta(hours=12))
    _plan(g, post, g.gd2_id, start + timedelta(hours=30), hours=20, expect=422)
    g.post("/shifts", g.gd, {}, 403)


def test_guard_starts_logs_and_hands_over(g):
    post = _post(g)
    now = datetime.now(UTC).replace(microsecond=0)
    first = _plan(g, post, g.gd_id, now - timedelta(hours=5, minutes=50), hours=6)
    second = _plan(g, post, g.gd2_id, now + timedelta(minutes=10), hours=6)
    g.post(f"/shifts/{first['id']}/start", g.gd2, {}, 409)  # not their shift
    cur = g.get("/shifts/current", g.gd)
    assert cur["id"] == first["id"] and cur["can_start"]
    sh = g.post(f"/shifts/{first['id']}/start", g.gd, {})
    assert sh["status"] == "active" and sh["actual_user"]["id"] == g.gd_id
    offline = {**g.gd, "Idempotency-Key": "log-1", **QUEUED}
    body = {
        "kind": "round",
        "text": "Rond perimetru, totul în regulă.",
        "client_at": now.isoformat(),
    }
    g.post(f"/shifts/{first['id']}/logs", offline, body, 201)
    sh = g.post(f"/shifts/{first['id']}/logs", offline, body, 201)
    assert len(sh["logs"]) == 1 and sh["logs"][0]["client_logged_at"]
    g.post(f"/shifts/{first['id']}/logs", g.gd2, {"kind": "other", "text": "nu e tura mea"}, 409)
    sh = g.post(
        f"/shifts/{first['id']}/end",
        g.gd,
        {"handover_notes": "Poarta 2 blocată, cheia la recepție.", "version": sh["version"]},
    )
    assert sh["status"] == "completed" and sh["logs"][-1]["kind"] == "handover"
    nxt = g.get("/shifts/current", g.gd2)
    assert nxt["id"] == second["id"]
    assert nxt["previous_handover"] == "Poarta 2 blocată, cheia la recepție."
    res = g.c.post(f"{API}/shifts/{second['id']}/start", json={}, headers=g.gd2)
    assert res.status_code == 409 and res.json()["code"] == "handover_ack_required"
    sh = g.post(f"/shifts/{second['id']}/start", g.gd2, {"handover_ack": True})
    assert sh["previous_guard"]["id"] == g.gd_id
    with get_sessionmaker()() as db, pytest.raises(Exception, match="append-only|not allowed"):
        db.execute(text("UPDATE security_logs SET text = 'altceva'"))
        db.flush()


def test_shift_cannot_start_too_early(g):
    post = _post(g)
    later = _plan(g, post, g.gd_id, datetime.now(UTC) + timedelta(hours=2))
    res = g.c.post(f"{API}/shifts/{later['id']}/start", json={}, headers=g.gd)
    assert res.status_code == 409 and res.json()["code"] == "no_planned_shift"


def test_shift_not_started_after_15_minutes_raises_an_incident(g):
    post = _post(g)
    now = datetime.now(UTC)
    late = _plan(g, post, g.gd_id, now - timedelta(minutes=20), hours=8)
    ok = _plan(g, post, g.gd2_id, now + timedelta(hours=9), hours=8)
    with get_sessionmaker()() as db:
        assert check_shifts(db) == 1
        db.commit()
        assert check_shifts(db) == 0
        db.commit()
        inc = db.execute(select(Incident).where(Incident.category == "missing_shift")).scalar_one()
        assert inc.reported_by is None and inc.auto_generated
        assert str(inc.responsible_user_id) == g.gd_id
        assert db.get(SecurityShift, ok["id"]).status == "planned"
    sh = g.get(f"/shifts/{late['id']}", g.ap)
    assert sh["status"] == "missed" and sh["incidents"][0]["category"] == "missing_shift"
    # the guard may still start late; the incident stays for management
    assert g.post(f"/shifts/{late['id']}/start", g.gd, {})["status"] == "active"
    listed = g.get("/incidents?status=open", g.ap)
    assert listed[0]["reported_by"] is None and listed[0]["source_code"] == "Poarta principală"


def test_coverage_report_shows_real_hours_and_gaps(g, db):
    post = _post(g)
    day = datetime(2030, 3, 4, 5, 0, tzinfo=UTC)  # 07:00 in Bucharest
    a = _plan(g, post, g.gd_id, day, hours=12)
    _plan(g, post, g.gd2_id, day + timedelta(hours=12), hours=6)
    db.execute(
        text("UPDATE security_shifts SET actual_start = :s, actual_end = :e WHERE id = :i"),
        {"s": day + timedelta(hours=1), "e": day + timedelta(hours=12), "i": a["id"]},
    )
    db.commit()
    cov = compute_coverage(db, day, day + timedelta(days=1), day + timedelta(days=2))
    assert cov.total_hours == 24 and cov.planned_hours == 18 and cov.actual_hours == 11
    assert cov.planned_pct == 75.0
    assert [(gp.start, gp.hours) for gp in cov.gaps] == [(day + timedelta(hours=18), 6.0)]
    api = g.get(f"/shifts/coverage?start={day.isoformat().replace('+', '%2B')}&days=1", g.ap)
    assert api["planned_hours"] == 18 and len(api["gaps"]) == 1


# ---------------------------------------------------------------- incidents


def test_incident_investigation_workflow(g):
    inc = g.post(
        "/incidents",
        g.gd,
        {"category": "other", "description": "Gard rupt lângă poarta 2 (test)."},
        201,
    )
    assert "assign" in g.get(f"/incidents/{inc['id']}", g.lm)["actions"]
    investigators = {x["id"] for x in g.get("/incident-investigators", g.lm)}
    assert g.lm2_id in investigators and g.gd_id not in investigators
    res = g.c.post(
        f"{API}/incidents/{inc['id']}/assign",
        json={"investigator_user_id": g.gd_id, "version": inc["version"]},
        headers=g.lm,
    )
    assert res.status_code == 422
    inc = g.post(
        f"/incidents/{inc['id']}/assign",
        g.lm,
        {"investigator_user_id": g.lm2_id, "version": inc["version"]},
    )
    assert inc["status"] == "under_investigation" and inc["investigator"]["id"] == g.lm2_id
    g.post(
        f"/incidents/{inc['id']}/propose",
        g.lm,
        {"resolution_notes": "Nu sunt investigatorul.", "version": inc["version"]},
        409,
    )
    inc = g.post(
        f"/incidents/{inc['id']}/propose",
        g.lm2,
        {"resolution_notes": "Gard reparat de firma de mentenanță.", "version": inc["version"]},
    )
    assert inc["status"] == "awaiting_approval"
    g.post(
        f"/incidents/{inc['id']}/decision",
        g.lm2,
        {"decision": "approved", "version": inc["version"]},
        403,
    )
    res = g.c.post(
        f"{API}/incidents/{inc['id']}/decision",
        json={"decision": "rejected", "version": inc["version"]},
        headers=g.ap,
    )
    assert res.status_code == 422
    inc = g.post(
        f"/incidents/{inc['id']}/decision",
        g.ap,
        {"decision": "rejected", "comment": "Lipsește poza.", "version": inc["version"]},
    )
    assert inc["status"] == "under_investigation"
    inc = g.post(
        f"/incidents/{inc['id']}/propose",
        g.lm2,
        {"resolution_notes": "Gard reparat, poză atașată.", "version": inc["version"]},
    )
    g.post(
        f"/incidents/{inc['id']}/decision",
        {**g.ap, **QUEUED},
        {"decision": "approved", "version": inc["version"]},
        409,
    )
    inc = g.post(
        f"/incidents/{inc['id']}/decision",
        g.ap,
        {"decision": "approved", "version": inc["version"]},
    )
    assert inc["status"] == "closed" and inc["closed_by"]["id"] == g.ap_id
    assert [h["to_status"] for h in inc["history"]] == [
        "open",
        "under_investigation",
        "awaiting_approval",
        "under_investigation",
        "awaiting_approval",
        "closed",
    ]
    # the investigator sees the incident
    assert g.get(f"/incidents/{inc['id']}", g.lm2)["code"] == inc["code"]


def test_reporter_cannot_investigate_own_incident(g):
    inc = g.post(
        "/incidents", g.lm, {"category": "other", "description": "Raportat de mine (test)."}, 201
    )
    assert "assign" not in inc["actions"]
    res = g.c.post(
        f"{API}/incidents/{inc['id']}/assign",
        json={"investigator_user_id": g.lm2_id, "version": inc["version"]},
        headers=g.lm,
    )
    assert res.status_code == 409
    res = g.c.post(
        f"{API}/incidents/{inc['id']}/assign",
        json={"investigator_user_id": g.lm_id, "version": inc["version"]},
        headers=g.lm2,
    )
    assert res.status_code == 403


def test_gate_photos_id_card_restricted_and_deleted_after_retention(g):
    from app.jobs import delete_gate_photos

    v = g.visit("delivery", vehicle_registration="B 77 VIZ")
    for purpose in ("visit_id_card", "visit_plate_in", "visit_cargo_in"):
        g.photo("visit", v["id"], purpose, g.gd)
    # a visit photo needs a visit purpose, and the other way round
    g.photo("visit", v["id"], "seal_installed", g.gd, expect=422)
    out = g.get(f"/visits/{v['id']}", g.gd)
    assert sorted(a["purpose"] for a in out["photos"]) == [
        "visit_cargo_in",
        "visit_id_card",
        "visit_plate_in",
    ]
    idc = next(a for a in out["photos"] if a["purpose"] == "visit_id_card")
    plate = next(a for a in out["photos"] if a["purpose"] == "visit_plate_in")
    # the guard took the ID photo but cannot open it later; management can
    assert out["can_view_id"] is False
    assert g.c.get(f"{API}/attachments/{idc['id']}/content", headers=g.gd).status_code == 403
    assert g.c.get(f"{API}/attachments/{plate['id']}/content", headers=g.gd).status_code == 200
    assert g.c.get(f"{API}/attachments/{idc['id']}/content", headers=g.ap).status_code == 200
    g.post(f"/visits/{v['id']}/exit", g.gd, {})
    g.photo("visit", v["id"], "visit_plate_out", g.gd)
    with get_sessionmaker()() as db:
        assert delete_gate_photos(db) == 0  # still within the retention period
        long_ago = datetime.now(UTC) - timedelta(days=100)
        db.execute(
            text("UPDATE visits SET entry_at = :t, exit_at = :t WHERE id = :v"),
            {"t": long_ago, "v": v["id"]},
        )
        db.commit()
        assert delete_gate_photos(db) == 4
        db.commit()
    assert g.get(f"/visits/{v['id']}", g.gd)["photos"] == []


def test_employee_is_recorded_only_with_the_car(g):
    g.post("/visits", g.gd, {"kind": "employee", "employee_user_id": g.rc_id}, expect=422)
    v = g.post(
        "/visits",
        g.gd,
        {"kind": "employee", "employee_user_id": g.rc_id, "vehicle_registration": "b 12 emp"},
        expect=201,
    )
    assert v["kind"] == "employee" and v["visitor"] is None
    assert v["vehicle_registration"] == "B12EMP" and v["authorization_status"] == "not_required"
    assert v["employee"]["id"] == g.rc_id and v["name"]
    inside = g.get("/visits?scope=inside", g.gd)
    assert any(x["id"] == v["id"] for x in inside)
    g.photo("visit", v["id"], "visit_plate_in", g.gd)
    out = g.post(f"/visits/{v['id']}/exit", g.gd, {})
    assert out["exit_at"] is not None


def test_goods_truck_at_the_gate_plate_and_seal_only(g):
    g.post("/visits", g.gd, {"kind": "truck"}, expect=422)
    v = g.post(
        "/visits",
        g.gd,
        {"kind": "truck", "vehicle_registration": "if 01 mrf", "seal_number": "sg-123"},
        expect=201,
    )
    assert v["kind"] == "truck" and v["name"] == "IF01MRF" and v["seal_in"] == "SG-123"
    out = g.post(f"/visits/{v['id']}/exit", g.gd, {"seal_number": "sg-456"})
    assert out["seal_out"] == "SG-456" and out["exit_at"]
