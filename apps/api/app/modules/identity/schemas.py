from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.locale.mobile import InvalidMobile, normalize_ir_mobile


class MobileIn(BaseModel):
    mobile: str = Field(examples=["09121234567"])

    @field_validator("mobile")
    @classmethod
    def _norm(cls, v: str) -> str:
        try:
            return normalize_ir_mobile(v)
        except InvalidMobile as exc:
            raise ValueError(str(exc)) from exc


class OtpRequestIn(MobileIn):
    purpose: Literal["login"] = "login"


class OtpRequestOut(BaseModel):
    expires_in: int
    sms_provider_is_sandbox: bool


class OtpVerifyIn(MobileIn):
    code: str = Field(pattern=r"^[0-9۰-۹]{6}$")
    full_name: str | None = Field(default=None, max_length=200)

    @field_validator("code")
    @classmethod
    def _digits(cls, v: str) -> str:
        return v.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


class PasswordLoginIn(MobileIn):
    password: str = Field(min_length=1, max_length=256)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=200)


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int
    session_id: uuid.UUID
    mfa_verified: bool
    is_new_user: bool = False


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mobile: str
    email: str | None
    full_name: str | None
    status: str
    mobile_verified_at: datetime | None
    mfa_enabled: bool
    preferred_locale: str
    has_password: bool = False
    platform_roles: list[str] = []
    created_at: datetime


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    preferred_locale: Literal["fa", "en"] | None = None


class PasswordSetIn(BaseModel):
    current_password: str | None = Field(default=None, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    auth_method: str
    mfa_verified: bool
    user_agent: str | None
    ip_address: str | None
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime
    revoked_at: datetime | None
    is_current: bool = False

    @field_validator("ip_address", mode="before")
    @classmethod
    def _ip(cls, v: object) -> str | None:
        return str(v) if v is not None else None


class LoginEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    method: str
    success: bool
    failure_reason: str | None
    ip_address: str | None
    user_agent: str | None
    created_at: datetime

    @field_validator("ip_address", mode="before")
    @classmethod
    def _ip(cls, v: object) -> str | None:
        return str(v) if v is not None else None


class MfaSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


class TotpIn(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class GrantRoleIn(BaseModel):
    role_code: str = Field(pattern=r"^platform_[a-z_]+$")
