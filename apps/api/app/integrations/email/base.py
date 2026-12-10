"""E-mail boundary. Development default writes messages to the log; production uses any
SMTP server (your own, or a transactional e-mail service's SMTP relay)."""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Protocol

import structlog

from app.core.config import get_settings


class EmailDeliveryError(Exception):
    pass


class EmailProvider(Protocol):
    name: str
    is_sandbox: bool

    def send(self, to: str, subject: str, text: str) -> None: ...


class ConsoleEmailProvider:
    """DEVELOPMENT ONLY. Logs the message instead of sending it."""

    name = "console"
    is_sandbox = True

    def send(self, to: str, subject: str, text: str) -> None:
        structlog.get_logger("email.console").info(
            "SANDBOX_EMAIL_NOT_SENT", to=to, subject=subject, text=text
        )


@dataclass
class InMemoryEmailProvider:
    """TEST ONLY."""

    name: str = "memory"
    is_sandbox: bool = True
    outbox: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, to: str, subject: str, text: str) -> None:
        self.outbox.append((to, subject, text))


class SmtpEmailProvider:
    name = "smtp"
    is_sandbox = False

    def __init__(self) -> None:
        s = get_settings()
        if not s.smtp_host or not s.email_from:
            raise RuntimeError("SMTP_HOST and EMAIL_FROM are required for EMAIL_PROVIDER=smtp")
        self._s = s

    def build(self, to: str, subject: str, text: str) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = self._s.email_from or ""
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        return msg

    def send(self, to: str, subject: str, text: str) -> None:
        s = self._s
        msg = self.build(to, subject, text)
        ctx = ssl.create_default_context()
        try:
            if s.smtp_security == "ssl":
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    s.smtp_host or "", s.smtp_port, timeout=s.smtp_timeout_seconds, context=ctx
                )
            else:
                server = smtplib.SMTP(
                    s.smtp_host or "", s.smtp_port, timeout=s.smtp_timeout_seconds
                )
            with server:
                if s.smtp_security == "starttls":
                    server.starttls(context=ctx)
                if s.smtp_username and s.smtp_password:
                    server.login(s.smtp_username, s.smtp_password.get_secret_value())
                server.send_message(msg)
        except (OSError, smtplib.SMTPException) as exc:
            raise EmailDeliveryError(f"SMTP delivery failed: {type(exc).__name__}") from exc


_provider: EmailProvider | None = None


def get_email_provider() -> EmailProvider:
    global _provider  # noqa: PLW0603
    if _provider is None:
        kind = get_settings().email_provider
        if kind == "memory":
            _provider = InMemoryEmailProvider()
        elif kind == "smtp":
            _provider = SmtpEmailProvider()
        else:
            _provider = ConsoleEmailProvider()
    return _provider


def set_email_provider(provider: EmailProvider | None) -> None:
    global _provider  # noqa: PLW0603
    _provider = provider
