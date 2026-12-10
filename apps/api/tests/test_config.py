import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_production_rejects_placeholder_secrets() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            jwt_secret="replace-with-64-hex-chars-xxxxxxxxxxxxxxxxxxxxxxx",
            otp_pepper="x" * 40,
            sms_provider="console",
        )


def test_production_rejects_sandbox_sms() -> None:
    with pytest.raises(ValidationError, match="SMS"):
        Settings(
            app_env="production", jwt_secret="a" * 64, otp_pepper="b" * 64, sms_provider="console"
        )


def test_short_jwt_secret_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(jwt_secret="short")
