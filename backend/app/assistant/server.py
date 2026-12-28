"""MCP endpoint for the administrator's Claude app (Streamable HTTP, stateless, JSON answers).

Supports the handshake versions Claude uses today and the stateless 2026-07-28 revision.
"""

import logging
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from app import __version__
from app.assistant.guide import INSTRUCTIONS
from app.assistant.oauth import MCP_PATH, REDIRECT_URIS, SCOPE, base_url, connector_session
from app.assistant.tools import TOOLS, Api, run_tool
from app.core.db import get_sessionmaker
from app.core.security import create_token

log = logging.getLogger("ccc")
mcp_router = APIRouter(tags=["connector"], include_in_schema=False)

HANDSHAKE_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
STATELESS_VERSION = "2026-07-28"
VERSIONS = (STATELESS_VERSION, *HANDSHAKE_VERSIONS)
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_SERVER = "io.modelcontextprotocol/serverInfo"
SERVER_INFO = {"name": "company-control", "title": "Company Control", "version": __version__}
ORIGINS = {u.split("/api/")[0] for u in REDIRECT_URIS}
CALL_TOKEN_MINUTES = 5
CACHE_MS = 300_000


class RpcError(Exception):
    def __init__(self, code: int, message: str, status: int = 200, data: Any = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status, self.data = code, message, status, data


def _authenticate(authorization: str) -> str | None:
    """A short-lived token for the app's own API, or None when the connection is not valid."""
    with get_sessionmaker()() as db:
        found = connector_session(db, authorization)
        if found is None:
            return None
        sess, user = found
        return create_token(str(user.id), "access", CALL_TOKEN_MINUTES, sid=str(sess.id))


async def _answer(request: Request, token: str, method: str, params: dict[str, Any]) -> Any:
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {
            "protocolVersion": asked if asked in HANDSHAKE_VERSIONS else HANDSHAKE_VERSIONS[0],
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        }
    if method == "server/discover":
        return {
            "supportedVersions": list(VERSIONS),
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
            "ttlMs": CACHE_MS,
            "cacheScope": "private",
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [t.describe() for t in TOOLS.values()]}
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if name not in TOOLS or not isinstance(arguments, dict):
            raise RpcError(-32602, f"Unknown tool: {name}")
        ip = request.client.host if request.client else None
        async with Api(request.app, token, ip, base_url(request)) as api:
            text, is_error = await run_tool(api, name, arguments)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}
    raise RpcError(-32601, f"Method not found: {method}")


async def _handle(request: Request, token: str, message: Any) -> tuple[int, dict[str, Any] | None]:
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        if isinstance(message, dict) and ("result" in message or "error" in message):
            return 202, None
        raise RpcError(-32600, "Invalid request", 400)
    if message.get("id") is None:  # a notification
        return 202, None
    method, params = message["method"], message.get("params") or {}
    if not isinstance(params, dict):
        raise RpcError(-32602, "params must be an object")
    version = (params.get("_meta") or {}).get(META_VERSION)
    if version is not None:
        if version not in VERSIONS:
            raise RpcError(
                -32022,
                "Unsupported protocol version",
                400,
                {"supported": list(VERSIONS), "requested": version},
            )
        for header, value in (("mcp-method", method), ("mcp-protocol-version", version)):
            if request.headers.get(header, value) != value:
                raise RpcError(-32020, f"Header mismatch: {header}", 400)
    result = await _answer(request, token, method, params)
    if version is not None:
        result = {"resultType": "complete", **result, "_meta": {META_SERVER: SERVER_INFO}}
        if method == "tools/list":
            result |= {"ttlMs": CACHE_MS, "cacheScope": "private"}
    return 200, {"result": result}


@mcp_router.post(MCP_PATH)
async def mcp(request: Request) -> Response:
    base = base_url(request)
    origin = request.headers.get("origin")
    if origin and origin not in ORIGINS | {base}:
        return JSONResponse({"error": "origin not allowed"}, status_code=403)
    token = await run_in_threadpool(_authenticate, request.headers.get("authorization", ""))
    if token is None:
        where = f"{base}/.well-known/oauth-protected-resource{MCP_PATH}"
        return JSONResponse(
            {"error": "invalid_token", "error_description": "Connect Claude to the app"},
            status_code=401,
            headers={"WWW-Authenticate": f'Bearer resource_metadata="{where}", scope="{SCOPE}"'},
        )
    request_id = None
    try:
        try:
            message = await request.json()
        except ValueError as exc:
            raise RpcError(-32700, "Parse error", 400) from exc
        request_id = message.get("id") if isinstance(message, dict) else None
        status, body = await _handle(request, token, message)
    except RpcError as exc:
        error: dict[str, Any] = {"code": exc.code, "message": exc.message}
        if exc.data is not None:
            error["data"] = exc.data
        status, body = exc.status, {"error": error}
    except Exception:  # noqa: BLE001
        log.exception("connector request failed")
        status, body = 200, {"error": {"code": -32603, "message": "Internal error"}}
    if body is None:
        return Response(status_code=status)
    return JSONResponse({"jsonrpc": "2.0", "id": request_id, **body}, status_code=status)


@mcp_router.get(MCP_PATH)
@mcp_router.delete(MCP_PATH)
def no_stream() -> Response:
    """There is no server-to-client stream and no protocol session."""
    return Response(status_code=405, headers={"Allow": "POST"})
