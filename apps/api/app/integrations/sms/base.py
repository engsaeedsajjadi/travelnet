"""SMS provider boundary. No real provider is bundled (see docs/BLOCKERS.md B-02)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx
import structlog

from app.core.config import get_settings
from app.integrations.templating import fill as _fill


class SmsProvider(Protocol):
    name: str
    is_sandbox: bool

    def send_otp(self, mobile: str, code: str) -> None: ...

    def send_text(self, mobile: str, text: str) -> None: ...


class ConsoleSmsProvider:
    """DEVELOPMENT ONLY. Writes the OTP to the server log instead of sending an SMS."""

    name = "console"
    is_sandbox = True

    def send_otp(self, mobile: str, code: str) -> None:
        structlog.get_logger("sms.console").warning(
            "SANDBOX_SMS_NOT_SENT", mobile=mobile, dev_otp_code_for_local_testing=code
        )

    def send_text(self, mobile: str, text: str) -> None:
        structlog.get_logger("sms.console").info("SANDBOX_SMS_NOT_SENT", mobile=mobile, text=text)


@dataclass
class InMemorySmsProvider:
    """TEST ONLY. Keeps messages in memory so tests can read the code."""

    name: str = "memory"
    is_sandbox: bool = True
    outbox: list[tuple[str, str]] = field(default_factory=list)
    texts: list[tuple[str, str]] = field(default_factory=list)

    def send_otp(self, mobile: str, code: str) -> None:
        self.outbox.append((mobile, code))

    def send_text(self, mobile: str, text: str) -> None:
        self.texts.append((mobile, text))

    def last_code_for(self, mobile: str) -> str:
        for m, c in reversed(self.outbox):
            if m == mobile:
                return c
        raise LookupError(mobile)


class SmsDeliveryError(Exception):
    pass


class HttpSmsProvider:
    """Generic, configuration-driven SMS adapter (SMS_PROVIDER=http).

    Works with any provider that accepts a JSON (POST) or query-string (GET) request with an
    API key header. It is NOT verified against a specific provider until a real account is
    configured and `python -m app.cli sms-test --mobile ...` succeeds.
    """

    name = "http"
    is_sandbox = False

    def __init__(self, client: httpx.Client | None = None) -> None:
        s = get_settings()
        if not s.sms_http_url or not s.sms_http_api_key:
            raise RuntimeError(
                "SMS_HTTP_URL and SMS_HTTP_API_KEY are required for SMS_PROVIDER=http"
            )
        self._s = s
        self._client = client or httpx.Client(timeout=s.sms_http_timeout_seconds)
        self._template = json.loads(s.sms_http_body_template)

    def _request(self, url: str, template: Any, params: dict[str, str]) -> httpx.Request:
        s = self._s
        body = _fill(template, params)
        key = s.sms_http_api_key.get_secret_value() if s.sms_http_api_key else ""
        headers = {s.sms_http_auth_header: f"{s.sms_http_auth_scheme} {key}".strip()}
        if s.sms_http_method == "GET":
            return self._client.build_request("GET", url, params=body, headers=headers)
        return self._client.build_request("POST", url, json=body, headers=headers)

    def _params(self, mobile: str, code: str, message: str) -> dict[str, str]:
        s = self._s
        return {
            "mobile": mobile,
            "mobile_local": "0" + mobile.removeprefix("+98"),
            "code": code,
            "sender": s.sms_http_sender or "",
            "template": s.sms_http_otp_template or "",
            "message": message,
        }

    def build_request(self, mobile: str, code: str) -> httpx.Request:
        message = self._s.sms_otp_message.replace("{code}", code)
        return self._request(
            self._s.sms_http_url or "", self._template, self._params(mobile, code, message)
        )

    def build_text_request(self, mobile: str, text: str) -> httpx.Request:
        """Plain message (notifications). Uses SMS_HTTP_TEXT_URL / SMS_HTTP_TEXT_BODY_TEMPLATE
        when the provider's plain-send endpoint differs from its OTP endpoint."""
        s = self._s
        template = (
            json.loads(s.sms_http_text_body_template)
            if s.sms_http_text_body_template
            else self._template
        )
        return self._request(
            s.sms_http_text_url or s.sms_http_url or "", template, self._params(mobile, "", text)
        )

    def _send(self, req: httpx.Request) -> None:
        try:
            resp = self._client.send(req)
        except httpx.HTTPError as exc:
            raise SmsDeliveryError(f"SMS provider unreachable: {type(exc).__name__}") from exc
        if resp.status_code >= 300:
            structlog.get_logger("sms.http").error("sms_failed", status=resp.status_code)
            raise SmsDeliveryError(f"SMS provider returned HTTP {resp.status_code}")

    def send_otp(self, mobile: str, code: str) -> None:
        self._send(self.build_request(mobile, code))

    def send_text(self, mobile: str, text: str) -> None:
        self._send(self.build_text_request(mobile, text))


_provider: SmsProvider | None = None


def get_sms_provider() -> SmsProvider:
    global _provider  # noqa: PLW0603
    if _provider is None:
        kind = get_settings().sms_provider
        if kind == "memory":
            _provider = InMemorySmsProvider()
        elif kind == "http":
            _provider = HttpSmsProvider()
        else:
            _provider = ConsoleSmsProvider()
    return _provider


def set_sms_provider(provider: SmsProvider | None) -> None:
    global _provider  # noqa: PLW0603
    _provider = provider
