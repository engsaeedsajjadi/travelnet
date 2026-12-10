"""Generic, configuration-driven PSP adapter (PAYMENT_GATEWAY=http).

Iranian PSPs connected to Shaparak follow the same three steps with different field names:

1. *request*: the merchant server sends amount, order id and callback URL and receives a
   token (authority / RefId / token);
2. *start*: the payer's browser is sent to the PSP page with that token (GET link, or a form
   POST for some banks);
3. *verify*: after the payer returns, the merchant server confirms the token and amount and
   receives the bank reference (RRN). Money counts only after this step.

Every URL, body and response field comes from ``PAYMENT_HTTP_*`` settings, so a PSP is
connected by configuration. It is NOT verified against any PSP until real merchant
credentials are configured and the admin gateway test completes a real verify round trip.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

from app.core.config import Settings, get_settings
from app.integrations.payments.base import (
    PaymentGatewayError,
    PaymentInit,
    PaymentStatus,
    PaymentVerification,
)
from app.integrations.templating import csv_values, dig, fill, fill_text, parse_json_template

log = structlog.get_logger("payments.http")


class HttpPaymentGateway:
    is_sandbox = False

    def __init__(self, client: httpx.Client | None = None, settings: Settings | None = None):
        s = settings or get_settings()
        missing = [
            n
            for n, v in (
                ("PAYMENT_HTTP_REQUEST_URL", s.payment_http_request_url),
                ("PAYMENT_HTTP_START_URL", s.payment_http_start_url),
                ("PAYMENT_HTTP_VERIFY_URL", s.payment_http_verify_url),
                ("PAYMENT_MERCHANT_ID", s.payment_merchant_id),
            )
            if not v
        ]
        if missing:
            raise PaymentGatewayError(
                "Payment gateway is not configured: set " + ", ".join(missing)
            )
        self._s = s
        self.name = s.payment_http_name
        self._client = client or httpx.Client(timeout=s.payment_http_timeout_seconds)

    # ------------------------------------------------------------------ helpers

    def _psp_amount(self, amount: int, currency: str) -> int:
        """TravelNet stores rials. Some PSPs take tomans (1 toman = 10 rials)."""
        if currency != "IRR":
            raise PaymentGatewayError(f"Currency {currency} is not supported by this gateway")
        if self._s.payment_http_amount_unit == "IRT":
            if amount % 10:
                raise PaymentGatewayError("Amount is not a whole number of tomans")
            return amount // 10
        return amount

    def _params(self, **extra: Any) -> dict[str, Any]:
        s = self._s
        return {
            "merchant_id": s.payment_merchant_id.get_secret_value()
            if s.payment_merchant_id
            else "",
            "api_key": s.payment_api_key.get_secret_value() if s.payment_api_key else "",
            "terminal_id": s.payment_terminal_id or "",
            **extra,
        }

    def _call(self, url: str, body_template: str, params: dict[str, Any], step: str) -> Any:
        s = self._s
        body = fill(parse_json_template(body_template, f"PAYMENT_HTTP_{step.upper()}_BODY"), params)
        headers: dict[str, str] = {"Accept": "application/json"}
        if s.payment_http_auth_header and s.payment_api_key:
            key = s.payment_api_key.get_secret_value()
            headers[s.payment_http_auth_header] = f"{s.payment_http_auth_scheme} {key}".strip()
        try:
            target = fill_text(url, params)
            if s.payment_http_body_format == "form":
                form = {str(k): str(v) for k, v in dict(body).items()}
                resp = self._client.post(target, data=form, headers=headers)
            else:
                resp = self._client.post(target, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise PaymentGatewayError(
                f"Gateway unreachable during {step}: {type(exc).__name__}"
            ) from exc
        try:
            data = resp.json()
        except ValueError:
            data = None
        if resp.status_code >= 500 or data is None:
            log.error("psp_bad_response", step=step, status=resp.status_code)
            raise PaymentGatewayError(f"Gateway returned HTTP {resp.status_code} during {step}")
        return data

    @staticmethod
    def _ok(data: Any, path: str | None, ok_values: str) -> bool:
        if not path:
            return True
        return str(dig(data, path)) in csv_values(ok_values)

    # ------------------------------------------------------------------ protocol

    def initiate(
        self, *, order_ref: str, amount: int, currency: str, callback_url: str, description: str
    ) -> PaymentInit:
        s = self._s
        if amount <= 0:
            raise PaymentGatewayError("Amount must be positive")
        params = self._params(
            amount=self._psp_amount(amount, currency),
            order_ref=order_ref,
            callback_url=callback_url,
            description=description,
        )
        data = self._call(
            s.payment_http_request_url or "", s.payment_http_request_body, params, "request"
        )
        token = dig(data, s.payment_http_token_path)
        if not self._ok(data, s.payment_http_request_ok_path, s.payment_http_request_ok_values) or (
            token in (None, "")
        ):
            code = (
                dig(data, s.payment_http_request_ok_path)
                if s.payment_http_request_ok_path
                else None
            )
            log.warning("psp_request_rejected", code=str(code)[:40])
            raise PaymentGatewayError(f"Gateway rejected the payment request (code {code})")
        token = str(token)
        if len(token) > 128:
            raise PaymentGatewayError("Gateway token is longer than 128 characters")
        if s.payment_http_start_method == "POST":
            # Banks that need a form POST: the browser goes to our auto-submit page first.
            base = s.payment_callback_base_url.rstrip("/")
            redirect = f"{base}{s.api_prefix}/integrations/gateway-start/{token}"
        else:
            redirect = fill_text(s.payment_http_start_url or "", {"token": token})
        return PaymentInit(self.name, token, redirect, False)

    def start_form(self, token: str) -> tuple[str, dict[str, str]]:
        """Action URL and hidden fields for PSPs that need a form POST to their page."""
        s = self._s
        fields = fill(
            parse_json_template(s.payment_http_start_fields, "PAYMENT_HTTP_START_FIELDS"),
            self._params(token=token),
        )
        return (
            fill_text(s.payment_http_start_url or "", {"token": token}),
            {str(k): str(v) for k, v in dict(fields).items()},
        )

    def verify(self, *, gateway_ref: str, amount: int, currency: str) -> PaymentVerification:
        s = self._s
        psp_amount = self._psp_amount(amount, currency)
        params = self._params(amount=psp_amount, token=gateway_ref)
        data = self._call(
            s.payment_http_verify_url or "", s.payment_http_verify_body, params, "verify"
        )
        status = PaymentStatus.SUCCEEDED
        if not self._ok(data, s.payment_http_verify_ok_path, s.payment_http_verify_ok_values):
            status = PaymentStatus.FAILED
        if status == PaymentStatus.SUCCEEDED and s.payment_http_verify_amount_path:
            reported = dig(data, s.payment_http_verify_amount_path)
            if str(reported) != str(psp_amount):
                # Amount tampering or a mismatch: never accept a different amount.
                log.error("psp_amount_mismatch", expected=psp_amount, reported=str(reported)[:30])
                status = PaymentStatus.FAILED
        tracking = dig(data, s.payment_http_tracking_path) if s.payment_http_tracking_path else None
        return PaymentVerification(
            status,
            gateway_ref,
            amount,
            currency,
            str(tracking)[:64] if tracking not in (None, "") else None,
            False,
        )

    def refund(self, *, gateway_ref: str, amount: int, currency: str) -> PaymentVerification:
        s = self._s
        if not s.payment_http_refund_url:
            raise PaymentGatewayError(
                "This gateway has no refund API configured (PAYMENT_HTTP_REFUND_URL); "
                "refund the payer by bank transfer and record it"
            )
        params = self._params(amount=self._psp_amount(amount, currency), token=gateway_ref)
        data = self._call(s.payment_http_refund_url, s.payment_http_refund_body, params, "refund")
        if not self._ok(data, s.payment_http_refund_ok_path, s.payment_http_refund_ok_values):
            raise PaymentGatewayError("Gateway rejected the refund")
        tracking = (
            dig(data, s.payment_http_refund_tracking_path)
            if s.payment_http_refund_tracking_path
            else None
        )
        return PaymentVerification(
            PaymentStatus.SUCCEEDED,
            gateway_ref,
            amount,
            currency,
            str(tracking)[:64] if tracking not in (None, "") else None,
            False,
        )
