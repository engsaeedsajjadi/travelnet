from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.locale.mobile import InvalidMobile, normalize_ir_mobile
from app.modules.bookings.schemas import _latin_digits, valid_iran_national_id

Kind = Literal["person", "company"]
Status = Literal["lead", "active", "inactive"]
Source = Literal["walk_in", "phone", "web", "referral", "social", "other"]


def _mobile(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    try:
        return normalize_ir_mobile(v)
    except InvalidMobile as exc:
        raise ValueError("Invalid Iranian mobile number") from exc


def _tags(v: list[str] | None) -> list[str] | None:
    if v is None:
        return None
    out = sorted({t.strip()[:40] for t in v if t.strip()})
    if len(out) > 20:
        raise ValueError("At most 20 tags")
    return out


class CustomerIn(BaseModel):
    kind: Kind = "person"
    name: str = Field(min_length=2, max_length=160)
    mobile: str | None = None
    email: EmailStr | None = None
    national_id: str | None = Field(default=None, description="Stored encrypted; shown masked")
    city: str | None = Field(default=None, max_length=80)
    tags: list[str] = Field(default_factory=list)
    source: Source = "other"
    status: Status = "lead"
    assigned_to: uuid.UUID | None = None

    @field_validator("mobile")
    @classmethod
    def _m(cls, v: str | None) -> str | None:
        return _mobile(v)

    @field_validator("tags")
    @classmethod
    def _t(cls, v: list[str] | None) -> list[str] | None:
        return _tags(v)

    @field_validator("national_id")
    @classmethod
    def _nid(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = _latin_digits(v).strip()
        if not valid_iran_national_id(v):
            raise ValueError("Invalid Iranian national ID")
        return v


class CustomerUpdateIn(BaseModel):
    version: int
    kind: Kind | None = None
    name: str | None = Field(default=None, min_length=2, max_length=160)
    mobile: str | None = None
    email: EmailStr | None = None
    city: str | None = Field(default=None, max_length=80)
    tags: list[str] | None = None
    source: Source | None = None
    status: Status | None = None
    assigned_to: uuid.UUID | None = None

    @field_validator("mobile")
    @classmethod
    def _m(cls, v: str | None) -> str | None:
        return _mobile(v)

    @field_validator("tags")
    @classmethod
    def _t(cls, v: list[str] | None) -> list[str] | None:
        return _tags(v)


class AssigneeOut(BaseModel):
    id: uuid.UUID
    full_name: str | None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    name: str
    mobile: str | None
    email: str | None
    national_id_last4: str | None
    city: str | None
    tags: list[str]
    source: str
    status: str
    assigned_to: uuid.UUID | None
    assignee: AssigneeOut | None = None
    version: int
    created_at: datetime
    updated_at: datetime


class ContactIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    role_title: str | None = Field(default=None, max_length=80)
    mobile: str | None = None
    email: EmailStr | None = None

    @field_validator("mobile")
    @classmethod
    def _m(cls, v: str | None) -> str | None:
        return _mobile(v)


class ContactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    role_title: str | None
    mobile: str | None
    email: str | None
    created_at: datetime


class ActivityIn(BaseModel):
    kind: Literal["note", "call", "meeting", "task"]
    body: str = Field(min_length=1, max_length=4000)
    due_at: datetime | None = None


class ActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    kind: str
    body: str
    due_at: datetime | None
    done_at: datetime | None
    author_id: uuid.UUID | None
    created_at: datetime


class CustomerDetailOut(CustomerOut):
    contacts: list[ContactOut]
    activities: list[ActivityOut]
    bookings_count: int


class NationalIdOut(BaseModel):
    national_id: str


class TaskOut(ActivityOut):
    customer_name: str
