from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.identity.schemas import MobileIn

_SLUG = r"^[a-z0-9](?:[a-z0-9-]{1,78}[a-z0-9])$"


class AgencyCreateIn(BaseModel):
    name_fa: str = Field(min_length=2, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    slug: str = Field(pattern=_SLUG)
    legal_name: str = Field(min_length=2, max_length=300)
    national_id: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    registration_number: str | None = Field(default=None, max_length=32)
    license_number: str | None = Field(default=None, max_length=64)
    province_code: str | None = Field(default=None, max_length=8)
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=5000)


class AgencyUpdateIn(BaseModel):
    """Profile fields only. Status and legal identity cannot be set by the tenant."""

    name_fa: str | None = Field(default=None, min_length=2, max_length=200)
    name_en: str | None = Field(default=None, max_length=200)
    province_code: str | None = Field(default=None, max_length=8)
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)
    website: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    # Editable only while the agency is not yet verified:
    legal_name: str | None = Field(default=None, min_length=2, max_length=300)
    national_id: str | None = Field(default=None, pattern=r"^[0-9]{11}$")
    registration_number: str | None = Field(default=None, max_length=32)
    license_number: str | None = Field(default=None, max_length=64)


LEGAL_FIELDS = {"legal_name", "national_id", "registration_number", "license_number"}


class AgencyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name_fa: str
    name_en: str | None
    slug: str
    status: str
    legal_name: str
    national_id: str | None
    registration_number: str | None
    license_number: str | None
    province_code: str | None
    city: str | None
    address: str | None
    phone: str | None
    website: str | None
    description: str | None
    verified_at: datetime | None
    status_reason: str | None
    created_at: datetime


class MembershipOut(BaseModel):
    agency_id: uuid.UUID
    agency_name_fa: str
    agency_status: str
    role_code: str
    membership_status: str


class BranchIn(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    name: str = Field(min_length=2, max_length=200)
    province_code: str | None = Field(default=None, max_length=8)
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)


class BranchUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    province_code: str | None = Field(default=None, max_length=8)
    city: str | None = Field(default=None, max_length=120)
    address: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=32)
    is_active: bool | None = None


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agency_id: uuid.UUID
    code: str
    name: str
    province_code: str | None
    city: str | None
    address: str | None
    phone: str | None
    is_headquarters: bool
    is_active: bool
    created_at: datetime


class MemberAddIn(MobileIn):
    role_code: str = Field(pattern=r"^agency_[a-z_]+$")
    branch_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=120)


class MemberUpdateIn(BaseModel):
    role_code: str | None = Field(default=None, pattern=r"^agency_[a-z_]+$")
    branch_id: uuid.UUID | None = None
    status: Literal["active", "suspended", "removed"] | None = None
    title: str | None = Field(default=None, max_length=120)


class MemberOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    mobile: str
    full_name: str | None
    role_code: str
    branch_id: uuid.UUID | None
    status: str
    title: str | None
    created_at: datetime


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    agency_id: uuid.UUID | None
    action: str
    category: str
    target_type: str | None
    target_id: str | None
    data: dict[str, Any]
    reason: str | None
    request_id: str | None
    created_at: datetime


class AgencyDecisionIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()
