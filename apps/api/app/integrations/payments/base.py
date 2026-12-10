"""Payment gateway boundary (see docs/integrations/README.md, BLOCKERS B-01).

Rules enforced by callers (Phase 6 finance core):
  * A payment is successful ONLY after server-side `verify()` with the gateway.
  * A successful payment never implies a confirmed reservation.
  * `initiate` and `verify` are idempotent per `order_ref`.
No card data ever touches TravelNet: the customer pays on the gateway's hosted page.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from app.core.config import get_settings
from app.core.ratelimit import get_redis


class PaymentStatus(StrEnum):
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class PaymentInit:
    gateway: str
    gateway_ref: str  # gateway's token/authority
    redirect_url: str
    is_sandbox: bool


@dataclass(frozen=True)
class PaymentVerification:
    status: PaymentStatus
    gateway_ref: str
    amount: int
    currency: str
    tracking_code: str | None  # e.g. bank reference number (RRN) for succeeded payments
    is_sandbox: bool


class PaymentGatewayError(Exception):
    pass


class PaymentGateway(Protocol):
    name: str
    is_sandbox: bool

    def initiate(
        self, *, order_ref: str, amount: int, currency: str, callback_url: str, description: str
    ) -> PaymentInit: ...

    def verify(self, *, gateway_ref: str, amount: int, currency: str) -> PaymentVerification: ...

    def refund(self, *, gateway_ref: str, amount: int, currency: str) -> PaymentVerification: ...


class SandboxPaymentGateway:
    """TEST ONLY. Simulates a hosted payment page. Never moves money.

    `initiate` returns a URL to the API's sandbox page where a tester chooses the outcome;
    `verify` reports what the tester chose. State lives in Redis for 1 hour.
    """

    name = "sandbox"
    is_sandbox = True
    _TTL = 3600

    def __init__(self) -> None:
        if get_settings().app_env == "production":
            raise RuntimeError("Sandbox payment gateway is disabled in production")

    def _key(self, ref: str) -> str:
        return f"sandbox-pay:{ref}"

    def initiate(
        self, *, order_ref: str, amount: int, currency: str, callback_url: str, description: str
    ) -> PaymentInit:
        if amount <= 0:
            raise PaymentGatewayError("Amount must be positive")
        r = get_redis()
        idem = f"sandbox-pay-order:{order_ref}"
        existing = r.get(idem)
        ref = str(existing) if existing else "SBX-" + secrets.token_urlsafe(12)
        if not existing:
            r.hset(
                self._key(ref),
                mapping={
                    "status": PaymentStatus.PENDING,
                    "amount": amount,
                    "currency": currency,
                    "callback": callback_url,
                    "order_ref": order_ref,
                    "description": description,
                },
            )
            r.expire(self._key(ref), self._TTL)
            r.set(idem, ref, ex=self._TTL)
        base = get_settings().payment_callback_base_url.rstrip("/")
        return PaymentInit(
            self.name, ref, f"{base}/api/v1/integrations/sandbox-payment/{ref}", True
        )

    def lookup(self, gateway_ref: str) -> dict[str, str] | None:
        data = get_redis().hgetall(self._key(gateway_ref))
        return {str(k): str(v) for k, v in data.items()} if data else None

    def complete(self, gateway_ref: str, outcome: PaymentStatus) -> str:
        """Called by the sandbox page. Returns the merchant callback URL."""
        r = get_redis()
        data = r.hgetall(self._key(gateway_ref))
        if not data:
            raise PaymentGatewayError("Unknown or expired sandbox payment")
        if data["status"] == PaymentStatus.PENDING:
            r.hset(self._key(gateway_ref), "status", outcome)
            if outcome == PaymentStatus.SUCCEEDED:
                r.hset(self._key(gateway_ref), "tracking", "SBX-RRN-" + secrets.token_hex(5))
        return str(data["callback"])

    def verify(self, *, gateway_ref: str, amount: int, currency: str) -> PaymentVerification:
        data = self.lookup(gateway_ref)
        if not data:
            raise PaymentGatewayError("Unknown or expired sandbox payment")
        status = PaymentStatus(data["status"])
        if int(data["amount"]) != amount or data["currency"] != currency:
            # Amount tampering: never accept a payment for a different amount.
            status = PaymentStatus.FAILED
        return PaymentVerification(
            status, gateway_ref, int(data["amount"]), data["currency"], data.get("tracking"), True
        )

    def refund(self, *, gateway_ref: str, amount: int, currency: str) -> PaymentVerification:
        """Simulated refund of part or all of a succeeded sandbox payment (never moves money).
        Refunding more than was paid in total is rejected."""
        data = self.lookup(gateway_ref)
        if not data or data["status"] != PaymentStatus.SUCCEEDED:
            raise PaymentGatewayError("Only succeeded payments can be refunded")
        if data["currency"] != currency or amount <= 0:
            raise PaymentGatewayError("Invalid refund amount")
        r = get_redis()
        total = int(r.hincrby(self._key(gateway_ref), "refunded", amount))
        if total > int(data["amount"]):
            r.hincrby(self._key(gateway_ref), "refunded", -amount)
            raise PaymentGatewayError("Refund exceeds the paid amount")
        return PaymentVerification(
            PaymentStatus.SUCCEEDED,
            gateway_ref,
            amount,
            currency,
            "SBX-RFD-" + secrets.token_hex(5),
            True,
        )


def get_payment_gateway() -> PaymentGateway:
    kind = get_settings().payment_gateway
    if kind == "sandbox":
        return SandboxPaymentGateway()
    if kind == "http":
        from app.integrations.payments.http import HttpPaymentGateway  # noqa: PLC0415

        return HttpPaymentGateway()
    raise PaymentGatewayError(
        "No payment gateway is configured. Set PAYMENT_GATEWAY=http and PAYMENT_HTTP_* "
        "(docs/integrations/README.md)."
    )


async def callback_ref(request: object) -> str | None:
    """Find the gateway token in a callback request (query string or form POST). The field
    names come from PAYMENT_HTTP_CALLBACK_PARAMS; nothing else in the request is trusted."""
    from starlette.requests import Request  # noqa: PLC0415

    from app.integrations.templating import csv_values  # noqa: PLC0415

    assert isinstance(request, Request)
    names = ["gateway_ref", *sorted(csv_values(get_settings().payment_http_callback_params))]
    values: dict[str, str] = {k: v for k, v in request.query_params.items()}
    if request.method == "POST":
        ctype = request.headers.get("content-type", "")
        if "form" in ctype:
            form = await request.form()
            values.update({k: str(v) for k, v in form.items() if isinstance(v, str)})
    for n in names:
        v = values.get(n)
        if v and len(v) <= 128:
            return v
    return None
