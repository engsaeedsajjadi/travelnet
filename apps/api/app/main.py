from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.db import get_engine
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.ratelimit import get_redis
from app.modules.agencies.router import admin_agencies_router, agencies_router, branches_router
from app.modules.bookings.router import (
    admin_bookings_router,
    agency_bookings_router,
    customer_bookings_router,
    supplier_bookings_router,
)
from app.modules.catalog.router import (
    admin_catalog_router,
    catalog_router,
    reference_router,
    supplier_catalog_router,
)
from app.modules.crm.router import crm_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.documents.router import documents_router
from app.modules.finance.router import (
    admin_finance_router,
    agency_finance_router,
    customer_finance_router,
    payments_router,
    supplier_finance_router,
)
from app.modules.identity.router import admin_users_router, auth_router, users_router
from app.modules.integrations.router import admin_integrations_router, integrations_router
from app.modules.marketplace.router import (
    admin_marketplace_router,
    marketplace_router,
    notifications_router,
    supplier_marketplace_router,
)
from app.modules.subscriptions.router import (
    admin_sub_router,
    agency_sub_router,
    plans_router,
    supplier_sub_router,
)
from app.modules.suppliers.router import admin_suppliers_router, suppliers_router
from app.modules.support.router import admin_support_router, support_router

APP_VERSION = "1.0.0"


def _init_error_reporting(dsn: str | None, environment: str, traces: float) -> None:
    """Sentry-compatible error reporting when SENTRY_DSN is set. No personal data is sent
    (no request bodies, cookies, headers with credentials or user IPs)."""
    if not dsn:
        return
    import sentry_sdk  # noqa: PLC0415

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=f"travelnet-api@{APP_VERSION}",
        send_default_pii=False,
        traces_sample_rate=traces,
    )


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    _init_error_reporting(settings.sentry_dsn, settings.app_env, settings.sentry_traces_sample_rate)
    app = FastAPI(
        title=settings.app_name,
        version=APP_VERSION,
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Agency-ID",
            "X-Supplier-ID",
            "Idempotency-Key",
            "X-Request-ID",
        ],
        expose_headers=["X-Request-ID"],
    )
    install_error_handlers(app)

    api = APIRouter(prefix=settings.api_prefix)
    for r in (
        auth_router,
        users_router,
        agencies_router,
        branches_router,
        admin_users_router,
        admin_agencies_router,
        supplier_catalog_router,
        suppliers_router,
        admin_suppliers_router,
        catalog_router,
        admin_catalog_router,
        reference_router,
        integrations_router,
        documents_router,
        admin_integrations_router,
        marketplace_router,
        supplier_marketplace_router,
        notifications_router,
        admin_marketplace_router,
        agency_bookings_router,
        customer_bookings_router,
        supplier_bookings_router,
        admin_bookings_router,
        agency_finance_router,
        customer_finance_router,
        payments_router,
        supplier_finance_router,
        admin_finance_router,
        plans_router,
        agency_sub_router,
        supplier_sub_router,
        admin_sub_router,
        crm_router,
        dashboard_router,
        support_router,
        admin_support_router,
    ):
        api.include_router(r)
    app.include_router(api)

    @app.get("/healthz", tags=["system"], include_in_schema=False)
    def liveness() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["system"], include_in_schema=False)
    def readiness() -> JSONResponse:
        checks: dict[str, str] = {}
        try:
            with get_engine().connect() as c:
                c.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "error"
        try:
            get_redis().ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "error"
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse(
            {"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503
        )

    if settings.metrics_enabled:

        @app.get("/metrics", include_in_schema=False)
        def metrics() -> Response:
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
