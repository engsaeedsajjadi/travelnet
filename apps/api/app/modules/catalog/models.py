"""Unified catalog: a common product header + one service-specific detail table each.

Detail tables reference (product_id, service_type) so a hotel_details row can only attach
to a product whose service_type is 'hotel' (enforced by a composite foreign key).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

PRODUCT_STATUSES = ("draft", "pending_review", "published", "rejected", "suspended", "archived")


class TravelProduct(UUIDPk, Timestamps, Base):
    __tablename__ = "travel_products"
    __table_args__ = (
        UniqueConstraint("id", "service_type", name="uq_travel_products_id_service"),
        CheckConstraint(
            "service_type IN ('flight','train','bus','hotel','tour','transfer')",
            name="service_valid",
        ),
        CheckConstraint(f"status IN {PRODUCT_STATUSES}", name="status_valid"),
        CheckConstraint("visibility IN ('public','b2b','private')", name="visibility_valid"),
        CheckConstraint("booking_mode IN ('instant','request')", name="mode_valid"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="validity_order"),
        Index("ix_travel_products_catalog", "status", "visibility", "service_type"),
        Index("ix_travel_products_supplier", "supplier_id", "status"),
        # Public catalogue newest-first (Phase 10 query review).
        Index(
            "ix_travel_products_public_recent",
            "created_at",
            postgresql_where=text("status = 'published' AND visibility = 'public'"),
        ),
        # Substring search on normalised Persian text (LIKE '%q%') via pg_trgm.
        Index(
            "ix_travel_products_search_trgm",
            "search_text",
            postgresql_using="gin",
            postgresql_ops={"search_text": "gin_trgm_ops"},
        ),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    title_fa: Mapped[str] = mapped_column(String(250), nullable=False)
    title_en: Mapped[str | None] = mapped_column(String(250))
    description: Mapped[str | None] = mapped_column(Text)
    search_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="draft")
    visibility: Mapped[str] = mapped_column(String(16), nullable=False, server_default="public")
    booking_mode: Mapped[str] = mapped_column(String(16), nullable=False, server_default="request")
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="IRR")
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    refundable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # [{"hours_before": 48, "penalty_bps": 1000}, ...] validated by the API schema.
    cancellation_rules: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    moderation_note: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


def _detail_fk(kind: str) -> tuple[Any, ...]:
    return (
        ForeignKeyConstraint(
            ["product_id", "service_type"],
            ["travel_products.id", "travel_products.service_type"],
            ondelete="CASCADE",
        ),
        CheckConstraint(f"service_type = '{kind}'", name="service_fixed"),
    )


class _Detail:
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)


class FlightDetails(_Detail, Base):
    __tablename__ = "flight_details"
    __table_args__ = (
        *_detail_fk("flight"),
        CheckConstraint("arrival_at > departure_at", name="times_order"),
        CheckConstraint(
            "cabin_class IN ('economy','premium_economy','business','first')", name="cabin_valid"
        ),
        CheckConstraint("origin_iata <> destination_iata", name="route_distinct"),
        Index("ix_flight_route", "origin_iata", "destination_iata", "departure_at"),
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="flight")
    airline_code: Mapped[str] = mapped_column(String(3), nullable=False)
    flight_number: Mapped[str] = mapped_column(String(8), nullable=False)
    origin_iata: Mapped[str] = mapped_column(String(3), nullable=False)
    destination_iata: Mapped[str] = mapped_column(String(3), nullable=False)
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cabin_class: Mapped[str] = mapped_column(String(20), nullable=False)
    aircraft: Mapped[str | None] = mapped_column(String(40))
    baggage_kg: Mapped[int | None] = mapped_column(Integer)
    is_charter: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class TrainDetails(_Detail, Base):
    __tablename__ = "train_details"
    __table_args__ = (
        *_detail_fk("train"),
        CheckConstraint("arrival_at > departure_at", name="times_order"),
        Index("ix_train_route", "origin_city_id", "destination_city_id", "departure_at"),
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="train")
    operator_name: Mapped[str] = mapped_column(String(120), nullable=False)
    train_number: Mapped[str] = mapped_column(String(16), nullable=False)
    origin_city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    destination_city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    wagon_type: Mapped[str | None] = mapped_column(String(60))
    compartment_capacity: Mapped[int | None] = mapped_column(Integer)


class BusDetails(_Detail, Base):
    __tablename__ = "bus_details"
    __table_args__ = (
        *_detail_fk("bus"),
        CheckConstraint("arrival_at IS NULL OR arrival_at > departure_at", name="times_order"),
        Index("ix_bus_route", "origin_city_id", "destination_city_id", "departure_at"),
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="bus")
    operator_name: Mapped[str] = mapped_column(String(120), nullable=False)
    origin_city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    destination_city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    origin_terminal: Mapped[str | None] = mapped_column(String(120))
    destination_terminal: Mapped[str | None] = mapped_column(String(120))
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    arrival_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bus_class: Mapped[str | None] = mapped_column(String(40))  # VIP, ...
    seats: Mapped[int | None] = mapped_column(Integer)


class HotelDetails(_Detail, Base):
    __tablename__ = "hotel_details"
    __table_args__ = (
        *_detail_fk("hotel"),
        CheckConstraint("star_rating IS NULL OR star_rating BETWEEN 1 AND 5", name="stars_range"),
        Index("ix_hotel_city", "city_id"),
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="hotel")
    city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    star_rating: Mapped[int | None] = mapped_column(Integer)
    address: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Numeric(9, 6))
    longitude: Mapped[float | None] = mapped_column(Numeric(9, 6))
    check_in_time: Mapped[time | None] = mapped_column(Time)
    check_out_time: Mapped[time | None] = mapped_column(Time)
    amenities: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default="{}"
    )


class TourDetails(_Detail, Base):
    __tablename__ = "tour_details"
    __table_args__ = (
        *_detail_fk("tour"),
        CheckConstraint("end_date >= start_date", name="dates_order"),
        CheckConstraint("duration_nights >= 0", name="nights_nonneg"),
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="tour")
    origin_city_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cities.id"))
    destination_city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    duration_nights: Mapped[int] = mapped_column(Integer, nullable=False)
    transport_included: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    accommodation_included: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    itinerary: Mapped[str | None] = mapped_column(Text)


class TransferDetails(_Detail, Base):
    __tablename__ = "transfer_details"
    __table_args__ = (
        *_detail_fk("transfer"),
        CheckConstraint("max_passengers > 0", name="pax_positive"),
        CheckConstraint(
            "pickup_kind IN ('airport','station','hotel','address')", name="pickup_valid"
        ),
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False, server_default="transfer")
    city_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cities.id"), nullable=False)
    vehicle_type: Mapped[str] = mapped_column(String(60), nullable=False)
    max_passengers: Mapped[int] = mapped_column(Integer, nullable=False)
    pickup_kind: Mapped[str] = mapped_column(String(16), nullable=False)


class Inventory(UUIDPk, Timestamps, Base):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint(
            "product_id", "unit_code", "service_date", postgresql_nulls_not_distinct=True
        ),
        CheckConstraint("total_units >= 0 AND held_units >= 0 AND sold_units >= 0", name="nonneg"),
        CheckConstraint("held_units + sold_units <= total_units", name="no_oversell"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("travel_products.id", ondelete="CASCADE"), nullable=False
    )
    unit_code: Mapped[str] = mapped_column(String(32), nullable=False)
    unit_name: Mapped[str] = mapped_column(String(120), nullable=False)
    service_date: Mapped[date | None] = mapped_column(Date)  # per-night for hotels
    total_units: Mapped[int] = mapped_column(Integer, nullable=False)
    held_units: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sold_units: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class InventoryHistory(UUIDPk, Base):
    """Append-only ledger of inventory changes."""

    __tablename__ = "inventory_history"
    __table_args__ = (
        CheckConstraint(
            "change_type IN ('create','set_total','hold','release','sell','cancel')",
            name="type_valid",
        ),
        Index("ix_inventory_history_inv", "inventory_id", "created_at"),
    )

    inventory_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    change_type: Mapped[str] = mapped_column(String(16), nullable=False)
    delta_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    delta_held: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    delta_sold: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    total_after: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    reason: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )


class PricingRule(UUIDPk, Timestamps, Base):
    __tablename__ = "pricing_rules"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_nonneg"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint("passenger_type IN ('adult','child','infant','unit')", name="pax_valid"),
        CheckConstraint("channel IN ('all','b2c','b2b')", name="channel_valid"),
        CheckConstraint("valid_to >= valid_from", name="validity_order"),
        Index("ix_pricing_rules_lookup", "product_id", "is_active", "valid_from", "valid_to"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("travel_products.id", ondelete="CASCADE"), nullable=False
    )
    unit_code: Mapped[str | None] = mapped_column(String(32))  # null = any unit
    passenger_type: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(8), nullable=False, server_default="all")
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)  # integer minor units
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date] = mapped_column(Date, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
