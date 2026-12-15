import pytest

from app.core.config import INSECURE_DEFAULT_SECRET, Settings
from app.main import create_app

PUBLIC = {
    "/api/v1/auth/login",
    "/api/v1/auth/mfa/verify",
    "/api/v1/auth/refresh",
    "/healthz",
    "/api/docs",
    "/api/openapi.json",
    "/api/docs/oauth2-redirect",
}


def _protected_routes():
    schema = create_app().openapi()
    routes = [
        (m.upper(), path)
        for path, ops in schema["paths"].items()
        for m in ops
        if path not in PUBLIC
    ]
    assert len(routes) > 20  # sanity: the router really is enumerated
    return routes


@pytest.mark.parametrize("method,path", list(_protected_routes()))
def test_every_protected_route_requires_authentication(client, method, path):
    url = path.replace("{user_id}", "00000000-0000-0000-0000-000000000000").replace(
        "{role_id}", "00000000-0000-0000-0000-000000000000"
    )
    r = client.request(method, url, json={})
    assert r.status_code == 401, (method, path, r.status_code)
    assert r.headers["content-type"].startswith("application/problem+json")


def test_security_headers(client):
    r = client.get("/healthz")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-request-id"]


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["checks"] == {"database": True, "storage": True}


def test_production_refuses_insecure_defaults():
    with pytest.raises(ValueError, match="CCC_JWT_SECRET"):
        Settings(env="production", jwt_secret=INSECURE_DEFAULT_SECRET)
    with pytest.raises(ValueError, match="CCC_DEBUG"):
        Settings(env="staging", jwt_secret="x" * 40, debug=True)


def test_production_disables_api_docs(monkeypatch):
    s = Settings(env="production", jwt_secret="y" * 40)
    assert s.api_docs_enabled is False


def test_sql_injection_in_search_is_harmless(client, admin):
    r = client.get("/api/v1/users", params={"q": "' OR 1=1; DROP TABLE users; --"}, headers=admin)
    assert r.status_code == 200 and r.json() == []
    assert client.get("/api/v1/users", headers=admin).status_code == 200


def test_validation_errors_are_problem_json(client):
    r = client.post("/api/v1/auth/login", json={"username": ""})
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_oversized_inputs_rejected(client):
    r = client.post("/api/v1/auth/login", json={"username": "a" * 500, "password": "b"})
    assert r.status_code == 422


def test_db_session_commits_before_the_response_is_sent():
    """A request-scoped session would commit after the response: a client could see 201
    and act on it before the row is visible, or even though the commit then failed."""
    from fastapi.routing import APIRoute

    from app.core.db import get_db

    def walk(dep):
        for sub in dep.dependencies:
            if sub.call is get_db:
                yield sub
            yield from walk(sub)

    def routes(items):
        for r in items:
            inner = getattr(r, "original_router", None)  # included routers are kept lazily
            if inner is not None:
                yield from routes(inner.routes)
            elif isinstance(r, APIRoute):
                yield r

    found = 0
    for route in routes(create_app().routes):
        for dep in walk(route.dependant):
            found += 1
            assert dep.scope == "function", f"{route.path}: get_db must use scope='function'"
    assert found > 50
