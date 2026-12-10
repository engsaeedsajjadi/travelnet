"""Phase 9 integrations: the configuration-driven PSP adapter (request / start / verify /
refund, callback by GET or form POST), SMS + e-mail delivery of notifications through the
outbox, configurable VAT on TravelNet invoices, the e-invoice export and the scheduler."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import create_engine, text

from app.cli import scheduler
from app.core.config import Settings, get_settings
from app.core.ratelimit import get_redis
from app.integrations.email.base import InMemoryEmailProvider, set_email_provider
from app.integrations.payments.base import PaymentGatewayError, PaymentStatus
from app.integrations.payments.http import HttpPaymentGateway
from app.integrations.sms.base import InMemorySmsProvider, SmsDeliveryError, set_sms_provider
from app.modules.notifications.service import dispatch_due, mask
from app.modules.subscriptions.einvoice import export_pending
from app.modules.subscriptions.service import vat_amount
from tests.conftest import API, APP_URL
from tests.test_bookings import body, book, product
from tests.test_finance import key, platform, topup, wallet
from tests.test_marketplace import as_platform, verified_agency
from tests.test_subscriptions import PRICE, pay_invoice, plan, subscribe

# ================================================================ generic PSP adapter


class FakePsp:
    """A PSP that speaks JSON with field names chosen by the test, like a real one would."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.verify_code = 100
        self.verify_amount: int | None = None
        self.request_code = 100

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = (
            json.loads(request.content)
            if request.headers.get("content-type", "").startswith("application/json")
            else dict(httpx.QueryParams(request.content.decode()))
        )
        self.calls.append((request.url.path, body))
        if request.url.path == "/pg/request":
            return httpx.Response(
                200, json={"data": {"code": self.request_code, "authority": "A0000TEST123"}}
            )
        if request.url.path == "/pg/verify":
            amount = self.verify_amount if self.verify_amount is not None else body["amount"]
            return httpx.Response(
                200, json={"data": {"code": self.verify_code, "ref_id": 987654, "amount": amount}}
            )
        if request.url.path == "/pg/refund":
            return httpx.Response(200, json={"data": {"code": 100, "refund_id": "R-1"}})
        return httpx.Response(404)


@pytest.fixture
def psp(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakePsp]:
    fake = FakePsp()
    s = get_settings()
    values = {
        "payment_gateway": "http",
        "payment_http_name": "fakepsp",
        "payment_merchant_id": SecretStr("MERCHANT-1"),
        "payment_http_amount_unit": "IRT",
        "payment_http_request_url": "https://psp.test/pg/request",
        "payment_http_request_body": '{"merchant_id": "{merchant_id}", "amount": "{amount}", '
        '"callback_url": "{callback_url}", "description": "{description}", '
        '"metadata": {"order_id": "{order_ref}"}}',
        "payment_http_request_ok_path": "data.code",
        "payment_http_token_path": "data.authority",
        "payment_http_start_url": "https://psp.test/pg/StartPay/{token}",
        "payment_http_verify_url": "https://psp.test/pg/verify",
        "payment_http_verify_body": '{"merchant_id": "{merchant_id}", "amount": "{amount}", '
        '"authority": "{token}"}',
        "payment_http_verify_ok_path": "data.code",
        "payment_http_verify_ok_values": "100,101",
        "payment_http_verify_amount_path": "data.amount",
        "payment_http_tracking_path": "data.ref_id",
    }
    for k, v in values.items():
        monkeypatch.setattr(s, k, v)
    transport = httpx.MockTransport(fake.handler)

    def make() -> HttpPaymentGateway:
        return HttpPaymentGateway(client=httpx.Client(transport=transport))

    monkeypatch.setattr("app.modules.finance.service.get_payment_gateway", make)
    monkeypatch.setattr("app.integrations.payments.base.get_payment_gateway", make)
    monkeypatch.setattr("app.modules.integrations.router.get_payment_gateway", make)
    yield fake


def test_http_gateway_request_verify_and_refund(psp: FakePsp) -> None:
    gw = HttpPaymentGateway(client=httpx.Client(transport=httpx.MockTransport(psp.handler)))
    init = gw.initiate(
        order_ref="PAY-1",
        amount=1_250_000,
        currency="IRR",
        callback_url="https://x/cb",
        description="پرداخت",
    )
    assert init.gateway == "fakepsp" and init.is_sandbox is False
    assert init.gateway_ref == "A0000TEST123"
    assert init.redirect_url == "https://psp.test/pg/StartPay/A0000TEST123"
    _, sent = psp.calls[-1]
    # rials -> tomans, typed as a number; nested placeholders filled; secrets from settings
    assert sent["amount"] == 125_000 and sent["metadata"] == {"order_id": "PAY-1"}
    assert sent["merchant_id"] == "MERCHANT-1" and sent["callback_url"] == "https://x/cb"

    v = gw.verify(gateway_ref=init.gateway_ref, amount=1_250_000, currency="IRR")
    assert v.status == PaymentStatus.SUCCEEDED and v.tracking_code == "987654"
    assert psp.calls[-1][1] == {
        "merchant_id": "MERCHANT-1",
        "amount": 125_000,
        "authority": "A0000TEST123",
    }
    # amount reported by the PSP differs -> never accepted
    psp.verify_amount = 1
    assert gw.verify(gateway_ref="A", amount=1_250_000, currency="IRR").status == "failed"
    psp.verify_amount = None
    psp.verify_code = -51
    assert gw.verify(gateway_ref="A", amount=1_250_000, currency="IRR").status == "failed"
    # rejected request and non-toman amounts are errors, not payments
    psp.request_code = -9
    with pytest.raises(PaymentGatewayError):
        gw.initiate(order_ref="P", amount=10_000, currency="IRR", callback_url="u", description="")
    with pytest.raises(PaymentGatewayError):
        gw.initiate(order_ref="P", amount=10_005, currency="IRR", callback_url="u", description="")
    # no refund API configured -> explicit error (refund stays visible for manual handling)
    with pytest.raises(PaymentGatewayError, match="no refund API"):
        gw.refund(gateway_ref="A", amount=10_000, currency="IRR")


def test_http_gateway_refund_and_post_start(psp: FakePsp, monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "payment_http_refund_url", "https://psp.test/pg/refund")
    monkeypatch.setattr(s, "payment_http_refund_ok_path", "data.code")
    monkeypatch.setattr(s, "payment_http_refund_tracking_path", "data.refund_id")
    monkeypatch.setattr(s, "payment_http_start_method", "POST")
    monkeypatch.setattr(s, "payment_http_body_format", "form")
    monkeypatch.setattr(s, "payment_http_start_fields", '{"RefId": "{token}"}')
    gw = HttpPaymentGateway(client=httpx.Client(transport=httpx.MockTransport(psp.handler)))
    init = gw.initiate(
        order_ref="PAY-2",
        amount=20_000,
        currency="IRR",
        callback_url="https://x/cb",
        description="d",
    )
    # form-encoded request body
    assert psp.calls[-1][1]["amount"] == "2000"
    assert init.redirect_url.endswith(f"{s.api_prefix}/integrations/gateway-start/A0000TEST123")
    assert gw.start_form("A0000TEST123") == (
        "https://psp.test/pg/StartPay/A0000TEST123",
        {"RefId": "A0000TEST123"},
    )
    r = gw.refund(gateway_ref="A0000TEST123", amount=20_000, currency="IRR")
    assert r.status == PaymentStatus.SUCCEEDED and r.tracking_code == "R-1"


def test_gateway_start_page(client: Any, psp: FakePsp, monkeypatch: pytest.MonkeyPatch) -> None:
    s = get_settings()
    assert client.get(f"{API}/integrations/gateway-start/T1").status_code == 404  # GET mode
    monkeypatch.setattr(s, "payment_http_start_method", "POST")
    monkeypatch.setattr(s, "payment_http_start_fields", '{"RefId": "{token}"}')
    r = client.get(f"{API}/integrations/gateway-start/T1%22%3E")
    assert r.status_code == 200
    assert 'name="RefId" value="T1&quot;&gt;"' in r.text  # escaped
    assert "form-action https://psp.test" in r.headers["content-security-policy"]


def test_topup_through_http_gateway_with_form_post_callback(
    world: dict[str, Any], psp: FakePsp
) -> None:
    a = world["agency"]
    r = a.post(
        "/agencies/current/wallet/topups", json={"amount": 5_000_000}, headers={**a.h(), **key()}
    )
    assert r.status_code == 201, r.text
    assert r.json()["redirect_url"] == "https://psp.test/pg/StartPay/A0000TEST123"
    p = r.json()["payment"]
    assert p["is_sandbox"] is False
    assert wallet(a)["balance"] == 0
    # The PSP posts the payer back with its own field names; the status field is ignored.
    back = a.client.post(
        f"{API}/payments/callback",
        data={"Authority": "A0000TEST123", "Status": "OK"},
        follow_redirects=False,
    )
    assert back.status_code == 303, back.text
    assert back.headers["location"].endswith(f"/finance?payment={p['id']}")
    assert wallet(a)["balance"] == 5_000_000
    pays = a.get("/agencies/current/payments").json()["items"]
    assert pays[0]["status"] == "succeeded" and pays[0]["tracking_code"] == "987654"
    # replay is harmless; unknown token is 404
    a.client.get(f"{API}/payments/callback", params={"Authority": "A0000TEST123"})
    assert wallet(a)["balance"] == 5_000_000
    r = a.client.post(f"{API}/payments/callback", data={"Authority": "nope"})
    assert r.status_code == 404


def test_failed_verify_credits_nothing(world: dict[str, Any], psp: FakePsp) -> None:
    a = world["agency"]
    r = a.post(
        "/agencies/current/wallet/topups", json={"amount": 5_000_000}, headers={**a.h(), **key()}
    )
    psp.verify_code = -51
    a.client.get(f"{API}/payments/callback", params={"Authority": "A0000TEST123"})
    assert wallet(a)["balance"] == 0
    assert a.get("/agencies/current/payments").json()["items"][0]["status"] == "failed"
    assert r.status_code == 201


def test_admin_payment_test_with_http_gateway(platform_admin: Any, psp: FakePsp) -> None:
    admin = platform_admin()
    st = admin.get("/admin/integrations").json()
    assert st["payment"]["mode"] == "http:fakepsp" and st["payment"]["production_ready"] is True
    r = admin.post("/admin/integrations/payment/test", json={"amount": 10_000})
    assert r.status_code == 200, r.text
    assert r.json()["redirect_url"].startswith("https://psp.test/")
    res = admin.client.post(
        f"{API}/integrations/payment-test-result", data={"Authority": "A0000TEST123"}
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "succeeded" and res.json()["gateway"] == "fakepsp"
    # random tokens are not test payments
    assert (
        admin.client.get(
            f"{API}/integrations/payment-test-result", params={"Authority": "X"}
        ).status_code
        == 404
    )


def test_production_requires_https_psp_urls() -> None:
    base = {
        "app_env": "production",
        "jwt_secret": "x" * 40,
        "otp_pepper": "real-pepper-value",
        "sms_provider": "http",
        "sms_http_url": "https://sms.example/send",
        "sms_http_api_key": "k",
        "credentials_kek": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
        "allow_sandbox_providers": False,
        "storage_backend": "s3",
        "payment_gateway": "http",
    }
    with pytest.raises(ValidationError, match="https"):
        Settings(**base, payment_http_request_url="http://insecure")  # type: ignore[arg-type]
    ok = Settings(
        **base,  # type: ignore[arg-type]
        payment_http_request_url="https://p/r",
        payment_http_start_url="https://p/s/{token}",
        payment_http_verify_url="https://p/v",
        payment_http_request_body="",  # blank in .env means "use the default"
    )
    assert ok.payment_gateway == "http"


# ================================================================ notifications


@pytest.fixture
def mail() -> Iterator[InMemoryEmailProvider]:
    provider = InMemoryEmailProvider()
    set_email_provider(provider)
    yield provider
    set_email_provider(None)


@pytest.fixture
def world(agency_owner: Any, live_supplier: Any) -> dict[str, Any]:
    sup, admin = live_supplier()
    return {"sup": sup, "admin": admin, "agency": verified_agency(agency_owner, admin)}


def deliveries() -> list[dict[str, Any]]:
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            rows = c.execute(
                text(
                    "SELECT d.channel, d.status, d.attempts, d.recipient_masked, d.provider,"
                    " d.is_sandbox, d.last_error, n.kind FROM notification_deliveries d"
                    " JOIN notifications n ON n.id = d.notification_id ORDER BY d.created_at"
                )
            ).mappings()
            return [dict(r) for r in rows]
    finally:
        eng.dispose()


def test_customer_booking_sends_sms_and_email(
    world: dict[str, Any], login: Any, sms: InMemorySmsProvider, mail: InMemoryEmailProvider
) -> None:
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin, booking_mode="request")
    cust = login()
    as_platform("UPDATE users SET email = 'cust@example.ir' WHERE id = :u", u=cust.user_id)
    b = book(cust, body(pid), path="/me/bookings").json()
    assert b["status"] == "pending_supplier"
    r = sup.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code == 200, r.text

    queued = deliveries()
    kinds = {(d["kind"], d["channel"]) for d in queued}
    # the supplier hears about the request, the customer about the confirmation
    assert ("booking.pending_supplier", "sms") in kinds
    assert ("booking.confirmed", "sms") in kinds and ("booking.confirmed", "email") in kinds
    assert all(d["status"] == "pending" for d in queued)

    res = dispatch_due()
    assert res.sent >= 3 and res.failed == 0
    cust_mobile = "+98" + cust.mobile[1:]
    texts = [t for m, t in sms.texts if m == cust_mobile]
    assert texts and b["reference"] in texts[-1] and "/account/bookings/" in texts[-1]
    assert texts[-1].startswith("تراول‌نت:")
    to, subject, mail_body = mail.outbox[-1]
    assert to == "cust@example.ir" and "تراول‌نت" in subject and b["reference"] in mail_body
    sent = [d for d in deliveries() if d["status"] == "sent"]
    assert sent and all(d["is_sandbox"] is True and d["provider"] == "memory" for d in sent)
    assert all("***" in (d["recipient_masked"] or "") for d in sent)
    # nothing left to send
    assert dispatch_due().sent == 0


def test_delivery_retries_then_fails_and_skips_missing_address(
    world: dict[str, Any], login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken(InMemorySmsProvider):
        def send_text(self, mobile: str, text: str) -> None:
            raise SmsDeliveryError("provider down")

    monkeypatch.setattr(get_settings(), "notify_max_attempts", 2)
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin, booking_mode="request")
    cust = login()
    b = book(cust, body(pid), path="/me/bookings").json()
    sup.post(f"/suppliers/current/bookings/{b['id']}/reject", json={"reason": "پر است"})
    set_sms_provider(Broken())
    set_email_provider(InMemoryEmailProvider())
    r1 = dispatch_due()
    assert r1.retry >= 1 and r1.sent == 0
    by = {(d["kind"], d["channel"]): d for d in deliveries()}
    sms_row = by[("booking.rejected", "sms")]
    assert sms_row["status"] == "pending" and sms_row["attempts"] == 1
    assert "provider down" in sms_row["last_error"]
    # customer has no e-mail address -> skipped, not retried
    assert by[("booking.rejected", "email")]["status"] == "skipped"
    as_platform("UPDATE notification_deliveries SET next_attempt_at = now()")
    r2 = dispatch_due()
    assert r2.failed >= 1
    assert {d["status"] for d in deliveries() if d["channel"] == "sms"} == {"failed"}
    set_email_provider(None)


def test_outbound_kinds_and_switches(
    world: dict[str, Any], login: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "notify_email_enabled", False)
    monkeypatch.setattr(s, "notify_outbound_kinds", "dispute.*")
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin)
    cust = login()
    book(cust, body(pid), path="/me/bookings")
    assert deliveries() == []


def test_tenants_cannot_read_the_outbox(world: dict[str, Any], login: Any) -> None:
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin)
    book(login(), body(pid), path="/me/bookings")
    assert deliveries()
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(
                text("SELECT set_config('app.supplier_id', :s, true)"), {"s": sup.supplier_id}
            )
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": sup.user_id})
            n = c.execute(text("SELECT count(*) FROM notification_deliveries")).scalar_one()
            assert n == 0
    finally:
        eng.dispose()


def test_mask() -> None:
    assert mask("+989121234567") == "+98912***567"
    assert mask("ali@example.ir") == "a***@example.ir"


def test_admin_status_and_email_test(platform_admin: Any, mail: InMemoryEmailProvider) -> None:
    admin = platform_admin()
    st = admin.get("/admin/integrations").json()
    assert st["email"]["mode"] == "console" and st["email"]["production_ready"] is False
    assert st["tax"]["vat_rate_bps"] == 0 and st["tax"]["einvoice_mode"] == "disabled"
    assert isinstance(st["notifications"], dict)
    r = admin.post("/admin/integrations/email/test", json={"to": "ops@example.ir"})
    assert r.status_code == 202, r.text
    assert mail.outbox[-1][0] == "ops@example.ir"
    assert admin.post("/admin/integrations/email/test", json={"to": "bad"}).status_code == 422


# ================================================================ VAT and e-invoices


def test_vat_on_invoices_ledger_and_einvoice_export(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "vat_rate_bps", 1000)
    monkeypatch.setattr(s, "einvoice_mode", "export")
    monkeypatch.setattr(s, "seller_national_id", "10101010101")
    admin, a = world["admin"], world["agency"]
    p = plan(admin)
    [inv] = subscribe(a, p["id"]).json()["open_invoices"]
    assert (inv["amount"], inv["tax_rate_bps"], inv["tax_amount"], inv["total"]) == (
        PRICE,
        1000,
        PRICE // 10,
        PRICE + PRICE // 10,
    )
    assert inv["einvoice_status"] == "not_required"
    topup(a, inv["total"])
    r = pay_invoice(a, inv["id"], "wallet")
    assert r.status_code == 200, r.text
    assert r.json()["invoice"]["einvoice_status"] == "pending"
    assert wallet(a)["balance"] == 0
    acc = platform(admin)
    assert acc["subscription_revenue"] == PRICE and acc["vat_payable"] == PRICE // 10

    assert export_pending(str(tmp_path)) == 1
    doc = json.loads((tmp_path / f"{inv['number']}.json").read_text("utf-8"))
    assert doc["format"] == "travelnet-einvoice-v1"
    assert doc["totals"] == {"net": PRICE, "vat": PRICE // 10, "total": PRICE + PRICE // 10}
    assert doc["seller"]["national_id"] == "10101010101"
    assert doc["buyer"]["type"] == "agency" and doc["paid_at_jalali"]
    assert export_pending(str(tmp_path)) == 0  # exactly once


def test_vat_rounding() -> None:
    assert vat_amount(0, 1000) == 0
    assert vat_amount(15, 1000) == 2  # 1.5 -> 2 (half up)
    assert vat_amount(14, 1000) == 1
    assert vat_amount(30_000_000, 0) == 0


# ================================================================ scheduler


def test_scheduler_runs_each_job_once_per_interval(
    world: dict[str, Any], login: Any, sms: InMemorySmsProvider
) -> None:
    for k in get_redis().scan_iter("scheduler:*"):
        get_redis().delete(k)
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin)
    book(login(), body(pid), path="/me/bookings")
    scheduler(once=True)
    assert {d["status"] for d in deliveries() if d["channel"] == "sms"} == {"sent"}
    assert get_redis().exists("scheduler:send-notifications")
    # a second replica in the same interval does nothing
    before = len(sms.texts)
    book(login(), body(pid), path="/me/bookings")
    scheduler(once=True)
    assert len(sms.texts) == before
    for k in get_redis().scan_iter("scheduler:*"):
        get_redis().delete(k)
