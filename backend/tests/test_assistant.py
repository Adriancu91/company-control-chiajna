"""The administrator's Claude app: sign-in, limits, questions and actions."""

import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import update

from app.assistant.operations import DESCRIPTIONS, catalog
from app.assistant.tools import TOOLS
from app.core.db import get_sessionmaker
from app.core.security import now_utc
from app.main import create_app
from app.models import AuthSession, ConnectorCode
from app.operations.stock import local_today
from tests.conftest import auth_headers, make_user
from tests.test_site import API, Site

CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=")
REQUEST = {
    "client_id": "claude",
    "redirect_uri": CALLBACK,
    "code_challenge": CHALLENGE.decode(),
    "code_challenge_method": "S256",
    "state": "s t&1",
    "resource": "https://testserver/api/mcp",
}


def get_code(client, headers) -> str:
    r = client.post(f"{API}/connector/authorize", json=REQUEST, headers=headers)
    assert r.status_code == 200, r.text
    url = urlparse(r.json()["redirect_to"])
    assert f"{url.scheme}://{url.netloc}{url.path}" == CALLBACK
    q = parse_qs(url.query)
    assert q["state"] == ["s t&1"] and q["iss"] == ["https://testserver"]
    return q["code"][0]


def exchange(client, code, **changes):
    data = {
        "grant_type": "authorization_code",
        "client_id": "claude",
        "code": code,
        "redirect_uri": CALLBACK,
        "code_verifier": VERIFIER,
    }
    return client.post("/api/oauth/token", data=data | changes)


def refresh(client, token):
    return client.post(
        "/api/oauth/token",
        data={"grant_type": "refresh_token", "client_id": "claude", "refresh_token": token},
    )


def connect(client, headers) -> dict:
    r = exchange(client, get_code(client, headers))
    assert r.status_code == 200, r.text
    return r.json()


class Claude:
    def __init__(self, client, headers):
        self.c = client
        self.tokens = connect(client, headers)

    def rpc(self, method, params=None, **headers):
        return self.c.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
            headers={"Authorization": f"Bearer {self.tokens['access_token']}", **headers},
        )

    def tool(self, name, error=False, **arguments):
        r = self.rpc("tools/call", {"name": name, "arguments": arguments})
        assert r.status_code == 200, r.text
        result = r.json()["result"]
        text = result["content"][0]["text"]
        assert result["isError"] is error, text
        return text if error or name == "ghid" else json.loads(text)


@pytest.fixture
def claude(client, admin):
    return Claude(client, admin)


# ---------------------------------------------------------------- sign-in


def test_discovery_leads_claude_to_the_sign_in(client):
    r = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401
    where = r.headers["www-authenticate"].split('resource_metadata="')[1].split('"')[0]
    resource = client.get(where).json()
    assert resource["resource"] == "https://testserver/api/mcp"
    meta = client.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"] == resource["authorization_servers"][0] == "https://testserver"
    assert meta["code_challenge_methods_supported"] == ["S256"]
    reg = client.post(meta["registration_endpoint"], json={"redirect_uris": [CALLBACK]})
    assert reg.status_code == 201
    assert reg.json()["client_id"] == "claude"


def test_only_claudes_own_address_can_receive_a_code(client, admin):
    evil = "https://evil.example/cb"
    r = client.post("/api/oauth/register", json={"redirect_uris": [CALLBACK, evil]})
    assert r.status_code == 400
    for change in (
        {"redirect_uri": evil},
        {"code_challenge_method": "plain"},
        {"code_challenge": "short"},
        {"client_id": "other"},
        {"resource": "https://other.example/api/mcp"},
    ):
        r = client.post(f"{API}/connector/authorize", json=REQUEST | change, headers=admin)
        assert r.status_code == 400, change


@pytest.mark.parametrize("role", ["management_approver", "logistics_manager", "receptionist"])
def test_only_an_administrator_may_connect(client, role):
    make_user("ion", [role])
    h = auth_headers(client, "ion")
    assert client.post(f"{API}/connector/authorize", json=REQUEST, headers=h).status_code == 403
    assert client.get(f"{API}/connector", headers=h).status_code == 403
    assert client.post(f"{API}/connector/authorize", json=REQUEST).status_code == 401


def test_code_needs_the_right_verifier_address_and_time(client, admin):
    code = get_code(client, admin)
    assert exchange(client, code, code_verifier="x" * 64).json()["error"] == "invalid_grant"
    assert exchange(client, code, redirect_uri="https://claude.com/x").status_code == 400
    assert exchange(client, "wrong").status_code == 400
    with get_sessionmaker()() as db:
        db.execute(update(ConnectorCode).values(expires_at=now_utc() - timedelta(seconds=1)))
        db.commit()
    assert exchange(client, code).status_code == 400


def test_a_code_used_twice_closes_the_connection(client, admin):
    code = get_code(client, admin)
    tokens = exchange(client, code).json()
    assert exchange(client, code).status_code == 400
    r = client.post(
        "/api/mcp", json={}, headers={"Authorization": "Bearer " + tokens["access_token"]}
    )
    assert r.status_code == 401


def test_refresh_rotates_and_an_old_token_closes_the_connection(client, claude):
    first = claude.tokens["refresh_token"]
    second = refresh(client, first).json()["refresh_token"]
    assert second != first
    # a lost answer: asked again within seconds
    third = refresh(client, first)
    assert third.status_code == 200
    with get_sessionmaker()() as db:
        db.execute(update(AuthSession).values(last_used_at=now_utc() - timedelta(minutes=5)))
        db.commit()
    assert refresh(client, first).json()["error"] == "invalid_grant"
    assert refresh(client, third.json()["refresh_token"]).status_code == 400
    assert claude.rpc("ping").status_code == 401


def test_tokens_of_the_app_and_of_claude_are_not_interchangeable(client, admin, claude):
    # Claude's token does not open the app's API directly
    h = {"Authorization": f"Bearer {claude.tokens['access_token']}"}
    assert client.get(f"{API}/auth/me", headers=h).status_code == 401
    # its refresh token is not a login cookie
    client.cookies.clear()
    r = client.post(
        f"{API}/auth/refresh",
        headers={"X-CCC-CSRF": "1", "Cookie": f"ccc_refresh={claude.tokens['refresh_token']}"},
    )
    assert r.status_code == 401
    # and an ordinary login does not open the connector
    assert client.post("/api/mcp", json={}, headers=admin).status_code == 401


def test_disconnect_password_change_and_lost_role_all_stop_claude(client, admin, claude):
    info = client.get(f"{API}/connector", headers=admin).json()
    assert info["url"] == "https://testserver/api/mcp"
    assert len(info["connections"]) == 1
    path = f"{API}/connector/{info['connections'][0]['id']}"
    make_user("altul", ["admin"])
    other = auth_headers(client, "altul")
    assert client.delete(path, headers=other).status_code == 404
    assert client.delete(path, headers=admin).status_code == 204
    assert claude.rpc("ping").status_code == 401

    second = Claude(client, other)
    users = client.get(f"{API}/users", headers=admin).json()
    uid = next(u["id"] for u in users if u["username"] == "altul")
    r = client.post(f"{API}/users/{uid}/suspend", json={"reason": "test fictiv"}, headers=admin)
    assert r.status_code == 200, r.text
    assert second.rpc("ping").status_code == 401
    assert refresh(client, second.tokens["refresh_token"]).status_code == 400


# ---------------------------------------------------------------- protocol


def test_handshake_and_stateless_protocol(client, claude):
    r = claude.rpc("initialize", {"protocolVersion": "2025-06-18"}).json()["result"]
    assert r["protocolVersion"] == "2025-06-18" and "Company Control" in r["instructions"]
    note = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        headers={"Authorization": f"Bearer {claude.tokens['access_token']}"},
    )
    assert note.status_code == 202 and note.content == b""
    meta = {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}
    d = claude.rpc("server/discover", meta).json()["result"]
    assert d["resultType"] == "complete" and "2026-07-28" in d["supportedVersions"]
    bad = claude.rpc("tools/list", meta, **{"Mcp-Method": "tools/call"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == -32020
    old = {"_meta": {"io.modelcontextprotocol/protocolVersion": "1999-01-01"}}
    assert claude.rpc("tools/list", old).json()["error"]["code"] == -32022
    assert claude.rpc("nope").json()["error"]["code"] == -32601
    assert claude.rpc("ping", Origin="https://evil.example").status_code == 403
    assert client.get("/api/mcp").status_code == 405


def test_only_the_action_tool_is_marked_as_changing_data(claude):
    tools = claude.rpc("tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == set(TOOLS)
    assert [t["name"] for t in tools if not t["annotations"]["readOnlyHint"]] == ["executa"]


# ---------------------------------------------------------------- what it may do


def test_accounts_files_and_the_connection_stay_in_the_app(client, claude):
    ops = catalog(create_app())
    assert set(DESCRIPTIONS) <= set(ops)
    for name in (
        "login",
        "change_password",
        "mfa_disable",
        "create_user",
        "reset_password",
        "set_user_roles",
        "set_overrides",
        "suspend_user",
        "create_role",
        "update_role",
        "delete_role",
        "upload",
        "download",
        "authorize",
        "disconnect",
        "reception_pdf",
        "monthly_xlsx",
    ):
        assert name not in ops, name
        claude.tool("executa", error=True, operatie=name, confirmat=True)


def test_path_parameters_cannot_reach_another_address(claude):
    for value in ("../users", "a/b", "x?y=1", "", "%2e%2e"):
        msg = claude.tool("citeste", error=True, operatie="get_lot", parametri={"lot_id": value})
        assert "lot_id" in msg


def test_questions_about_stock_and_where_it_came_from(client):
    s = Site(client)
    s.reception([("frigidere", "600.00", None)])
    lot = s.get("/stock/lots", s.adm)[0]
    op = s.post("/treatment-ops", s.rc, {"kind": "dismantling", "zone_id": s.zone["HALA"]}, 201)
    op = s.post(
        f"/treatment-ops/{op['id']}/inputs",
        s.rc,
        {"lot_id": lot["id"], "kg": "200.00", "version": op["version"]},
    )
    op = s.post(
        f"/treatment-ops/{op['id']}/outputs",
        s.rc,
        {
            "category_id": s.cat["fier"],
            "kg": "200.00",
            "zone_id": s.zone["CONT"],
            "version": op["version"],
        },
    )
    s.post(f"/treatment-ops/{op['id']}/close", s.rc, {"version": op["version"]})
    iron = s.get(f"/stock/lots?category_id={s.cat['fier']}", s.adm)[0]

    claude = Claude(client, s.adm)
    t = claude.tool("trasabilitate", cod=iron["code"].lower())
    assert t["suppliers"] == ["Colector Fictiv SRL"]
    assert t["lots"][0]["treatment"]["code"] == op["code"]
    assert t["lots"][0]["came_from"] == [lot["code"]]
    assert t["lots"][1]["purchase"]["vehicle_plate"] == "B99FIC"
    forward = claude.tool("trasabilitate", cod=lot["code"])
    assert forward["used_in_treatment"] == [op["code"]]

    assert claude.tool("stoc")["total_kg"] == "600.00"
    fier = claude.tool("stoc", categorie="FIER")
    assert fier[0]["stoc_folosibil_pe_provenienta"]["lines"][0]["code"] == op["code"]
    assert "Fier" in claude.tool("stoc", error=True, categorie="uraniu")

    now = claude.tool("situatie_acum")
    assert now["today"]["receptions"] == 1
    assert claude.tool("cauta", text="b99fic")["hits"]
    day = claude.tool("jurnal", zi=local_today().isoformat())
    assert any("reception.finalized" in x for x in day["evenimente"])
    who = claude.tool("istoric", cod=op["code"])["evenimente"]
    assert {e["actor_name"] for e in who} == {"Rc"}
    assert claude.tool("istoric", persoana="rc")["evenimente"]
    assert claude.tool("istoric", error=True, persoana="nimeni")
    assert "0,5%" in claude.tool("ghid", subiect="receptie")


def test_loading_a_truck_from_the_conversation_and_where_the_lot_went(client):
    s = Site(client)
    s.reception([("fier", "600.00", None)])
    lot = s.get("/stock/lots", s.adm)[0]
    claude = Claude(client, s.adm)
    sheet = claude.tool(
        "executa",
        operatie="create_reception",
        confirmat=True,
        date={
            "direction": "out",
            "partner_id": s.partner,
            "vehicle_plate": "b 10 liv",
            "gross_kg": 14250,
            "tare_kg": 14000,
            "lines": [{"category_id": s.cat["fier"], "kg": 250}],
        },
    )
    claude.tool(
        "executa",
        operatie="finalize_reception",
        confirmat=True,
        parametri={"reception_id": sheet["id"]},
        date={"version": sheet["version"]},
    )
    assert claude.tool("stoc")["total_kg"] == "350.00"
    [gone] = claude.tool("trasabilitate", cod=lot["code"])["shipped"]
    assert (gone["document"], gone["kg"]) == (sheet["code"], "250.00")
    assert gone["client"] == "Colector Fictiv SRL" and gone["vehicle_plate"] == "B10LIV"


def test_an_action_needs_a_yes_keeps_the_rules_and_is_signed(client):
    s = Site(client)
    s.reception([("frigidere", "600.00", None)])
    lot = s.get("/stock/lots", s.adm)[0]
    claude = Claude(client, s.adm)
    assert claude.tool("operatii", operatie="lot_action")["date"]["properties"]["action"]
    act = {
        "operatie": "lot_action",
        "parametri": {"lot_id": lot["id"]},
        "date": {"action": "block", "reason": "Verificare fictivă", "version": lot["version"]},
    }
    claude.tool("executa", error=True, confirmat=False, **act)
    claude.tool("citeste", error=True, operatie="lot_action", parametri=act["parametri"])
    assert s.get("/stock/lots", s.adm)[0]["status"] == "available"

    assert claude.tool("executa", confirmat=True, **act)[0]["status"] == "blocked"
    # same rules as in the app: the lot changed since it was read
    assert "version_conflict" in claude.tool("executa", error=True, confirmat=True, **act)

    ev = client.get(f"{API}/audit?action=stock.block", headers=s.adm).json()["items"][0]
    assert ev["via"] == "claude" and ev["actor_name"] == "Adm"
    created = client.get(f"{API}/audit?action=reception.created", headers=s.adm).json()["items"][0]
    assert created["via"] is None


def test_id_card_digits_never_reach_claude(client, admin):
    make_user("paza", ["security_guard"])
    g = auth_headers(client, "paza")
    r = client.post(
        f"{API}/visits",
        json={"full_name": "Vizitator Fictiv", "id_document_last4": "7391", "purpose": "meeting"},
        headers=g,
    )
    assert r.status_code == 201, r.text
    claude = Claude(client, admin)
    out = json.dumps(
        [
            claude.tool("citeste", operatie="list_visits"),
            claude.tool("citeste", operatie="search_visitors", parametri={"q": "Vizitator"}),
            claude.tool("istoric", actiune="visit"),
        ]
    )
    assert "Vizitator Fictiv" in out
    assert "7391" not in out
