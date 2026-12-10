"""Application settings. All secrets come from the environment; nothing is hardcoded."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "test", "staging", "production"]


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

    sms_provider: Literal["console", "memory"] = "console"
    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
    ]
    sentry_dsn: str | None = None
    metrics_enabled: bool = True

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.app_env == "production":
            for name, secret in (("JWT_SECRET", self.jwt_secret), ("OTP_PEPPER", self.otp_pepper)):
                value = secret.get_secret_value()
                if "dev-only" in value or value.startswith("replace-with"):
                    raise ValueError(f"{name} must be set to a real secret in production")
            if self.sms_provider in ("console", "memory"):
                raise ValueError("A real SMS provider must be configured in production")
        if len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT_SECRET must be at least 32 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
