from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LimitValue = int | None


class PlanIn(BaseModel):
    code: str = Field(pattern=r"^[a-z0-9_-]{2,40}$")
    audience: Literal["agency", "supplier"]
    name_fa: str = Field(min_length=2, max_length=120)
    description_fa: str | None = Field(default=None, max_length=2000)
    price_amount: int = Field(ge=0, le=100_000_000_000, description="Integer rials per period")
    currency: Literal["IRR"] = "IRR"
    period_months: Literal[1, 3, 6, 12]
    trial_days: int = Field(default=0, ge=0, le=90)
    limits: dict[str, LimitValue] = Field(
        default_factory=dict,
        description="agency: members, branches, monthly_bookings; supplier: members, products. "
        "Missing or null = unlimited.",
    )
    sort_order: int = Field(default=0, ge=0, le=1000)


class PlanUpdateIn(BaseModel):
    version: int
    name_fa: str | None = Field(default=None, min_length=2, max_length=120)
    description_fa: str | None = Field(default=None, max_length=2000)
    price_amount: int | None = Field(default=None, ge=0, le=100_000_000_000)
    period_months: Literal[1, 3, 6, 12] | None = None
    trial_days: int | None = Field(default=None, ge=0, le=90)
    limits: dict[str, LimitValue] | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class PlanStatusIn(BaseModel):
    status: Literal["active", "archived"]


class PlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    audience: str
    name_fa: str
    description_fa: str | None
    price_amount: int
    currency: str
    period_months: int
    trial_days: int
    limits: dict[str, int]
    status: str
    sort_order: int
    version: int


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    plan_id: uuid.UUID
    status: str
    trial_ends_at: datetime | None
    current_period_start: datetime
    current_period_end: datetime
    cancel_at_period_end: bool
    ended_at: datetime | None
    created_at: datetime


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    number: str
    subscription_id: uuid.UUID
    agency_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    plan_code: str
    plan_name_fa: str
    period_start: datetime
    period_end: datetime
    amount: int
    tax_rate_bps: int
    tax_amount: int
    total: int
    currency: str
    status: str
    einvoice_status: str
    issued_at: datetime
    due_at: datetime
    paid_at: datetime | None
    payment_method: str | None


class UsageOut(BaseModel):
    key: str
    label_fa: str
    used: int
    limit: int | None


class SubscriptionSummaryOut(BaseModel):
    subscription: SubscriptionOut | None
    plan: PlanOut | None
    entitled: bool
    enforcement: bool
    usage: list[UsageOut]
    open_invoices: list[InvoiceOut]


class SubscribeIn(BaseModel):
    plan_id: uuid.UUID


class InvoicePayIn(BaseModel):
    method: Literal["wallet", "gateway"]


class InvoicePayOut(BaseModel):
    invoice: InvoiceOut
    redirect_url: str | None = None


class AdminSubscriptionRow(SubscriptionOut):
    agency_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    tenant_name_fa: str
    plan_code: str
    plan_name_fa: str
