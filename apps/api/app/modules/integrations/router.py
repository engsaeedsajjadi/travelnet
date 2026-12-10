"""Integration status for operators, and the TEST-ONLY sandbox payment page."""

from __future__ import annotations

import html
import secrets
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
from pydantic import BaseModel, Field
from starlette.responses import HTMLResponse, RedirectResponse

from app.core.auth import Principal, require_platform
from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.integrations.payments.base import (
    PaymentGatewayError,
    PaymentStatus,
    SandboxPaymentGateway,
    get_payment_gateway,
)
from app.integrations.sms.base import HttpSmsProvider, SmsDeliveryError, get_sms_provider
from app.integrations.travel.base import provider_classes
from app.modules.identity.rbac import P
from app.modules.identity.schemas import MobileIn

integrations_router = APIRouter(prefix="/integrations", tags=["integrations"])
admin_integrations_router = APIRouter(prefix="/admin/integrations", tags=["admin"])


class IntegrationStatus(BaseModel):
    name: str
    mode: str
    configured: bool
    production_ready: bool
    notes: str


class IntegrationsOut(BaseModel):
    environment: str
    sms: IntegrationStatus
    payment: IntegrationStatus
    storage: IntegrationStatus
    travel_adapters: list[dict[str, Any]]


@admin_integrations_router.get("", response_model=IntegrationsOut)
def integrations_status(
    _: Principal = Depends(require_platform(P.ADMIN_INTEGRATIONS_READ)),
) -> IntegrationsOut:
    """Which adapters are active. Never returns secret values, only whether they are set."""
    s = get_settings()
    sms_ok = s.sms_provider == "http" and bool(s.sms_http_url and s.sms_http_api_key)
    sms = IntegrationStatus(
        name="sms",
        mode=s.sms_provider,
        configured=sms_ok or s.sms_provider != "http",
        production_ready=sms_ok,
        notes="HTTP adapter configured"
        if sms_ok
        else "Development adapter: codes are logged, no SMS is sent. Set SMS_PROVIDER=http "
        "and SMS_HTTP_* to use a real provider.",
    )
    pay = IntegrationStatus(
        name="payment",
        mode=s.payment_gateway,
        configured=s.payment_gateway == "sandbox",
        production_ready=False,
        notes="Sandbox gateway: simulated, no money moves."
        if s.payment_gateway == "sandbox"
        else "No gateway configured. A PSP-specific adapter is required (see docs/integrations).",
    )
    storage = IntegrationStatus(
        name="storage",
        mode=s.storage_backend,
        configured=s.storage_backend == "local" or bool(s.s3_endpoint_url and s.s3_access_key),
        production_ready=s.storage_backend == "s3",
        notes="Local disk (development only)"
        if s.storage_backend == "local"
        else f"S3-compatible bucket {s.s3_bucket}",
    )
    adapters = [
        {
            "code": c.code,
            "display_name": c.display_name,
            "is_sandbox": c.is_sandbox,
            "enabled": (not c.is_sandbox) or s.allow_sandbox_providers,
            "services": sorted(c.services),
        }
        for c in provider_classes().values()
    ]
    return IntegrationsOut(
        environment=s.app_env, sms=sms, payment=pay, storage=storage, travel_adapters=adapters
    )


class SmsTestIn(MobileIn):
    pass


@admin_integrations_router.post("/sms/test", status_code=202)
def sms_test(
    body: SmsTestIn,
    _: Principal = Depends(require_platform(P.ADMIN_INTEGRATIONS_READ)),
) -> dict[str, str]:
    """Send a test OTP-format message (random code) through the configured SMS adapter."""
    mobile = body.mobile
    provider = get_sms_provider()
    try:
        provider.send_otp(mobile, f"{secrets.randbelow(10**6):06d}")
    except SmsDeliveryError as exc:
        raise AppError(
            "SMS provider rejected the request",
            code="sms_unavailable",
            status_code=502,
            details={"reason": str(exc)[:300]},
        ) from exc
    return {
        "status": "sent",
        "provider": "http"
        if isinstance(provider, HttpSmsProvider)
        else get_settings().sms_provider,
    }


class PaymentTestIn(BaseModel):
    amount: int = Field(default=10_000, ge=1_000, le=10_000_000, description="IRR")


@admin_integrations_router.post("/payment/test")
def payment_test(
    body: PaymentTestIn,
    _: Principal = Depends(require_platform(P.ADMIN_INTEGRATIONS_READ)),
) -> dict[str, Any]:
    """Start a test payment to exercise the gateway round trip (sandbox: nothing is charged)."""
    s = get_settings()
    try:
        gw = get_payment_gateway()
        ref = "TEST-" + secrets.token_hex(6)
        init = gw.initiate(
            order_ref=ref,
            amount=body.amount,
            currency="IRR",
            callback_url=f"{s.payment_callback_base_url.rstrip('/')}"
            f"{s.api_prefix}/integrations/payment-test-result",
            description="TravelNet gateway test",
        )
    except PaymentGatewayError as exc:
        raise AppError(str(exc), code="payment_unavailable", status_code=503) from exc
    return {
        "order_ref": ref,
        "gateway_ref": init.gateway_ref,
        "redirect_url": init.redirect_url,
        "is_sandbox": init.is_sandbox,
    }


# ---------------------------------------------------------------- sandbox payment page


def _sandbox() -> SandboxPaymentGateway:
    s = get_settings()
    if s.payment_gateway != "sandbox" or s.app_env == "production":
        raise NotFound("Not found")
    return SandboxPaymentGateway()


_PAGE = """<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>درگاه آزمایشی</title><style>
body{{font-family:Vazirmatn,Tahoma,sans-serif;background:#f6f7f9;margin:0;padding:24px}}
.c{{max-width:420px;margin:auto;background:#fff;border-radius:12px;padding:24px;
box-shadow:0 1px 4px #0002}}.w{{background:#fff4e5;color:#8a4b00;padding:12px;border-radius:8px}}
button{{width:100%;padding:12px;margin-top:10px;border:0;border-radius:8px;font:inherit;
cursor:pointer}}.ok{{background:#0f766e;color:#fff}}.no{{background:#e5e7eb}}</style></head>
<body><div class="c"><p class="w"><b>درگاه آزمایشی (Sandbox)</b> — هیچ پولی جابه‌جا
نمی‌شود و این پرداخت واقعی نیست.</p>
<p>شرح: {desc}</p><p>مبلغ: {amount} ریال</p><p>شناسه: {ref}</p>
<form method="post" action="{action}"><button class="ok" name="outcome" value="succeeded">
شبیه‌سازی پرداخت موفق</button><button class="no" name="outcome" value="failed">
شبیه‌سازی پرداخت ناموفق</button><button class="no" name="outcome" value="cancelled">
انصراف</button></form></div></body></html>"""


def _return_origins() -> str:
    s = get_settings()
    origins = {s.agency_app_url, s.web_app_url, s.payment_callback_base_url}
    return " ".join(sorted("/".join(o.split("/")[:3]) for o in origins if o))


@integrations_router.get(
    "/sandbox-payment/{gateway_ref}", response_class=HTMLResponse, include_in_schema=False
)
def sandbox_payment_page(gateway_ref: str, request: Request) -> HTMLResponse:
    gw = _sandbox()
    data = gw.lookup(gateway_ref)
    if data is None:
        raise NotFound("Unknown or expired sandbox payment")
    body = _PAGE.format(
        desc=html.escape(data.get("description", "")),
        amount=f"{int(data['amount']):,}",
        ref=html.escape(gateway_ref),
        action=html.escape(str(request.url.path) + "/complete"),
    )
    return HTMLResponse(
        body,
        headers={
            "Cache-Control": "no-store",
            # form-action also governs the redirect chain after submit (complete -> payment
            # callback -> the payer's app), so the apps the callback returns to are allowed.
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
            f"form-action 'self' {_return_origins()}",
        },
    )


@integrations_router.post("/sandbox-payment/{gateway_ref}/complete", include_in_schema=False)
def sandbox_payment_complete(gateway_ref: str, outcome: str = Form(...)) -> RedirectResponse:
    gw = _sandbox()
    try:
        status = PaymentStatus(outcome)
    except ValueError as exc:
        raise AppError("Invalid outcome", code="validation_error", status_code=422) from exc
    if status not in {PaymentStatus.SUCCEEDED, PaymentStatus.FAILED, PaymentStatus.CANCELLED}:
        raise AppError("Invalid outcome", code="validation_error", status_code=422)
    try:
        callback = gw.complete(gateway_ref, status)
    except PaymentGatewayError as exc:
        raise NotFound(str(exc)) from exc
    sep = "&" if "?" in callback else "?"
    return RedirectResponse(f"{callback}{sep}gateway_ref={gateway_ref}", status_code=303)


@integrations_router.get("/payment-test-result", include_in_schema=False)
def payment_test_result(gateway_ref: str) -> dict[str, Any]:
    """Landing page for admin gateway tests: verifies the payment server-side."""
    gw = _sandbox()
    data = gw.lookup(gateway_ref)
    if data is None or not str(data.get("order_ref", "")).startswith("TEST-"):
        raise NotFound("Unknown test payment")
    v = gw.verify(gateway_ref=gateway_ref, amount=int(data["amount"]), currency="IRR")
    return {
        "status": v.status,
        "amount": v.amount,
        "tracking_code": v.tracking_code,
        "is_sandbox": v.is_sandbox,
    }
