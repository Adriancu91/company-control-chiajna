import logging
import uuid

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import __version__
from app.assistant.oauth import oauth_router
from app.assistant.oauth import router as connector_router
from app.assistant.server import mcp_router
from app.assistant.trace import router as trace_router
from app.audit.router import router as audit_router
from app.auth.router import router as auth_router
from app.core.config import get_settings
from app.core.context import RequestContext, set_context
from app.core.db import get_sessionmaker
from app.core.errors import AppError, app_error_handler, validation_error_handler
from app.operations.attachments import router as attachments_router
from app.operations.cargo import router as cargo_router
from app.operations.documents import router as documents_router
from app.operations.features import router as features_router
from app.operations.gate import router as gate_router
from app.operations.incidents import router as incidents_router
from app.operations.nomenclature import router as nomenclature_router
from app.operations.notifications import router as notifications_router
from app.operations.pdfs import router as pdfs_router
from app.operations.prices import router as prices_router
from app.operations.receptions import router as receptions_router
from app.operations.removals import router as removals_router
from app.operations.reports import router as reports_router
from app.operations.search import router as search_router
from app.operations.settings import router as settings_router
from app.operations.shifts import router as shifts_router
from app.operations.siatd import router as siatd_router
from app.operations.site import router as site_router
from app.operations.stock import router as stock_router
from app.operations.stock_count import router as stock_count_router
from app.operations.transports import router as transports_router
from app.operations.treatment import router as treatment_router
from app.storage.base import get_storage
from app.users.router import router as users_router

log = logging.getLogger("ccc")


def create_app() -> FastAPI:
    s = get_settings()
    docs = s.api_docs_enabled
    app = FastAPI(
        title="Company Control Chiajna API",
        version=__version__,
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)

    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=s.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=[
                "authorization",
                "content-type",
                "x-ccc-csrf",
                "idempotency-key",
                "x-ccc-queued",
            ],
        )

    @app.middleware("http")
    async def context_and_headers(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        set_context(
            RequestContext(
                request_id=rid[:64],
                ip=request.client.host if request.client else None,
                user_agent=request.headers.get("user-agent"),
            )
        )
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid[:64]
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    api = APIRouter(prefix="/api/v1")
    api.include_router(auth_router)
    api.include_router(users_router)
    api.include_router(audit_router)
    api.include_router(nomenclature_router)
    api.include_router(transports_router)
    api.include_router(attachments_router)
    api.include_router(incidents_router)
    api.include_router(cargo_router)
    api.include_router(prices_router)
    api.include_router(gate_router)
    api.include_router(removals_router)
    api.include_router(shifts_router)
    api.include_router(stock_router)
    api.include_router(receptions_router)
    api.include_router(treatment_router)
    api.include_router(site_router)
    api.include_router(pdfs_router)
    api.include_router(documents_router)
    api.include_router(settings_router)
    api.include_router(search_router)
    api.include_router(notifications_router)
    api.include_router(reports_router)
    api.include_router(siatd_router)
    api.include_router(features_router)
    api.include_router(stock_count_router)
    api.include_router(trace_router)
    api.include_router(connector_router)
    app.include_router(api)
    # the administrator's Claude app: sign-in (OAuth) and the MCP endpoint /api/mcp
    app.include_router(oauth_router)
    app.include_router(mcp_router)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        checks = {"database": False, "storage": False}
        try:
            with get_sessionmaker()() as db:
                db.execute(text("SELECT 1"))
            checks["database"] = True
        except Exception:  # noqa: BLE001
            log.exception("database health check failed")
        try:
            checks["storage"] = get_storage(get_settings()).healthy()
        except Exception:  # noqa: BLE001
            log.exception("storage health check failed")
        ok = all(checks.values())
        return JSONResponse(
            {"status": "ok" if ok else "degraded", "checks": checks, "version": __version__},
            status_code=200 if ok else 503,
        )

    return app


app = create_app()
