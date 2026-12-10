from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.bookings.schemas import BookingOut

# 1 billion rials (100M toman) per online payment is a sane upper bound for one transaction.
MAX_PAYMENT = 10_000_000_000


class WalletOut(BaseModel):
    account_id: uuid.UUID | None
    currency: str
    balance: int
    credit_limit: int
    available: int
    is_sandbox: bool


class TopupIn(BaseModel):
    amount: int = Field(gt=0, le=MAX_PAYMENT, description="Integer rials")


class PayIn(BaseModel):
    method: Literal["wallet", "gateway"]


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    purpose: str
    booking_id: uuid.UUID | None
    subscription_invoice_id: uuid.UUID | None = None
    amount: int
    currency: str
    gateway: str
    is_sandbox: bool
    status: str
    tracking_code: str | None
    failure_reason: str | None
    created_at: datetime
    verified_at: datetime | None


class PaymentStartOut(BaseModel):
    payment: PaymentOut
    redirect_url: str = Field(description="Send the payer's browser here (hosted gateway page)")


class PayOut(BaseModel):
    booking: BookingOut | None = None
    payment: PaymentOut | None = None
    redirect_url: str | None = None


class StatementLineOut(BaseModel):
    id: uuid.UUID
    entry_reference: str
    kind: str
    memo: str
    booking_id: uuid.UUID | None
    amount: int = Field(description="Signed effect on the balance (positive = increase)")
    currency: str
    is_sandbox: bool
    created_at: datetime


class SupplierPositionOut(BaseModel):
    currency: str
    balance: int
    not_yet_due: int
    available: int
    paid_out: int
    is_sandbox: bool


class SupplierPositionRow(SupplierPositionOut):
    supplier_id: uuid.UUID
    name_fa: str


class PayoutIn(BaseModel):
    supplier_id: uuid.UUID
    amount: int = Field(gt=0)
    bank_reference: str = Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9\-/]+$")
    paid_on: date
    note: str | None = Field(default=None, max_length=500)


class PayoutOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    supplier_id: uuid.UUID
    amount: int
    currency: str
    bank_reference: str
    paid_on: date
    note: str | None
    created_at: datetime


class SettlementIn(BaseModel):
    amount: int = Field(gt=0)
    bank_reference: str = Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9\-/]+$")
    settled_on: date


class CreditLimitIn(BaseModel):
    credit_limit: int = Field(ge=0, le=100_000_000_000)
    reason: str = Field(min_length=3, max_length=300)


class RefundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    booking_id: uuid.UUID
    payment_id: uuid.UUID | None
    method: str
    amount: int
    currency: str
    status: str
    attempts: int
    tracking_code: str | None
    last_error: str | None
    created_at: datetime
    completed_at: datetime | None


class EntryLineOut(BaseModel):
    account: str
    name_fa: str
    debit: int
    credit: int


class EntryOut(BaseModel):
    id: uuid.UUID
    reference: str
    kind: str
    memo: str
    booking_id: uuid.UUID | None
    currency: str
    is_sandbox: bool
    created_at: datetime
    lines: list[EntryLineOut]


class PlatformAccountOut(BaseModel):
    code: str
    name_fa: str
    currency: str
    balance: int


class OverviewOut(BaseModel):
    platform_accounts: list[PlatformAccountOut]
    agency_wallets_total: int
    supplier_payables_total: int
    total_debit: int
    total_credit: int
    balanced: bool
    refunds_pending: int
    refunds_processing: int
    refunds_failed: int
    is_sandbox: bool
