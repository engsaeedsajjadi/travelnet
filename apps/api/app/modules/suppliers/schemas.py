from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.identity.schemas import MobileIn

_SLUG = r"^[a-z0-9](?:[a-z0-9-]{1,78}[a-z0-9])$"
SupplierKind = Literal[
    "agency",
    "hotel",
    "airline",
    "airline_distributor",
    "rail",
    "bus",
    "tour_operator",
    "transfer",
]
ServiceTypeLit = Literal["flight", "train", "bus", "hotel", "tour", "transfer"]
BookingMode = Literal["instant", "request"]


class CapabilityIn(BaseModel):
    service_type: ServiceTypeLit
    booking_mode: BookingMode = "request"


class CapabilityOut(CapabilityIn):
    model_config = ConfigDict(from_attributes=True)


class SupplierCreateIn(BaseModel):
    kind: SupplierKind
    name_fa: str = Field(min_length=2, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    slug: str = Field(pattern=_SLUG)
    legal_name: str = Field(min_length=2, max_length=300)
    national_id: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    license_number: str | None = Field(default=None, max_length=64)
    province_code: str | None = Field(default=None, max_length=8)
    phone: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=5000)
    capabilities: list[CapabilityIn] = Field(default_factory=list, max_length=6)
    # Register an agency you own as a supplier (ownership is verified server-side).
    agency_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _unique_caps(self) -> SupplierCreateIn:
        types = [c.service_type for c in self.capabilities]
        if len(types) != len(set(types)):
            raise ValueError("Duplicate service_type in capabilities")
        return self


class SupplierUpdateIn(BaseModel):
    name_fa: str | None = Field(default=None, min_length=2, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    province_code: str | None = Field(default=None, max_length=8)
    phone: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=5000)
    operational_status: Literal["active", "paused"] | None = None
    # Editable only before verification:
    legal_name: str | None = Field(default=None, min_length=2, max_length=300)
    national_id: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    license_number: str | None = Field(default=None, max_length=64)


SUPPLIER_LEGAL_FIELDS = {"legal_name", "national_id", "license_number"}


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    name_fa: str
    name_en: str | None
    slug: str
    legal_name: str
    national_id: str | None
    license_number: str | None
    province_code: str | None
    phone: str | None
    description: str | None
    agency_id: uuid.UUID | None
    status: str
    status_reason: str | None
    operational_status: str
    rating: int | None
    verified_at: datetime | None
    created_at: datetime


class SupplierPublicOut(BaseModel):
    """What buyers may see about a supplier (no legal identifiers)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    name_fa: str
    name_en: str | None
    slug: str
    rating: int | None


class SupplierMembershipOut(BaseModel):
    supplier_id: uuid.UUID
    supplier_name_fa: str
    supplier_status: str
    role_code: str


class SupplierMemberAddIn(MobileIn):
    role_code: str = Field(pattern=r"^supplier_[a-z_]+$")


class SupplierMemberUpdateIn(BaseModel):
    role_code: str | None = Field(default=None, pattern=r"^supplier_[a-z_]+$")
    status: Literal["active", "suspended", "removed"] | None = None


class SupplierMemberOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    mobile: str
    full_name: str | None
    role_code: str
    status: str
    created_at: datetime


class SupplierDecisionIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


# ---------------------------------------------------------------- contracts


class ContractIn(BaseModel):
    reference: str = Field(pattern=r"^[A-Za-z0-9/_-]{2,64}$")
    commission_bps: int = Field(ge=0, le=10_000)
    settlement_days: int = Field(default=7, ge=0, le=365)
    valid_from: date
    valid_to: date | None = None
    terms: str | None = Field(default=None, max_length=20_000)

    @model_validator(mode="after")
    def _order(self) -> ContractIn:
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must not be before valid_from")
        return self


class ContractStatusIn(BaseModel):
    status: Literal["active", "terminated", "expired"]
    reason: str = Field(min_length=3, max_length=2000)


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    supplier_id: uuid.UUID
    reference: str
    status: str
    commission_bps: int
    settlement_days: int
    valid_from: date
    valid_to: date | None
    terms: str | None
    signed_at: datetime | None
    created_at: datetime


# ---------------------------------------------------------------- provider connections


class ProviderAdapterOut(BaseModel):
    code: str
    display_name: str
    is_sandbox: bool
    services: list[str]
    capabilities: list[str]
    required_credentials: list[str]


class ConnectionIn(BaseModel):
    provider_code: str = Field(pattern=r"^[a-z0-9_]{2,64}$")
    base_url: str | None = Field(default=None, max_length=500, pattern=r"^https://")
    credentials: dict[str, str] = Field(default_factory=dict)
    settings: dict[str, Any] = Field(default_factory=dict)
    is_sandbox: bool = False

    @field_validator("credentials")
    @classmethod
    def _limit(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) > 20 or any(len(k) > 64 or len(s) > 4096 for k, s in v.items()):
            raise ValueError("Credentials too large")
        return v


class ConnectionUpdateIn(BaseModel):
    base_url: str | None = Field(default=None, max_length=500, pattern=r"^https://")
    # Omit to keep stored credentials; send to replace them entirely.
    credentials: dict[str, str] | None = None
    settings: dict[str, Any] | None = None
    enabled: bool | None = None


class ConnectionOut(BaseModel):
    """Credentials are write-only: only the names of stored keys are returned."""

    id: uuid.UUID
    provider_code: str
    base_url: str | None
    credential_keys: list[str]
    settings: dict[str, Any]
    is_sandbox: bool
    enabled: bool
    status: str
    last_health_at: datetime | None
    last_error: str | None
    created_at: datetime
