"""Bookings: one booking = one supplier, one or more items, its passengers and an append-only
status history.

A booking is never "confirmed" by TravelNet on its own: it is confirmed either by the supplier
(request mode) or against the supplier's own declared allotment (instant mode, inventory
managed in TravelNet). Payment is tracked separately and never confirms a booking (ADR-015).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

BOOKING_STATUSES = ("pending_supplier", "confirmed", "rejected", "cancelled", "expired")
OPEN_STATUSES = ("pending_supplier",)


class Booking(UUIDPk, Timestamps, Base):
    __tablename__ = "bookings"
    __table_args__ = (
        UniqueConstraint("reference"),
        UniqueConstraint("created_by", "idempotency_key"),
        CheckConstraint(f"status IN {BOOKING_STATUSES}", name="status_valid"),
        CheckConstraint("channel IN ('b2b','b2c')", name="channel_valid"),
        CheckConstraint(
            "(channel = 'b2b' AND agency_id IS NOT NULL AND customer_user_id IS NULL) OR "
            "(channel = 'b2c' AND agency_id IS NULL AND customer_user_id IS NOT NULL)",
            name="owner_matches_channel",
        ),
        CheckConstraint("total_amount >= 0", name="total_nonneg"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint(
            "confirmation_source IS NULL OR confirmation_source IN ('supplier','allotment')",
            name="source_valid",
        ),
        CheckConstraint(
            "status <> 'confirmed' OR confirmed_at IS NOT NULL", name="confirmed_consistent"
        ),
        CheckConstraint(
            "payment_status IN ('unpaid','paid','partially_refunded','refunded')",
            name="payment_valid",
        ),
        CheckConstraint(
            "cancellation_penalty IS NULL OR (cancellation_penalty >= 0 "
            "AND cancellation_penalty <= total_amount)",
            name="penalty_range",
        ),
        CheckConstraint("adults >= 0 AND children >= 0 AND infants >= 0", name="pax_nonneg"),
        CheckConstraint(
            "paid_amount >= 0 AND paid_amount <= total_amount "
            "AND refunded_amount >= 0 AND refunded_amount <= paid_amount",
            name="money_range",
        ),
        CheckConstraint(
            "platform_commission_bps BETWEEN 0 AND 10000 AND agency_commission_bps BETWEEN 0 "
            "AND 10000 AND platform_commission_bps + agency_commission_bps <= 10000",
            name="commission_range",
        ),
        CheckConstraint(
            "payment_method IS NULL OR payment_method IN ('wallet','gateway')",
            name="payment_method_valid",
        ),
        Index("ix_bookings_agency", "agency_id", "created_at"),
        Index("ix_bookings_supplier", "supplier_id", "status", "created_at"),
        Index("ix_bookings_customer", "customer_user_id", "created_at"),
        Index(
            "ix_bookings_hold_expiry",
            "hold_expires_at",
            postgresql_where=text("status = 'pending_supplier'"),
        ),
    )

    reference: Mapped[str] = mapped_column(String(16), nullable=False)
    channel: Mapped[str] = mapped_column(String(4), nullable=False)
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    customer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    price_lock_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("price_locks.id", ondelete="RESTRICT"), unique=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    confirmation_source: Mapped[str | None] = mapped_column(String(12))
    payment_status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="unpaid")
    payment_method: Mapped[str | None] = mapped_column(String(8))
    paid_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    refunded_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    # Snapshots taken when the booking is created (Phase 6, ADR-016)
    platform_commission_bps: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )
    agency_commission_bps: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    settlement_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="7")
    # Set once revenue is recognised (booking confirmed AND paid)
    recognized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supplier_net: Mapped[int | None] = mapped_column(BigInteger)
    platform_commission: Mapped[int | None] = mapped_column(BigInteger)
    agency_commission: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    total_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)  # integer minor units
    adults: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    children: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    infants: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_mobile: Mapped[str] = mapped_column(String(16), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    supplier_reference: Mapped[str | None] = mapped_column(String(64))
    status_reason: Mapped[str | None] = mapped_column(String(500))
    cancellation_penalty: Mapped[int | None] = mapped_column(BigInteger)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class BookingItem(UUIDPk, Base):
    __tablename__ = "booking_items"
    __table_args__ = (
        CheckConstraint("held_units >= 0", name="held_nonneg"),
        CheckConstraint("amount >= 0", name="amount_nonneg"),
        Index("ix_booking_items_booking", "booking_id"),
    )

    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("travel_products.id", ondelete="RESTRICT")
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    unit_code: Mapped[str | None] = mapped_column(String(32))
    units: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    inventory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory.id", ondelete="RESTRICT")
    )
    held_units: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # Snapshot of the quote lines (rule ids, unit amounts) and cancellation rules at booking.
    price_lines: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    cancellation_rules: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    refundable: Mapped[bool] = mapped_column(nullable=False, server_default="false")
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)


class BookingPassenger(UUIDPk, Base):
    """Identity documents are AES-256-GCM encrypted (AAD = booking + passenger id); only the
    last four characters are stored in clear for display."""

    __tablename__ = "booking_passengers"
    __table_args__ = (
        CheckConstraint("pax_type IN ('adult','child','infant')", name="type_valid"),
        CheckConstraint("gender IS NULL OR gender IN ('male','female')", name="gender_valid"),
        CheckConstraint("document_type IN ('national_id','passport')", name="document_type_valid"),
        CheckConstraint("nationality ~ '^[A-Z]{2}$'", name="nationality_iso"),
        Index("ix_booking_passengers_booking", "booking_id"),
    )

    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False
    )
    pax_type: Mapped[str] = mapped_column(String(8), nullable=False)
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    first_name_en: Mapped[str | None] = mapped_column(String(80))
    last_name_en: Mapped[str | None] = mapped_column(String(80))
    gender: Mapped[str | None] = mapped_column(String(8))
    birth_date: Mapped[date | None] = mapped_column(Date)
    nationality: Mapped[str] = mapped_column(String(2), nullable=False, server_default="IR")
    document_type: Mapped[str] = mapped_column(String(12), nullable=False)
    document_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    document_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    document_expiry: Mapped[date | None] = mapped_column(Date)


class BookingEvent(UUIDPk, Base):
    """Append-only status history."""

    __tablename__ = "booking_events"
    __table_args__ = (
        CheckConstraint(
            "actor_side IN ('agency','customer','supplier','platform','system')", name="side_valid"
        ),
        Index("ix_booking_events_booking", "booking_id", "created_at"),
    )

    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False
    )
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_side: Mapped[str] = mapped_column(String(10), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    note: Mapped[str | None] = mapped_column(String(500))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
