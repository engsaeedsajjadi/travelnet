"""SMS provider boundary. No real provider is bundled (see docs/BLOCKERS.md B-02)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import structlog

from app.core.config import get_settings


class SmsProvider(Protocol):
    name: str
    is_sandbox: bool

    def send_otp(self, mobile: str, code: str) -> None: ...


class ConsoleSmsProvider:
    """DEVELOPMENT ONLY. Writes the OTP to the server log instead of sending an SMS."""

    name = "console"
    is_sandbox = True

    def send_otp(self, mobile: str, code: str) -> None:
        structlog.get_logger("sms.console").warning(
            "SANDBOX_SMS_NOT_SENT", mobile=mobile, dev_otp_code_for_local_testing=code
        )


@dataclass
class InMemorySmsProvider:
    """TEST ONLY. Keeps messages in memory so tests can read the code."""

    name: str = "memory"
    is_sandbox: bool = True
    outbox: list[tuple[str, str]] = field(default_factory=list)

    def send_otp(self, mobile: str, code: str) -> None:
        self.outbox.append((mobile, code))

    def last_code_for(self, mobile: str) -> str:
        for m, c in reversed(self.outbox):
            if m == mobile:
                return c
        raise LookupError(mobile)


_provider: SmsProvider | None = None


def get_sms_provider() -> SmsProvider:
    global _provider  # noqa: PLW0603
    if _provider is None:
        kind = get_settings().sms_provider
        _provider = InMemorySmsProvider() if kind == "memory" else ConsoleSmsProvider()
    return _provider


def set_sms_provider(provider: SmsProvider | None) -> None:
    global _provider  # noqa: PLW0603
    _provider = provider
