"""Application settings. All secrets come from the environment; nothing is hardcoded."""

from __future__ import annotations

import base64
import binascii
import json
from functools import lru_cache
from typing import Any, Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "test", "staging", "production"]
DEFAULT_SMS_BODY_TEMPLATE = (
    '{"receptor": "{mobile_local}", "sender": "{sender}", "message": "{message}"}'
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: AppEnv = "development"
    app_name: str = "TravelNet API"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_json: bool = True

    # Runtime connection uses the non-owner role so PostgreSQL RLS always applies.
    database_url: str = "postgresql+psycopg://travelnet_app:travelnet_app@localhost:5432/travelnet"
    # Migrations run as the schema owner.
    migration_database_url: str = (
        "postgresql+psycopg://travelnet_owner:travelnet_owner@localhost:5432/travelnet"
    )
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: SecretStr = Field(default=SecretStr("dev-only-change-me-0123456789abcdef"))
    jwt_issuer: str = "travelnet"
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_seconds: int = 60 * 60 * 24 * 30
    otp_pepper: SecretStr = Field(default=SecretStr("dev-only-otp-pepper-change-me"))
    otp_ttl_seconds: int = 120
    otp_max_attempts: int = 5
    otp_requests_per_window: int = 3
    otp_request_window_seconds: int = 600
    login_attempts_per_window: int = 10
    login_window_seconds: int = 900

    # ---- Bookings -------------------------------------------------------------------------
    # How long a request-mode booking holds inventory while waiting for the supplier.
    booking_hold_minutes: int = Field(default=1440, ge=15, le=10080)

    # ---- SMS (see docs/integrations/README.md) ------------------------------------------
    # console: DEVELOPMENT ONLY, logs codes. memory: tests. http: generic JSON-over-HTTP
    # adapter configured entirely by the values below (works with most Iranian SMS APIs).
    sms_provider: Literal["console", "memory", "http"] = "console"
    sms_http_url: str | None = None
    sms_http_method: Literal["POST", "GET"] = "POST"
    sms_http_api_key: SecretStr | None = None
    sms_http_auth_header: str = "Authorization"
    sms_http_auth_scheme: str = "Bearer"  # "" sends the raw key
    sms_http_sender: str | None = None
    sms_http_otp_template: str | None = None
    # JSON body; placeholders: {mobile} {mobile_local} {code} {sender} {template} {message}
    sms_http_body_template: str = DEFAULT_SMS_BODY_TEMPLATE
    sms_otp_message: str = "کد ورود تراول‌نت: {code}"
    # Plain-text sends (notifications); empty = same URL / body template as OTP.
    sms_http_text_url: str | None = None
    sms_http_text_body_template: str | None = None
    sms_http_timeout_seconds: float = 10.0

    # ---- E-mail -------------------------------------------------------------------------
    # console: DEVELOPMENT ONLY (logged). smtp: any SMTP server or relay.
    email_provider: Literal["console", "memory", "smtp"] = "console"
    email_from: str | None = None  # e.g. "TravelNet <no-reply@example.ir>"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_seconds: float = 15.0

    # ---- Notifications (SMS / e-mail; in-app is always on) -------------------------------
    notify_sms_enabled: bool = True
    notify_email_enabled: bool = True
    notify_max_attempts: int = Field(default=5, ge=1, le=20)
    # Which in-app notification kinds are also sent by SMS / e-mail (glob patterns).
    notify_outbound_kinds: str = (
        "booking.*,dispute.*,subscription.*,support.reply,support.resolved,"
        "finance.payout,partnership.*,offer.received,offer.accepted,offer.agreed"
    )
    # Optional JSON overriding message texts per event, e.g.
    # {"booking.confirmed": {"sms": "...{reference}...", "subject": "...", "email": "..."}}
    notify_templates: str | None = None

    # ---- Payments -------------------------------------------------------------------------
    # sandbox: TEST ONLY simulated gateway (refused in production). http: generic PSP adapter
    # configured by the PAYMENT_HTTP_* values below (docs/integrations/README.md). disabled:
    # online payment is off (wallet payments still work).
    payment_gateway: Literal["sandbox", "http", "disabled"] = "sandbox"
    payment_merchant_id: SecretStr | None = None
    payment_terminal_id: str | None = None
    payment_api_key: SecretStr | None = None
    payment_api_base_url: str | None = None
    # Stored on each payment; use the PSP's name, e.g. "zarinpal" or "sep".
    payment_http_name: str = Field(default="psp", pattern=r"^[a-z0-9_-]{2,32}$")
    payment_http_amount_unit: Literal["IRR", "IRT"] = "IRR"  # IRT = toman
    payment_http_body_format: Literal["json", "form"] = "json"
    payment_http_auth_header: str = ""  # e.g. Authorization; empty = key only in the body
    payment_http_auth_scheme: str = "Bearer"
    # Placeholders: {merchant_id} {terminal_id} {api_key} {amount} {order_ref}
    # {callback_url} {description} {token}
    payment_http_request_url: str | None = None
    payment_http_request_body: str = (
        '{"merchant_id": "{merchant_id}", "amount": "{amount}", "order_id": "{order_ref}", '
        '"callback_url": "{callback_url}", "description": "{description}"}'
    )
    payment_http_request_ok_path: str | None = None  # e.g. data.code
    payment_http_request_ok_values: str = "0,100"
    payment_http_token_path: str = "token"  # noqa: S105  (response field path, e.g. data.authority)
    payment_http_start_url: str | None = None  # e.g. https://psp.example/pay/{token}
    payment_http_start_method: Literal["GET", "POST"] = "GET"
    payment_http_start_fields: str = '{"token": "{token}"}'  # form fields when POST
    # Query/form fields in which the PSP returns the token to our callback URL.
    payment_http_callback_params: str = "gateway_ref,token,Authority,RefId,Token"
    payment_http_verify_url: str | None = None
    payment_http_verify_body: str = (
        '{"merchant_id": "{merchant_id}", "amount": "{amount}", "token": "{token}"}'
    )
    payment_http_verify_ok_path: str | None = None  # e.g. data.code
    payment_http_verify_ok_values: str = "0,100,101"
    payment_http_verify_amount_path: str | None = None  # optional extra amount check
    payment_http_tracking_path: str | None = None  # bank reference (RRN), e.g. data.ref_id
    payment_http_refund_url: str | None = None  # empty = PSP has no refund API
    payment_http_refund_body: str = (
        '{"merchant_id": "{merchant_id}", "token": "{token}", "amount": "{amount}"}'
    )
    payment_http_refund_ok_path: str | None = None
    payment_http_refund_ok_values: str = "0,100"
    payment_http_refund_tracking_path: str | None = None
    payment_http_timeout_seconds: float = 20.0
    payment_callback_base_url: str = "http://localhost:8000"
    # Where the payer's browser is sent after the gateway callback was verified.
    agency_app_url: str = "http://localhost:3001"
    web_app_url: str = "http://localhost:3000"

    # ---- Subscriptions (Phase 7) ----------------------------------------------------------
    # off: plan limits apply only to tenants that have a subscription. on: a tenant without
    # a live subscription cannot add members/branches/products or create bookings. Turn on
    # once plans are published.
    subscription_enforcement: bool = False
    # Days an unpaid renewal keeps the tenant entitled (past_due) before it expires.
    subscription_grace_days: int = Field(default=7, ge=0, le=60)

    # ---- Tax and e-invoicing (B-07: confirm every value with your accountant) ------------
    # VAT on TravelNet's own sales (subscriptions), in basis points: 1000 = 10%. Plan prices
    # are net; VAT is added on the invoice. 0 until configured.
    vat_rate_bps: int = Field(default=0, ge=0, le=5000)
    # disabled: no hand-off. export: paid invoices are queued and `python -m app.cli
    # export-einvoices` writes them as JSON files for the accountant / Moodian software.
    einvoice_mode: Literal["disabled", "export"] = "disabled"
    einvoice_export_dir: str = "./einvoices"
    # Seller details printed on invoices and exports (placeholders until filled in).
    seller_legal_name: str = "نام حقوقی فروشنده (تنظیم نشده)"
    seller_national_id: str | None = None  # شناسه ملی
    seller_economic_code: str | None = None  # کد اقتصادی
    seller_postal_code: str | None = None
    seller_address: str | None = None
    seller_phone: str | None = None

    # ---- Support SLA (hours): first response / resolution, per priority ------------------
    support_sla_hours: dict[str, tuple[int, int]] = {
        "urgent": (1, 8),
        "high": (4, 24),
        "normal": (8, 72),
        "low": (24, 120),
    }

    # ---- Travel providers -----------------------------------------------------------------
    # Per-supplier connections live in the provider_connections table; credentials are
    # encrypted with this key (32 random bytes, base64). `openssl rand -base64 32`
    credentials_kek: SecretStr = Field(
        default=SecretStr("ZGV2LW9ubHkta2V5LWRvLW5vdC11c2UtMzJieXRlcyE=")
    )
    credentials_kek_id: str = "k1"
    provider_timeout_seconds: float = 15.0
    allow_sandbox_providers: bool = True

    # ---- Object storage (S3-compatible) -----------------------------------------------------
    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: str = "./.storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str = "travelnet-private"
    s3_access_key: SecretStr | None = None
    s3_secret_key: SecretStr | None = None
    s3_region: str = "us-east-1"
    max_upload_bytes: int = 10 * 1024 * 1024
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
    ]
    sentry_dsn: str | None = None
    # Share of requests traced in Sentry (0 = errors only; e.g. 0.1 in production).
    sentry_traces_sample_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    metrics_enabled: bool = True

    @field_validator(
        "sms_http_url",
        "sms_http_api_key",
        "sms_http_sender",
        "sms_http_otp_template",
        "sms_http_text_url",
        "email_from",
        "smtp_host",
        "smtp_username",
        "smtp_password",
        "notify_templates",
        "seller_national_id",
        "seller_economic_code",
        "seller_postal_code",
        "seller_address",
        "seller_phone",
        "sms_http_text_body_template",
        "payment_merchant_id",
        "payment_api_key",
        "payment_api_base_url",
        "payment_terminal_id",
        "payment_http_request_url",
        "payment_http_request_ok_path",
        "payment_http_start_url",
        "payment_http_verify_url",
        "payment_http_verify_ok_path",
        "payment_http_verify_amount_path",
        "payment_http_tracking_path",
        "payment_http_refund_url",
        "payment_http_refund_ok_path",
        "payment_http_refund_tracking_path",
        "s3_endpoint_url",
        "s3_access_key",
        "s3_secret_key",
        "sentry_dsn",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, v: Any) -> Any:
        # Docker Compose passes unset variables as "", which must mean "not configured".
        return None if v == "" else v

    @field_validator("sms_http_body_template", mode="before")
    @classmethod
    def _default_template(cls, v: Any) -> Any:
        if v in (None, ""):
            return DEFAULT_SMS_BODY_TEMPLATE
        try:
            json.loads(v)
        except (TypeError, ValueError) as exc:
            raise ValueError("SMS_HTTP_BODY_TEMPLATE must be valid JSON") from exc
        return v

    @field_validator(
        "payment_http_request_body",
        "payment_http_verify_body",
        "payment_http_refund_body",
        "payment_http_start_fields",
        mode="before",
    )
    @classmethod
    def _json_object(cls, v: Any, info: ValidationInfo) -> Any:
        if v in (None, ""):
            return cls.model_fields[str(info.field_name)].default
        try:
            parsed = json.loads(v)
        except (TypeError, ValueError) as exc:
            raise ValueError("PAYMENT_HTTP_* bodies must be valid JSON") from exc
        if not isinstance(parsed, dict):
            raise ValueError("PAYMENT_HTTP_* bodies must be JSON objects")
        return v

    @field_validator("sms_http_text_body_template", "notify_templates")
    @classmethod
    def _optional_json(cls, v: str | None) -> str | None:
        if v is not None:
            try:
                json.loads(v)
            except (TypeError, ValueError) as exc:
                raise ValueError("Value must be valid JSON") from exc
        return v

    @field_validator("credentials_kek")
    @classmethod
    def _kek_is_32_bytes(cls, v: SecretStr) -> SecretStr:
        try:
            raw = base64.b64decode(v.get_secret_value(), validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError("CREDENTIALS_KEK must be base64 (openssl rand -base64 32)") from exc
        if len(raw) != 32:
            raise ValueError("CREDENTIALS_KEK must decode to exactly 32 bytes")
        return v

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.app_env == "production":
            for name, secret in (("JWT_SECRET", self.jwt_secret), ("OTP_PEPPER", self.otp_pepper)):
                value = secret.get_secret_value()
                if "dev-only" in value or value.startswith("replace-with"):
                    raise ValueError(f"{name} must be set to a real secret in production")
            if self.sms_provider != "http" or not self.sms_http_url or not self.sms_http_api_key:
                raise ValueError(
                    "A real SMS provider (SMS_PROVIDER=http + URL + key) is required in production"
                )
            if self.payment_gateway == "sandbox":
                raise ValueError("The sandbox payment gateway cannot run in production")
            if self.payment_gateway == "http":
                for url in (
                    self.payment_http_request_url,
                    self.payment_http_start_url,
                    self.payment_http_verify_url,
                ):
                    if not url or not url.startswith("https://"):
                        raise ValueError("PAYMENT_HTTP_* URLs must be set and use https")
            if "ZGV2LW9ubHkt" in self.credentials_kek.get_secret_value():
                raise ValueError("CREDENTIALS_KEK must be set in production")
            if self.allow_sandbox_providers:
                raise ValueError("ALLOW_SANDBOX_PROVIDERS must be false in production")
            if self.storage_backend != "s3":
                raise ValueError("STORAGE_BACKEND=s3 is required in production")
        if len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
