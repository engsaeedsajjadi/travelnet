"""Application settings. All secrets come from the environment; nothing is hardcoded."""

from __future__ import annotations

import base64
import binascii
import json
from functools import lru_cache
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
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
    sms_http_timeout_seconds: float = 10.0

    # ---- Payments -------------------------------------------------------------------------
    # sandbox: TEST ONLY simulated gateway (refused in production). A real PSP needs its own
    # adapter class (protocols differ per PSP); its credentials go in the PAYMENT_* values.
    payment_gateway: Literal["sandbox", "disabled"] = "sandbox"
    payment_merchant_id: SecretStr | None = None
    payment_api_key: SecretStr | None = None
    payment_api_base_url: str | None = None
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
    metrics_enabled: bool = True

    @field_validator(
        "sms_http_url",
        "sms_http_api_key",
        "sms_http_sender",
        "sms_http_otp_template",
        "payment_merchant_id",
        "payment_api_key",
        "payment_api_base_url",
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
