from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.marketplace.schemas import PartyBrief

_PASSPORT = re.compile(r"^[A-Z0-9]{6,9}$")


def valid_iran_national_id(code: str) -> bool:
    """Iranian کد ملی: 10 digits with a mod-11 check digit; repeated digits are invalid."""
    if not re.fullmatch(r"\d{10}", code) or len(set(code)) == 1:
        return False
    check = int(code[9])
    total = sum(int(code[i]) * (10 - i) for i in range(9)) % 11
    return check == total if total < 2 else check == 11 - total


def _latin_digits(v: str) -> str:
    return v.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


class PassengerIn(BaseModel):
    pax_type: Literal["adult", "child", "infant"]
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    first_name_en: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z' -]+$")
    last_name_en: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z' -]+$")
    gender: Literal["male", "female"] | None = None
    birth_date: date | None = None
    nationality: str = Field(default="IR", pattern=r"^[A-Z]{2}$")
    document_type: Literal["national_id", "passport"]
    document_number: str = Field(min_length=6, max_length=20)
    document_expiry: date | None = None

    @field_validator("document_number")
    @classmethod
    def _norm(cls, v: str) -> str:
        return _latin_digits(v).strip().upper()

    @model_validator(mode="after")
    def _check(self) -> PassengerIn:
        if self.document_type == "national_id" and not valid_iran_national_id(self.document_number):
            raise ValueError("Invalid Iranian national ID")
        if self.document_type == "passport" and not _PASSPORT.fullmatch(self.document_number):
            raise ValueError("Invalid passport number")
        if self.pax_type != "adult" and self.birth_date is None:
            raise ValueError("birth_date is required for children and infants")
        return self


class ItemIn(BaseModel):
    product_id: uuid.UUID
    service_date: date
    unit_code: str | None = Field(default=None, max_length=32)
    units: int = Field(default=0, ge=0, le=50)


class BookingCreateIn(BaseModel):
    """Either catalogue ``items`` or a marketplace ``price_lock_id`` (B2B only)."""

    items: list[ItemIn] = Field(default_factory=list, max_length=10)
    price_lock_id: uuid.UUID | None = None
    adults: int = Field(ge=1, le=50)
    children: int = Field(default=0, ge=0, le=50)
    infants: int = Field(default=0, ge=0, le=50)
    passengers: list[PassengerIn] = Field(min_length=1, max_length=150)
    contact_name: str | None = Field(default=None, min_length=2, max_length=120)
    contact_mobile: str | None = Field(default=None, max_length=16)
    notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _check(self) -> BookingCreateIn:
        if bool(self.items) == (self.price_lock_id is not None):
            raise ValueError("Provide either items or price_lock_id")
        counts = {"adult": 0, "child": 0, "infant": 0}
        for p in self.passengers:
            counts[p.pax_type] += 1
        if (counts["adult"], counts["child"], counts["infant"]) != (
            self.adults,
            self.children,
            self.infants,
        ):
            raise ValueError("Passengers must match adults / children / infants")
        if self.infants > self.adults:
            raise ValueError("Each infant needs an accompanying adult")
        docs = [(p.document_type, p.document_number) for p in self.passengers]
        if len(set(docs)) != len(docs):
            raise ValueError("Two passengers share the same document")
        return self


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class CancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
    version: int | None = Field(default=None, ge=1)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class ConfirmIn(BaseModel):
    supplier_reference: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=500)


class BookingItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID | None
    service_type: str
    title: str
    service_date: date
    unit_code: str | None
    units: int
    held_units: int
    price_lines: list[dict[str, object]]
    cancellation_rules: list[dict[str, object]]
    refundable: bool
    amount: int


class PassengerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    pax_type: str
    first_name: str
    last_name: str
    first_name_en: str | None
    last_name_en: str | None
    gender: str | None
    birth_date: date | None
    nationality: str
    document_type: str
    document_last4: str
    document_expiry: date | None


class PassengerDocumentOut(BaseModel):
    passenger_id: uuid.UUID
    document_type: str
    document_number: str


class BookingEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_status: str | None
    to_status: str
    actor_side: str
    note: str | None
    data: dict[str, object]
    created_at: datetime


class BookingOut(BaseModel):
    id: uuid.UUID
    reference: str
    channel: str
    agency: PartyBrief | None
    supplier: PartyBrief
    price_lock_id: uuid.UUID | None
    status: str
    confirmation_source: str | None
    payment_status: str
    payment_method: str | None
    paid_amount: int
    refunded_amount: int
    agency_commission: int | None
    currency: str
    total_amount: int
    adults: int
    children: int
    infants: int
    contact_name: str
    contact_mobile: str
    notes: str | None
    hold_expires_at: datetime | None
    confirmed_at: datetime | None
    closed_at: datetime | None
    supplier_reference: str | None
    status_reason: str | None
    cancellation_penalty: int | None
    refund_due: int | None
    version: int
    created_at: datetime
    items: list[BookingItemOut]
    passengers: list[PassengerOut]
    events: list[BookingEventOut]


class BookingSummaryOut(BaseModel):
    id: uuid.UUID
    reference: str
    channel: str
    agency: PartyBrief | None
    supplier: PartyBrief
    status: str
    payment_status: str
    currency: str
    total_amount: int
    passengers: int
    first_service_date: date | None
    title: str | None
    contact_name: str
    hold_expires_at: datetime | None
    created_at: datetime


class AvailabilityOut(BaseModel):
    unit_code: str
    unit_name: str
    available_units: int


class CancellationQuoteOut(BaseModel):
    booking_id: uuid.UUID
    status: str
    penalty: int
    refund_due: int
    currency: str
    is_final: bool = False
