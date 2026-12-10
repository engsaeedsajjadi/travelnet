from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ServiceType = Literal["flight", "train", "bus", "hotel", "tour", "transfer"]
MAX_AMOUNT = 10**15  # rials; far above any real trip, keeps BIGINT arithmetic safe


class PartyBrief(BaseModel):
    """Public identity of the other party (no legal identifiers)."""

    id: uuid.UUID
    name_fa: str
    name_en: str | None = None


# ---------------------------------------------------------------- directory


class SupplierDirectoryOut(BaseModel):
    id: uuid.UUID
    kind: str
    name_fa: str
    name_en: str | None
    slug: str
    province_code: str | None
    rating: int | None
    service_types: list[str]
    partnership_id: uuid.UUID | None
    partnership_status: str | None


class AgencyDirectoryOut(BaseModel):
    id: uuid.UUID
    name_fa: str
    name_en: str | None
    province_code: str | None
    city: str | None
    partnership_id: uuid.UUID | None
    partnership_status: str | None


# ---------------------------------------------------------------- partnerships


class AgencyPartnershipRequestIn(BaseModel):
    supplier_id: uuid.UUID
    message: str | None = Field(default=None, max_length=1000)


class SupplierPartnershipInviteIn(BaseModel):
    agency_id: uuid.UUID
    commission_bps: int = Field(ge=0, le=5000)
    message: str | None = Field(default=None, max_length=1000)


class PartnershipTermsIn(BaseModel):
    commission_bps: int = Field(ge=0, le=5000)
    version: int


class PartnershipActionIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
    # When a supplier accepts an agency's request it sets the commission at the same time.
    commission_bps: int | None = Field(default=None, ge=0, le=5000)


class PartnershipOut(BaseModel):
    id: uuid.UUID
    agency: PartyBrief
    supplier: PartyBrief
    status: str
    initiated_by: str
    commission_bps: int
    message: str | None
    status_reason: str | None
    activated_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- RFQs


class RfqIn(BaseModel):
    service_type: ServiceType
    title: str = Field(min_length=3, max_length=200)
    details: str | None = Field(default=None, max_length=4000)
    origin_city_id: uuid.UUID | None = None
    destination_city_id: uuid.UUID | None = None
    start_date: date
    end_date: date | None = None
    adults: int = Field(default=0, ge=0, le=500)
    children: int = Field(default=0, ge=0, le=500)
    infants: int = Field(default=0, ge=0, le=500)
    units: int = Field(default=0, ge=0, le=500)
    budget_amount: int | None = Field(default=None, gt=0, le=MAX_AMOUNT)
    currency: str = Field(default="IRR", pattern=r"^[A-Z]{3}$")
    audience: Literal["all", "partners", "supplier"] = "all"
    target_supplier_id: uuid.UUID | None = None
    expires_at: datetime

    @model_validator(mode="after")
    def _check(self) -> RfqIn:
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        if self.adults + self.children + self.infants + self.units == 0:
            raise ValueError("At least one passenger or unit is required")
        if (self.audience == "supplier") != (self.target_supplier_id is not None):
            raise ValueError("target_supplier_id is required exactly when audience is 'supplier'")
        if self.expires_at.tzinfo is None:
            raise ValueError("expires_at must include a timezone offset")
        if self.origin_city_id and self.origin_city_id == self.destination_city_id:
            raise ValueError("Origin and destination must differ")
        return self


class RfqOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    agency: PartyBrief
    service_type: str
    title: str
    details: str | None
    origin_city_id: uuid.UUID | None
    destination_city_id: uuid.UUID | None
    start_date: date
    end_date: date | None
    adults: int
    children: int
    infants: int
    units: int
    budget_amount: int | None
    currency: str
    audience: str
    target_supplier_id: uuid.UUID | None
    expires_at: datetime
    status: str
    accepting_offers: bool
    awarded_offer_id: uuid.UUID | None
    offer_count: int
    created_at: datetime


# ---------------------------------------------------------------- offers


class OfferIn(BaseModel):
    amount: int = Field(gt=0, le=MAX_AMOUNT)
    valid_until: datetime
    product_id: uuid.UUID | None = None
    message: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _tz(self) -> OfferIn:
        if self.valid_until.tzinfo is None:
            raise ValueError("valid_until must include a timezone offset")
        return self


class CounterIn(BaseModel):
    amount: int = Field(gt=0, le=MAX_AMOUNT)
    valid_until: datetime
    message: str | None = Field(default=None, max_length=1000)
    # Optimistic check: the round the caller is responding to.
    round: int = Field(ge=1)

    @model_validator(mode="after")
    def _tz(self) -> CounterIn:
        if self.valid_until.tzinfo is None:
            raise ValueError("valid_until must include a timezone offset")
        return self


class AgreeIn(BaseModel):
    valid_until: datetime
    message: str | None = Field(default=None, max_length=1000)
    round: int = Field(ge=1)

    @model_validator(mode="after")
    def _tz(self) -> AgreeIn:
        if self.valid_until.tzinfo is None:
            raise ValueError("valid_until must include a timezone offset")
        return self


class OfferDecisionIn(BaseModel):
    round: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=300)


class RevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    round: int
    action: str
    author_side: str
    amount: int
    valid_until: datetime
    message: str | None
    created_at: datetime


class OfferOut(BaseModel):
    id: uuid.UUID
    rfq_id: uuid.UUID
    rfq_reference: str
    supplier: PartyBrief
    product_id: uuid.UUID | None
    status: str
    current_amount: int
    currency: str
    valid_until: datetime
    rounds: int
    accepted_at: datetime | None
    closed_reason: str | None
    created_at: datetime
    revisions: list[RevisionOut]


class RfqDetailOut(RfqOut):
    offers: list[OfferOut]


class PriceLockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agency_id: uuid.UUID
    supplier_id: uuid.UUID
    rfq_id: uuid.UUID
    offer_id: uuid.UUID
    product_id: uuid.UUID | None
    service_type: str
    amount: int
    currency: str
    terms: dict[str, object]
    expires_at: datetime
    status: str
    created_at: datetime


class AcceptOut(BaseModel):
    offer: OfferOut
    price_lock: PriceLockOut


# ---------------------------------------------------------------- notifications


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    title: str
    body: str | None
    link: str | None
    data: dict[str, object]
    read_at: datetime | None
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    unread: int
    page: int
    page_size: int


class SupplierRfqOut(RfqOut):
    my_offer: OfferOut | None
