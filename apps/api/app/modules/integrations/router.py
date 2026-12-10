"""Integration status for operators, and the TEST-ONLY sandbox payment page."""

from __future__ import annotations

import html
import secrets
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, RedirectResponse

from app.core.auth import Principal, require_platform
from app.core.config import get_settings
from app.core.db import get_db, platform_scope
from app.core.errors import AppError, NotFound
from app.core.ratelimit import get_redis
from app.integrations.email.base import EmailDeliveryError, get_email_provider
from app.integrations.payments.base import (
    PaymentGatewayError,
    PaymentStatus,
    SandboxPaymentGateway,
    callback_ref,
    get_payment_gateway,
)
from app.integrations.sms.base import HttpSmsProvider, SmsDeliveryError, get_sms_provider
from app.integrations.travel.base import provider_classes
from app.modules.identity.rbac import P
from app.modules.identity.schemas import MobileIn
from app.modules.notifications import service as notifications
from app.modules.subscriptions.models import SubscriptionInvoice

integrations_router = APIRouter(prefix="/integrations", tags=["integrations"])
admin_integrations_router = APIRouter(prefix="/admin/integrations", tags=["admin"])


class IntegrationStatus(BaseModel):
    name: str
    mode: str
    configured: bool
    production_ready: bool
    notes: str


class TaxStatus(BaseModel):
    vat_rate_bps: int
    einvoice_mode: str
    seller_configured: bool
    pending_exports: int
    notes: str


class IntegrationsOut(BaseModel):
    environment: str
    sms: IntegrationStatus
    email: IntegrationStatus
    payment: IntegrationStatus
    storage: IntegrationStatus
    notifications: dict[str, int]
    tax: TaxStatus
    travel_adapters: list[dict[str, Any]]


@admin_integrations_router.get("", response_model=IntegrationsOut)
def integrations_status(
    _: Principal = Depends(require_platform(P.ADMIN_INTEGRATIONS_READ)),
    db: Session = Depends(get_db),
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
    http_pay = s.payment_gateway == "http"
    http_pay_ok = http_pay and bool(
        s.payment_http_request_url
        and s.payment_http_start_url
        and s.payment_http_verify_url
        and s.payment_merchant_id
    )
    pay = IntegrationStatus(
        name="payment",
        mode=s.payment_gateway if not http_pay else f"http:{s.payment_http_name}",
        configured=s.payment_gateway == "sandbox" or http_pay_ok,
        production_ready=http_pay_ok,
        notes={
            "sandbox": "Sandbox gateway: simulated, no money moves.",
            "disabled": "Online payment is off. Set PAYMENT_GATEWAY=http and PAYMENT_HTTP_*.",
        }.get(
            s.payment_gateway,
            "Generic PSP adapter configured. Confirm with a real test payment (button below)."
            if http_pay_ok
            else "PAYMENT_GATEWAY=http but PAYMENT_HTTP_* / PAYMENT_MERCHANT_ID are incomplete.",
        ),
    )
    smtp_ok = s.email_provider == "smtp" and bool(s.smtp_host and s.email_from)
    email = IntegrationStatus(
        name="email",
        mode=s.email_provider,
        configured=smtp_ok or s.email_provider != "smtp",
        production_ready=smtp_ok,
        notes="SMTP configured"
        if smtp_ok
        else "Development adapter: e-mails are logged, not sent. Set EMAIL_PROVIDER=smtp "
        "and SMTP_* / EMAIL_FROM.",
    )
    with platform_scope(db):
        notif = notifications.counts(db)
        pending_exports = db.execute(
            select(func.count())
            .select_from(SubscriptionInvoice)
            .where(SubscriptionInvoice.einvoice_status == "pending")
        ).scalar_one()
    seller_ok = bool(s.seller_national_id and s.seller_economic_code)
    tax = TaxStatus(
        vat_rate_bps=s.vat_rate_bps,
        einvoice_mode=s.einvoice_mode,
        seller_configured=seller_ok,
        pending_exports=int(pending_exports),
        notes="Defaults: VAT 0 and no e-invoice hand-off until your accountant confirms "
        "VAT_RATE_BPS, EINVOICE_MODE and SELLER_* (BLOCKERS B-07)."
        if s.vat_rate_bps == 0 or not seller_ok
        else "VAT and seller details configured.",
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
        environment=s.app_env,
        sms=sms,
        email=email,
        payment=pay,
        storage=storage,
        notifications=notif,
        tax=tax,
        travel_adapters=adapters,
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


class EmailTestIn(BaseModel):
    to: EmailStr


@admin_integrations_router.post("/email/test", status_code=202)
def email_test(
    body: EmailTestIn,
    _: Principal = Depends(require_platform(P.ADMIN_INTEGRATIONS_READ)),
) -> dict[str, str]:
    """Send a test e-mail through the configured adapter."""
    provider = get_email_provider()
    try:
        provider.send(
            str(body.to), "آزمایش ایمیل تراول‌نت", "این یک پیام آزمایشی از پنل مدیریت است."
        )
    except EmailDeliveryError as exc:
        raise AppError(
            "E-mail server rejected the message",
            code="email_unavailable",
            status_code=502,
            details={"reason": str(exc)[:300]},
        ) from exc
    return {"status": "sent", "provider": provider.name}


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
    # Remember the test so the result page can verify it (and only test payments).
    get_redis().set(f"pay-test:{init.gateway_ref}", body.amount, ex=3600)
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


@integrations_router.api_route(
    "/payment-test-result", methods=["GET", "POST"], include_in_schema=False
)
async def payment_test_result(request: Request) -> dict[str, Any]:
    """Landing page for admin gateway tests: verifies the test payment server-side with
    whatever gateway is configured, and shows the outcome. Real payments never land here."""
    ref = await callback_ref(request)
    amount = get_redis().get(f"pay-test:{ref}") if ref else None
    if ref is None or amount is None:
        raise NotFound("Unknown test payment")
    try:
        gw = get_payment_gateway()
        v = await run_in_threadpool(
            gw.verify, gateway_ref=ref, amount=int(str(amount)), currency="IRR"
        )
    except PaymentGatewayError as exc:
        raise AppError(str(exc), code="payment_unavailable", status_code=503) from exc
    return {
        "gateway": gw.name,
        "status": v.status,
        "amount": v.amount,
        "tracking_code": v.tracking_code,
        "is_sandbox": v.is_sandbox,
    }


_START = """<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<title>انتقال به درگاه</title></head><body onload="document.forms[0].submit()">
<form method="post" action="{action}">{fields}<noscript><button>ادامه به درگاه پرداخت
</button></noscript></form><p>در حال انتقال به درگاه بانک…</p></body></html>"""


@integrations_router.get(
    "/gateway-start/{token}", response_class=HTMLResponse, include_in_schema=False
)
def gateway_start(token: str) -> HTMLResponse:
    """Auto-submitting form for PSPs whose payment page must be opened with a form POST
    (PAYMENT_HTTP_START_METHOD=POST). Carries only the gateway token, never card data."""
    s = get_settings()
    if s.payment_gateway != "http" or s.payment_http_start_method != "POST" or len(token) > 128:
        raise NotFound("Not found")
    from app.integrations.payments.http import HttpPaymentGateway  # noqa: PLC0415

    action, fields = HttpPaymentGateway().start_form(token)
    inputs = "".join(
        f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">'
        for k, v in fields.items()
    )
    origin = "/".join(action.split("/")[:3])
    return HTMLResponse(
        _START.format(action=html.escape(action), fields=inputs),
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; "
            f"form-action {origin}",
        },
    )
