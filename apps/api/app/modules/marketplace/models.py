"""Marketplace: agency↔supplier partnerships, RFQs, negotiated offers, locked prices and the
in-app notification outbox.

Tenant columns (agency_id / supplier_id) are copied onto every row so that RLS policies can be
written without cross-table recursion (see ADR-013).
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

PARTNERSHIP_STATUSES = ("pending", "active", "rejected", "cancelled", "terminated")
RFQ_STATUSES = ("open", "awarded", "cancelled")
RFQ_AUDIENCES = ("all", "partners", "supplier")
OFFER_STATUSES = (
    "pending_agency",  # waiting for the agency (after an offer, a counter or an agreement)
    "pending_supplier",  # waiting for the supplier (after an agency counter)
    "accepted",
    "rejected",  # by the agency
    "declined",  # closed because the RFQ was awarded elsewhere or cancelled
    "withdrawn",  # by the supplier
    "expired",
)
ACTIVE_OFFER_STATUSES = ("pending_agency", "pending_supplier")
REVISION_ACTIONS = ("offer", "counter", "agree")
PRICE_LOCK_STATUSES = ("active", "consumed", "expired", "cancelled")


class Partnership(UUIDPk, Timestamps, Base):
    """A commercial relationship between one agency and one supplier.

    ``commission_bps`` is set by the supplier: the commission the agency earns on sales of the
    supplier's products (150 = 1.50%). It is an agreed term, not a payment.
    """

    __tablename__ = "partnerships"
    __table_args__ = (
        UniqueConstraint("agency_id", "supplier_id"),
        CheckConstraint(f"status IN {PARTNERSHIP_STATUSES}", name="status_valid"),
        CheckConstraint("initiated_by IN ('agency','supplier')", name="initiator_valid"),
        CheckConstraint("commission_bps >= 0 AND commission_bps <= 5000", name="commission_range"),
        Index("ix_partnerships_supplier", "supplier_id", "status"),
    )

    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    initiated_by: Mapped[str] = mapped_column(String(8), nullable=False)
    commission_bps: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    message: Mapped[str | None] = mapped_column(String(1000))
    status_reason: Mapped[str | None] = mapped_column(String(500))
    requested_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    responded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012


class Rfq(UUIDPk, Timestamps, Base):
    """Request for quotation from an agency."""

    __tablename__ = "rfqs"
    __table_args__ = (
        UniqueConstraint("reference"),
        CheckConstraint(
            "service_type IN ('flight','train','bus','hotel','tour','transfer')",
            name="service_valid",
        ),
        CheckConstraint(f"status IN {RFQ_STATUSES}", name="status_valid"),
        CheckConstraint(f"audience IN {RFQ_AUDIENCES}", name="audience_valid"),
        CheckConstraint(
            "(audience = 'supplier') = (target_supplier_id IS NOT NULL)", name="target_matches"
        ),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="dates_order"),
        CheckConstraint(
            "adults >= 0 AND children >= 0 AND infants >= 0 AND units >= 0 "
            "AND adults + children + infants + units > 0",
            name="pax_valid",
        ),
        CheckConstraint("budget_amount IS NULL OR budget_amount > 0", name="budget_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint(
            "(status = 'awarded') = (awarded_offer_id IS NOT NULL)", name="award_consistent"
        ),
        Index("ix_rfqs_agency", "agency_id", "status", "created_at"),
        Index("ix_rfqs_open", "status", "service_type", "expires_at"),
    )

    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    reference: Mapped[str] = mapped_column(String(20), nullable=False)
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    origin_city_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cities.id"))
    destination_city_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cities.id"))
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    adults: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    children: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    infants: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    units: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    budget_amount: Mapped[int | None] = mapped_column(BigInteger)  # integer minor units
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="IRR")
    audience: Mapped[str] = mapped_column(String(10), nullable=False, server_default="all")
    target_supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="open")
    awarded_offer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfq_offers.id", use_alter=True), unique=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class RfqOffer(UUIDPk, Timestamps, Base):
    """A supplier's offer on an RFQ. Its current terms are those of the latest revision."""

    __tablename__ = "rfq_offers"
    __table_args__ = (
        CheckConstraint(f"status IN {OFFER_STATUSES}", name="status_valid"),
        CheckConstraint("current_amount > 0", name="amount_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint("rounds >= 1 AND rounds <= 20", name="rounds_range"),
        # At most one live offer per supplier per RFQ, and at most one accepted offer per RFQ.
        Index(
            "ux_rfq_offers_live",
            "rfq_id",
            "supplier_id",
            unique=True,
            postgresql_where=text("status IN ('pending_agency','pending_supplier')"),
        ),
        Index(
            "ux_rfq_offers_accepted",
            "rfq_id",
            unique=True,
            postgresql_where=text("status = 'accepted'"),
        ),
        Index("ix_rfq_offers_supplier", "supplier_id", "status"),
        Index("ix_rfq_offers_agency", "agency_id", "status"),
    )

    rfq_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False
    )
    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("travel_products.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    current_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rounds: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_reason: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class OfferRevision(UUIDPk, Base):
    """Append-only negotiation history of an offer."""

    __tablename__ = "offer_revisions"
    __table_args__ = (
        UniqueConstraint("offer_id", "round"),
        CheckConstraint(f"action IN {REVISION_ACTIONS}", name="action_valid"),
        CheckConstraint("author_side IN ('agency','supplier')", name="side_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("(action = 'counter') OR author_side = 'supplier'", name="supplier_offers"),
    )

    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfq_offers.id", ondelete="CASCADE"), nullable=False
    )
    agency_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    supplier_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    round: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(10), nullable=False)
    author_side: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    message: Mapped[str | None] = mapped_column(String(1000))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )


class PriceLock(UUIDPk, Timestamps, Base):
    """A negotiated price that a Phase 5 booking may consume. NOT a reservation: it holds no
    inventory and confirms nothing with the supplier."""

    __tablename__ = "price_locks"
    __table_args__ = (
        UniqueConstraint("offer_id"),
        CheckConstraint(f"status IN {PRICE_LOCK_STATUSES}", name="status_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        Index("ix_price_locks_agency", "agency_id", "status"),
    )

    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False
    )
    rfq_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False
    )
    offer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rfq_offers.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("travel_products.id", ondelete="SET NULL")
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    terms: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="active")
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)


class Notification(UUIDPk, Base):
    """In-app notification for a tenant (all its members see it). Delivery over SMS/e-mail is
    a later phase; ``channel`` is reserved for that."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "(agency_id IS NOT NULL)::int + (supplier_id IS NOT NULL)::int "
            "+ (user_id IS NOT NULL)::int = 1",
            name="one_recipient",
        ),
        CheckConstraint("channel IN ('in_app')", name="channel_valid"),
        Index("ix_notifications_agency", "agency_id", "created_at"),
        Index("ix_notifications_supplier", "supplier_id", "created_at"),
        Index("ix_notifications_user", "user_id", "created_at"),
    )

    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE")
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    channel: Mapped[str] = mapped_column(String(10), nullable=False, server_default="in_app")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(String(1000))
    link: Mapped[str | None] = mapped_column(String(300))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
