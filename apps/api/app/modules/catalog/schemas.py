from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------- service-specific details


class FlightIn(BaseModel):
    service_type: Literal["flight"] = "flight"
    airline_code: str = Field(pattern=r"^[A-Z0-9]{2,3}$")
    flight_number: str = Field(pattern=r"^[A-Z0-9]{1,8}$")
    origin_iata: str = Field(pattern=r"^[A-Z]{3}$")
    destination_iata: str = Field(pattern=r"^[A-Z]{3}$")
    departure_at: datetime
    arrival_at: datetime
    cabin_class: Literal["economy", "premium_economy", "business", "first"] = "economy"
    aircraft: str | None = Field(default=None, max_length=40)
    baggage_kg: int | None = Field(default=None, ge=0, le=200)
    is_charter: bool = False

    @model_validator(mode="after")
    def _check(self) -> FlightIn:
        if self.origin_iata == self.destination_iata:
            raise ValueError("Origin and destination must differ")
        if self.arrival_at <= self.departure_at:
            raise ValueError("arrival_at must be after departure_at")
        if self.departure_at.tzinfo is None:
            raise ValueError("Datetimes must include a timezone offset")
        return self


class TrainIn(BaseModel):
    service_type: Literal["train"] = "train"
    operator_name: str = Field(min_length=2, max_length=120)
    train_number: str = Field(min_length=1, max_length=16)
    origin_city_id: uuid.UUID
    destination_city_id: uuid.UUID
    departure_at: datetime
    arrival_at: datetime
    wagon_type: str | None = Field(default=None, max_length=60)
    compartment_capacity: int | None = Field(default=None, ge=1, le=12)

    @model_validator(mode="after")
    def _check(self) -> TrainIn:
        if self.origin_city_id == self.destination_city_id:
            raise ValueError("Origin and destination must differ")
        if self.arrival_at <= self.departure_at:
            raise ValueError("arrival_at must be after departure_at")
        return self


class BusIn(BaseModel):
    service_type: Literal["bus"] = "bus"
    operator_name: str = Field(min_length=2, max_length=120)
    origin_city_id: uuid.UUID
    destination_city_id: uuid.UUID
    origin_terminal: str | None = Field(default=None, max_length=120)
    destination_terminal: str | None = Field(default=None, max_length=120)
    departure_at: datetime
    arrival_at: datetime | None = None
    bus_class: str | None = Field(default=None, max_length=40)
    seats: int | None = Field(default=None, ge=1, le=80)

    @model_validator(mode="after")
    def _check(self) -> BusIn:
        if self.origin_city_id == self.destination_city_id:
            raise ValueError("Origin and destination must differ")
        if self.arrival_at and self.arrival_at <= self.departure_at:
            raise ValueError("arrival_at must be after departure_at")
        return self


class HotelIn(BaseModel):
    service_type: Literal["hotel"] = "hotel"
    city_id: uuid.UUID
    star_rating: int | None = Field(default=None, ge=1, le=5)
    address: str | None = Field(default=None, max_length=1000)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, decimal_places=6)
    check_in_time: time | None = None
    check_out_time: time | None = None
    amenities: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=50
    )


class TourIn(BaseModel):
    service_type: Literal["tour"] = "tour"
    origin_city_id: uuid.UUID | None = None
    destination_city_id: uuid.UUID
    start_date: date
    end_date: date
    duration_nights: int = Field(ge=0, le=365)
    transport_included: bool = False
    accommodation_included: bool = False
    itinerary: str | None = Field(default=None, max_length=20_000)

    @model_validator(mode="after")
    def _check(self) -> TourIn:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class TransferIn(BaseModel):
    service_type: Literal["transfer"] = "transfer"
    city_id: uuid.UUID
    vehicle_type: str = Field(min_length=2, max_length=60)
    max_passengers: int = Field(ge=1, le=60)
    pickup_kind: Literal["airport", "station", "hotel", "address"]


Details = Annotated[
    FlightIn | TrainIn | BusIn | HotelIn | TourIn | TransferIn, Field(discriminator="service_type")
]


class CancellationRule(BaseModel):
    hours_before: int = Field(ge=0, le=24 * 365)
    penalty_bps: int = Field(ge=0, le=10_000)


def _rules_ok(rules: list[CancellationRule]) -> None:
    hours = [r.hours_before for r in rules]
    if len(hours) != len(set(hours)):
        raise ValueError("Duplicate hours_before in cancellation_rules")


# ---------------------------------------------------------------- products


class ProductCreateIn(BaseModel):
    title_fa: str = Field(min_length=2, max_length=250)
    title_en: str | None = Field(default=None, max_length=250)
    description: str | None = Field(default=None, max_length=20_000)
    visibility: Literal["public", "b2b", "private"] = "public"
    booking_mode: Literal["instant", "request"] | None = None
    currency: Literal["IRR"] = "IRR"
    valid_from: date
    valid_to: date | None = None
    refundable: bool = False
    cancellation_rules: list[CancellationRule] = Field(default_factory=list, max_length=10)
    details: Details

    @model_validator(mode="after")
    def _check(self) -> ProductCreateIn:
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("valid_to must not be before valid_from")
        _rules_ok(self.cancellation_rules)
        return self


class ProductUpdateIn(BaseModel):
    version: int = Field(ge=1, description="Version you edited (optimistic locking)")
    title_fa: str | None = Field(default=None, min_length=2, max_length=250)
    title_en: str | None = Field(default=None, max_length=250)
    description: str | None = Field(default=None, max_length=20_000)
    visibility: Literal["public", "b2b", "private"] | None = None
    booking_mode: Literal["instant", "request"] | None = None
    valid_from: date | None = None
    valid_to: date | None = None
    refundable: bool | None = None
    cancellation_rules: list[CancellationRule] | None = Field(default=None, max_length=10)
    details: Details | None = None

    @model_validator(mode="after")
    def _check(self) -> ProductUpdateIn:
        if self.cancellation_rules:
            _rules_ok(self.cancellation_rules)
        return self


class ModerationIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class SupplierBrief(BaseModel):
    id: uuid.UUID
    name_fa: str
    slug: str
    rating: int | None


class ProductOut(BaseModel):
    id: uuid.UUID
    supplier: SupplierBrief
    service_type: str
    title_fa: str
    title_en: str | None
    description: str | None
    status: str
    visibility: str
    booking_mode: str
    currency: str
    valid_from: date
    valid_to: date | None
    refundable: bool
    cancellation_rules: list[dict[str, Any]]
    moderation_note: str | None
    published_at: datetime | None
    version: int
    details: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------- inventory


class InventoryIn(BaseModel):
    unit_code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    unit_name: str = Field(min_length=1, max_length=120)
    service_date: date | None = None
    total_units: int = Field(ge=0, le=100_000)


class InventoryUpdateIn(BaseModel):
    version: int = Field(ge=1)
    total_units: int = Field(ge=0, le=100_000)
    reason: str | None = Field(default=None, max_length=300)


class InventoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    unit_code: str
    unit_name: str
    service_date: date | None
    total_units: int
    held_units: int
    sold_units: int
    available_units: int
    version: int


class InventoryHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_type: str
    delta_total: int
    delta_held: int
    delta_sold: int
    total_after: int
    actor_user_id: uuid.UUID | None
    reason: str | None
    created_at: datetime


# ---------------------------------------------------------------- pricing


class PricingRuleIn(BaseModel):
    unit_code: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")
    passenger_type: Literal["adult", "child", "infant", "unit"]
    channel: Literal["all", "b2c", "b2b"] = "all"
    amount: int = Field(ge=0, le=10**15, description="Integer minor units (IRR)")
    currency: Literal["IRR"] = "IRR"
    valid_from: date
    valid_to: date
    priority: int = Field(default=0, ge=-1000, le=1000)
    is_active: bool = True

    @model_validator(mode="after")
    def _check(self) -> PricingRuleIn:
        if self.valid_to < self.valid_from:
            raise ValueError("valid_to must not be before valid_from")
        return self


class PricingRuleOut(PricingRuleIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    created_at: datetime


class QuoteLine(BaseModel):
    passenger_type: str
    quantity: int
    unit_amount: int
    amount: int
    rule_id: uuid.UUID


class QuoteOut(BaseModel):
    product_id: uuid.UUID
    service_date: date
    unit_code: str | None
    channel: str
    currency: str
    lines: list[QuoteLine]
    total: int
    is_final: bool = Field(
        default=False,
        description="Always false: catalogue prices are indicative until revalidated at booking",
    )


# ---------------------------------------------------------------- reference


class ProvinceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name_fa: str
    name_en: str


class CityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    province_code: str
    name_fa: str
    name_en: str
    is_capital: bool
    iata_code: str | None
