"""Phase 2: transport life cycle, seals, departure, gate exit, delivery and incidents."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.audit.service import verify_chain
from tests.conftest import auth_headers, make_user

API = "/api/v1"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 200
PDF = b"%PDF-1.4\n%fictional test document\n" + b"0" * 100


class World:
    """Fictional people and master data; each role is a different person (SoD)."""

    def __init__(self, client):
        self.c = client
        for name, role in [
            ("lm", "logistics_manager"),
            ("lm2", "logistics_manager"),
            ("rc", "receptionist"),
            ("dr", "driver"),
            ("dr2", "driver"),
            ("gd", "security_guard"),
            ("rp", "delivery_rep"),
            ("ap", "management_approver"),
            ("cm", "commercial_negotiator"),
        ]:
            u = make_user(name, [role])
            setattr(self, f"{name}_id", str(u.id))
            setattr(self, name, auth_headers(client, name))
        r = client.post(
            f"{API}/partners",
            json={
                "name": "Reciclare Demo SRL",
                "city": "Oraș Test",
                "locations": [{"name": "Depozit Test", "address": "Str. Exemplu 1"}],
            },
            headers=self.lm,
        )
        assert r.status_code == 201, r.text
        self.partner = r.json()
        self.location = self.partner["locations"][0]["id"]
        self.truck = self._vehicle("B-01-TST", "truck")
        self.trailer = self._vehicle("B-02-TST", "trailer")
        r = client.post(
            f"{API}/cargo-categories",
            json={"code": "fier_vechi", "name_ro": "Fier vechi", "name_en": "Scrap iron"},
            headers=self.lm,
        )
        assert r.status_code == 201, r.text
        self.category = r.json()["id"]
        self.price(self.category, "1.20")

    def price(self, category, price, valid_from="2020-01-01", valid_to=None, approve=True):
        body = {
            "partner_id": self.partner["id"],
            "category_id": category,
            "price": price,
            "unit": "kg",
            "negotiated_at": valid_from,
            "valid_from": valid_from,
            "valid_to": valid_to,
        }
        r = self.c.post(f"{API}/price-versions", json=body, headers=self.cm)
        assert r.status_code == 201, r.text
        sheet = r.json()
        if approve:
            vid = next(v["id"] for v in sheet["versions"] if v["status"] == "pending_approval")
            r = self.c.post(
                f"{API}/price-versions/{vid}/decision",
                json={"decision": "approved"},
                headers=self.ap,
            )
            assert r.status_code == 200, r.text
            sheet = r.json()
        return sheet

    def cargo(self, tid, gross="12480", tare="8210", headers=None, category=None):
        h = headers or self.rc
        ticket = self.upload(tid, "ticket_origin", h, PDF, "bon.pdf")
        return self.post(
            f"/transports/{tid}/cargo",
            h,
            {
                "category_id": category or self.category,
                "gross_weight": gross,
                "tare_weight": tare,
                "ticket_number": "BC-0001",
                "ticket_attachment_id": ticket["id"],
            },
            expect=201,
        )

    def _vehicle(self, reg, kind):
        r = self.c.post(
            f"{API}/vehicles", json={"registration": reg, "kind": kind}, headers=self.lm
        )
        assert r.status_code == 201, r.text
        return r.json()

    def create(self, headers=None, **over):
        body = {
            "scheduled_at": datetime.now(UTC).isoformat(),
            "partner_id": self.partner["id"],
            "destination_location_id": self.location,
            "truck_vehicle_id": self.truck["id"],
            "trailer_vehicle_id": self.trailer["id"],
            "driver_user_id": self.dr_id,
            "responsible_user_id": self.lm_id,
            "delivery_rep_user_id": self.rp_id,
        } | over
        r = self.c.post(f"{API}/transports", json=body, headers=headers or self.lm)
        assert r.status_code == 201, r.text
        return r.json()

    def post(self, path, headers, json=None, expect=200, **kw):
        r = self.c.post(f"{API}{path}", json=json, headers=headers, **kw)
        assert r.status_code == expect, r.text
        return r.json()

    def upload(self, tid, purpose, headers, data=JPEG, name="foto.jpg", expect=201):
        r = self.c.post(
            f"{API}/attachments",
            data={"entity_type": "transport", "entity_id": tid, "purpose": purpose},
            files={"file": (name, io.BytesIO(data), "application/octet-stream")},
            headers=headers,
        )
        assert r.status_code == expect, r.text
        return r.json()

    def to_seal_step(self, t=None):
        t = t or self.create()
        tid = t["id"]
        self.post(f"/transports/{tid}/assign", self.lm)
        self.upload(tid, "document", self.rc, PDF, "aviz.pdf")
        self.cargo(tid)
        self.post(f"/transports/{tid}/submit-documentation", self.rc)
        out = self.post(
            f"/transports/{tid}/documentation-decision", self.ap, {"decision": "approved"}
        )
        assert out["status"] == "pending_seal_verification"
        return out

    def seal(self, tid, number="SG-100001", headers=None):
        photo = self.upload(tid, "seal_installed", headers or self.dr)
        return self.post(
            f"/transports/{tid}/seals",
            headers or self.dr,
            {"seal_number": number, "photo_attachment_id": photo["id"]},
            expect=201,
        )

    def to_departure(self, number="SG-100001"):
        t = self.to_seal_step()
        out = self.seal(t["id"], number)
        seal_id = out["seals"][-1]["id"]
        out = self.post(
            f"/seals/{seal_id}/verify-origin",
            self.gd,
            {"observed_number": number, "integrity": "intact"},
        )
        assert out["status"] == "pending_departure_approval"
        return out

    def verify_destination(self, tid, seal, received="4270", expect=200, **over):
        photo = self.upload(tid, "seal_destination", self.rp)
        ticket = self.upload(tid, "ticket_destination", self.rp, PDF, "bon-dest.pdf")
        body = {
            "observed_seal_number": seal,
            "integrity": "intact",
            "photo_attachment_id": photo["id"],
            "received_net_weight": received,
            "ticket_attachment_id": ticket["id"],
        } | over
        return self.post(f"/transports/{tid}/destination-verification", self.rp, body, expect)

    def to_arrived(self, number="SG-100001"):
        t = self.to_departure(number)
        tid = t["id"]
        self.post(f"/transports/{tid}/delivery", self.lm, {})
        self.post(f"/transports/{tid}/departure-decision", self.ap, {"decision": "approved"})
        self.post(f"/transports/{tid}/gate-exit", self.gd, {"registration": "b 01 tst"})
        out = self.post(f"/transports/{tid}/arrive", self.rp)
        assert out["status"] == "arrived"
        return out


@pytest.fixture
def w(client):
    return World(client)


def test_full_flow_from_draft_to_completed(w, db):
    t = w.create()
    assert t["code"].startswith("TR-") and t["status"] == "draft"
    tid = w.to_arrived()["id"]
    # 4 270 kg net loaded; 4 260 kg received = 10 kg (0.23%) is within 0.5% / 50 kg
    out = w.verify_destination(tid, "sg-100001", "4260")
    assert out["status"] == "completed"
    assert out["delivery"]["verification"]["difference_kg"] == "10.00"
    assert [i for i in out["incidents"] if i["category"] != "stock_shortage"] == []
    assert out["delivery"]["verification"]["result"] == "confirmed"
    steps = [h["to_status"] for h in out["history"]]
    assert steps == [
        "draft",
        "pending_documentation",
        "pending_price_approval",
        "pending_seal_verification",
        "pending_departure_approval",
        "approved_for_departure",
        "in_transit",
        "arrived",
        "reception_verification",
        "completed",
    ]
    assert out["seals"][0]["status"] == "verified_destination"
    assert verify_chain(db) == (True, None)


def test_assign_requires_complete_data(w):
    t = w.create(driver_user_id=None)
    r = w.c.post(f"{API}/transports/{t['id']}/assign", headers=w.lm)
    assert r.status_code == 422 and "driver_user_id" in r.json()["missing"]


def test_documentation_needs_a_document_and_another_approver(w):
    t = w.create()
    tid = t["id"]
    w.post(f"/transports/{tid}/assign", w.lm)
    r = w.c.post(f"{API}/transports/{tid}/submit-documentation", headers=w.rc)
    assert r.json()["code"] == "documents_missing"
    w.upload(tid, "document", w.lm, PDF, "aviz.pdf")
    w.cargo(tid, headers=w.lm)
    w.post(f"/transports/{tid}/submit-documentation", w.lm)
    # the person who submitted cannot approve
    r = w.c.post(
        f"{API}/transports/{tid}/documentation-decision",
        json={"decision": "approved"},
        headers=w.lm,
    )
    assert r.status_code == 403 and r.json()["code"] == "self_approval"
    r = w.c.post(
        f"{API}/transports/{tid}/documentation-decision",
        json={"decision": "rejected"},
        headers=w.ap,
    )
    assert r.json()["code"] == "comment_required"
    out = w.post(
        f"/transports/{tid}/documentation-decision",
        w.ap,
        {"decision": "rejected", "comment": "Lipsește avizul semnat"},
    )
    assert out["status"] == "pending_documentation"


def test_installer_cannot_verify_own_seal(w):
    t = w.to_seal_step()
    out = w.seal(t["id"], "SG-200", headers=w.lm)
    r = w.c.post(
        f"{API}/seals/{out['seals'][0]['id']}/verify-origin",
        json={"observed_number": "SG-200", "integrity": "intact"},
        headers=w.lm,
    )
    assert r.status_code == 403 and r.json()["code"] == "seal_self_verification"


def test_database_also_blocks_installer_verification(w, db):
    t = w.to_seal_step()
    out = w.seal(t["id"], "SG-201", headers=w.lm)
    seal_id = out["seals"][0]["id"]
    with pytest.raises(Exception, match="installer of a seal"):
        db.execute(
            text(
                "INSERT INTO seal_verifications (id, seal_id, stage, verified_by, observed_number,"
                " number_matches, integrity) VALUES (gen_random_uuid(), :s, 'origin', :u,"
                " 'SG-201', true, 'intact')"
            ),
            {"s": seal_id, "u": w.lm_id},
        )
    db.rollback()


def test_seal_number_can_never_be_reused(w):
    a = w.to_seal_step()
    w.seal(a["id"], "SG-300")
    b = w.to_seal_step(w.create())
    photo = w.upload(b["id"], "seal_installed", w.dr)
    r = w.c.post(
        f"{API}/transports/{b['id']}/seals",
        json={"seal_number": "sg-300", "photo_attachment_id": photo["id"]},
        headers=w.dr,
    )
    assert r.status_code == 409 and r.json()["code"] == "seal_number_used"


def test_seal_requires_photo_of_this_transport(w):
    a = w.to_seal_step()
    b = w.to_seal_step(w.create())
    foreign = w.upload(b["id"], "seal_installed", w.dr)
    r = w.c.post(
        f"{API}/transports/{a['id']}/seals",
        json={"seal_number": "SG-301", "photo_attachment_id": foreign["id"]},
        headers=w.dr,
    )
    assert r.status_code == 422 and r.json()["code"] == "attachment_invalid"
    # a PDF can never be a seal photo
    w.upload(a["id"], "seal_installed", w.dr, PDF, "x.pdf", expect=415)


def test_only_assigned_driver_can_seal(w):
    t = w.to_seal_step()
    photo = w.upload(t["id"], "seal_installed", w.lm)
    r = w.c.post(
        f"{API}/transports/{t['id']}/seals",
        json={"seal_number": "SG-302", "photo_attachment_id": photo["id"]},
        headers=w.dr2,
    )
    assert r.status_code == 404  # another driver does not even see the transport


def test_origin_mismatch_creates_incident_and_needs_new_seal(w):
    t = w.to_seal_step()
    out = w.seal(t["id"], "SG-400")
    out = w.post(
        f"/seals/{out['seals'][0]['id']}/verify-origin",
        w.gd,
        {"observed_number": "SG-499", "integrity": "intact"},
    )
    assert out["status"] == "pending_seal_verification"
    assert out["seals"][0]["status"] == "mismatch"
    assert out["incidents"][0]["category"] == "seal_mismatch"
    assert out["incidents"][0]["code"].startswith("INC-")
    # a new seal can be installed and verified
    out = w.seal(t["id"], "SG-401")
    new = out["seals"][-1]
    out = w.post(
        f"/seals/{new['id']}/verify-origin",
        w.gd,
        {"observed_number": "SG-401", "integrity": "intact"},
    )
    assert out["status"] == "pending_departure_approval"


def test_departure_approver_must_not_be_creator_or_responsible(w):
    t = w.to_departure()
    for who in (w.lm,):  # lm created it and is responsible
        r = w.c.post(
            f"{API}/transports/{t['id']}/departure-decision",
            json={"decision": "approved"},
            headers=who,
        )
        assert r.status_code == 403
    out = w.post(f"/transports/{t['id']}/departure-decision", w.lm2, {"decision": "approved"})
    assert out["status"] == "approved_for_departure"


def test_approvals_are_refused_from_offline_queue(w):
    t = w.to_departure()
    r = w.c.post(
        f"{API}/transports/{t['id']}/departure-decision",
        json={"decision": "approved"},
        headers=w.ap | {"X-CCC-Queued": "1"},
    )
    assert r.status_code == 409 and r.json()["code"] == "online_required"


def test_rejected_departure_needs_new_seal(w):
    t = w.to_departure()
    out = w.post(
        f"/transports/{t['id']}/departure-decision",
        w.ap,
        {"decision": "rejected", "comment": "Marfa trebuie recântărită"},
    )
    assert out["status"] == "pending_seal_verification"
    assert out["seals"][0]["status"] == "replaced"
    assert "register_seal" not in out["actions"]  # lm is not the assigned driver
    dr_view = w.c.get(f"{API}/transports/{t['id']}", headers=w.dr).json()
    assert "register_seal" in dr_view["actions"]


def test_gate_checks_registration(w):
    t = w.to_departure()
    w.post(f"/transports/{t['id']}/departure-decision", w.ap, {"decision": "approved"})
    r = w.c.post(
        f"{API}/transports/{t['id']}/gate-exit", json={"registration": "B-99-TST"}, headers=w.gd
    )
    assert r.status_code == 409 and r.json()["code"] == "registration_mismatch"
    r = w.c.post(
        f"{API}/transports/{t['id']}/gate-exit", json={"registration": "B-01-TST"}, headers=w.dr
    )
    assert r.status_code == 403  # drivers cannot let themselves out


def test_destination_mismatch_reports_incident_until_closed(w):
    tid = w.to_arrived("SG-500")["id"]
    out = w.verify_destination(tid, "SG-555", "4100", notes="lipsesc 2 baloți")
    assert out["status"] == "incident_reported"
    # no stock was received in this test: leaving the site also raises a stock shortage
    cats = sorted(i["category"] for i in out["incidents"])
    assert cats == ["seal_mismatch", "stock_shortage", "weight_discrepancy"]
    # the representative did not see the original number before typing it
    assert out["seals"][0]["status"] == "mismatch"
    for inc in out["incidents"]:
        full = w.c.get(f"{API}/incidents/{inc['id']}", headers=w.ap).json()
        r = w.c.post(
            f"{API}/incidents/{inc['id']}/close",
            json={"resolution_notes": "Verificat cu partenerul", "version": full["version"]},
            headers=w.ap,
        )
        assert r.status_code == 200, r.text
    final = w.c.get(f"{API}/transports/{tid}", headers=w.lm).json()
    assert final["status"] == "completed"


def test_seal_number_hidden_from_verifiers(w):
    t = w.to_seal_step()
    w.seal(t["id"], "SG-600")
    for who in (w.gd, w.rp):
        seal = w.c.get(f"{API}/transports/{t['id']}", headers=who).json()["seals"][0]
        assert seal["seal_number"] is None
    seal = w.c.get(f"{API}/transports/{t['id']}", headers=w.dr).json()["seals"][0]
    assert seal["seal_number"] == "SG-600"


def test_visibility_scopes(w):
    mine = w.create()
    other = w.create(
        driver_user_id=w.dr2_id,
        scheduled_at=(datetime.now(UTC) + timedelta(days=3)).isoformat(),
    )
    ids = {t["id"] for t in w.c.get(f"{API}/transports", headers=w.dr).json()}
    assert mine["id"] in ids and other["id"] not in ids
    assert w.c.get(f"{API}/transports/{other['id']}", headers=w.dr).status_code == 404
    # the guard sees today's transports, not the one in 3 days still in draft
    ids = {t["id"] for t in w.c.get(f"{API}/transports", headers=w.gd).json()}
    assert mine["id"] in ids and other["id"] not in ids
    # receptionist and approver see everything
    assert len(w.c.get(f"{API}/transports", headers=w.ap).json()) == 2


def test_roles_without_permission_get_403(w):
    body = {"scheduled_at": datetime.now(UTC).isoformat()}
    for who in (w.dr, w.gd, w.rp, w.rc):
        assert w.c.post(f"{API}/transports", json=body, headers=who).status_code == 403
    t = w.create()
    assert (
        w.c.post(f"{API}/transports/{t['id']}/cancel", json={"reason": "test"}, headers=w.dr)
    ).status_code == 403


def test_cancel_closes_pending_approvals(w):
    t = w.to_departure()
    out = w.post(f"/transports/{t['id']}/cancel", w.ap, {"reason": "Partenerul a anulat"})
    assert out["status"] == "cancelled"
    assert all(a["decision"] != "pending" for a in out["approvals"])
    r = w.c.post(f"{API}/transports/{t['id']}/cancel", json={"reason": "din nou"}, headers=w.ap)
    assert r.status_code == 409


def test_idempotent_create_from_offline_queue(w):
    body = {"scheduled_at": datetime.now(UTC).isoformat(), "notes": "ciornă offline"}
    h = w.lm | {"Idempotency-Key": "draft-123"}
    a = w.c.post(f"{API}/transports", json=body, headers=h)
    b = w.c.post(f"{API}/transports", json=body, headers=h)
    assert a.status_code == b.status_code == 201
    assert a.json()["id"] == b.json()["id"]
    assert len(w.c.get(f"{API}/transports", headers=w.lm).json()) == 1
    r = w.c.post(f"{API}/transports", json=body | {"notes": "alt"}, headers=h)
    assert r.status_code == 409 and r.json()["code"] == "idempotency_key_reused"


def test_upload_rejects_unknown_types_and_checks_hash(w):
    t = w.create()
    w.upload(t["id"], "document", w.lm, b"just text", "x.txt", expect=415)
    r = w.c.post(
        f"{API}/attachments",
        data={
            "entity_type": "transport",
            "entity_id": t["id"],
            "purpose": "document",
            "client_sha256": "0" * 64,
        },
        files={"file": ("a.pdf", io.BytesIO(PDF), "application/pdf")},
        headers=w.lm,
    )
    assert r.status_code == 422 and r.json()["code"] == "checksum_mismatch"


def test_download_respects_transport_visibility(w):
    t = w.create(driver_user_id=w.dr2_id)
    a = w.upload(t["id"], "document", w.lm, PDF, "aviz.pdf")
    r = w.c.get(f"{API}/attachments/{a['id']}/content", headers=w.lm)
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"
    assert w.c.get(f"{API}/attachments/{a['id']}/content", headers=w.dr).status_code == 404


def test_history_is_append_only(w, db):
    w.create()
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("UPDATE transport_status_history SET to_status = 'completed'"))
    db.rollback()
    with pytest.raises(Exception, match="append-only"):
        db.execute(text("DELETE FROM transport_status_history"))
    db.rollback()


def test_manual_incident_and_scoped_reading(w):
    t = w.create()
    inc = w.post(
        "/incidents",
        w.dr,
        {"description": "Prelată ruptă pe remorcă", "transport_id": t["id"]},
        expect=201,
    )
    assert inc["auto_generated"] is False
    assert [i["id"] for i in w.c.get(f"{API}/incidents", headers=w.dr).json()] == [inc["id"]]
    assert w.c.get(f"{API}/incidents", headers=w.dr2).json() == []
    # the reporter cannot close their own incident; the approver can
    r = w.c.post(
        f"{API}/incidents/{inc['id']}/close",
        json={"resolution_notes": "rezolvat", "version": inc["version"]},
        headers=w.dr,
    )
    assert r.status_code == 403


def test_permission_added_by_release_reaches_existing_roles(db):
    from sqlalchemy import select

    from app.models import Permission, Role, RolePermission
    from app.seed import seed_roles

    perm = db.execute(
        select(Permission).where(Permission.code == "transport.gate_exit")
    ).scalar_one()
    db.execute(text("DELETE FROM role_permissions WHERE permission_id = :p"), {"p": perm.id})
    db.delete(perm)
    db.commit()
    seed_roles(db)
    db.commit()
    guard = db.execute(select(Role).where(Role.code == "security_guard")).scalar_one()
    driver = db.execute(select(Role).where(Role.code == "driver")).scalar_one()
    assert "transport.gate_exit" in {p.code for p in guard.permissions}
    assert "transport.gate_exit" not in {p.code for p in driver.permissions}
    assert db.execute(select(RolePermission)).first() is not None


def test_todo_lists_what_waits_for_each_person(w):
    t = w.to_seal_step()
    todo = lambda h: [x["id"] for x in w.c.get(f"{API}/transports?todo=true", headers=h).json()]  # noqa: E731
    assert todo(w.dr) == [t["id"]]
    assert todo(w.gd) == []
    w.seal(t["id"], "SG-700")
    assert todo(w.dr) == [] and todo(w.gd) == [t["id"]]


def test_gate_exit_takes_the_cargo_out_of_stock_oldest_lots_first(w, db):
    import uuid
    from decimal import Decimal

    from app.models import SiteZone, StockLot, User
    from app.operations.stock import new_lot

    user = db.execute(text("select id from users where username = 'rc'")).scalar_one()
    rc = db.get(User, user)
    zone = SiteZone(code="DEP", name="Depozit", kind="warehouse")
    db.add(zone)
    db.flush()
    old = new_lot(
        db,
        rc,
        category_id=uuid.UUID(w.category),
        kg=Decimal("3000.00"),
        pieces=None,
        zone_id=zone.id,
        source="opening",
    )
    young = new_lot(
        db,
        rc,
        category_id=uuid.UUID(w.category),
        kg=Decimal("2000.00"),
        pieces=None,
        zone_id=zone.id,
        source="opening",
    )
    db.commit()
    out = w.to_arrived("SG-900")  # 4 270 kg net leave the site at the gate
    assert [i for i in out["incidents"] if i["category"] == "stock_shortage"] == []
    db.expire_all()
    assert db.get(StockLot, old.id).status == "shipped"  # whole, oldest first
    young_left = db.get(StockLot, young.id)
    assert young_left.status == "available" and young_left.kg == Decimal("730.00")
    shipped = db.execute(
        text("select sum(kg) from stock_lots where shipped_transport_id = :t"), {"t": out["id"]}
    ).scalar_one()
    assert shipped == Decimal("4270.00")
