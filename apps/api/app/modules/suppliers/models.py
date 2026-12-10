from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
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

SUPPLIER_KINDS = (
    "agency",
    "hotel",
    "airline",
    "airline_distributor",
    "rail",
    "bus",
    "tour_operator",
    "transfer",
)
SUPPLIER_STATUSES = ("pending_verification", "verified", "rejected", "suspended")
SERVICE_TYPES = ("flight", "train", "bus", "hotel", "tour", "transfer")


class Supplier(UUIDPk, Timestamps, Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint(f"kind IN {SUPPLIER_KINDS}", name="kind_valid"),
        CheckConstraint(f"status IN {SUPPLIER_STATUSES}", name="status_valid"),
        CheckConstraint(
            "national_id IS NULL OR national_id ~ '^[0-9]{11}$'", name="national_id_fmt"
        ),
        CheckConstraint("rating IS NULL OR (rating >= 0 AND rating <= 500)", name="rating_range"),
    )

    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    name_fa: Mapped[str] = mapped_column(String(200), nullable=False)
    name_en: Mapped[str | None] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    legal_name: Mapped[str] = mapped_column(String(300), nullable=False)
    national_id: Mapped[str | None] = mapped_column(String(11), unique=True)
    license_number: Mapped[str | None] = mapped_column(String(64))
    province_code: Mapped[str | None] = mapped_column(
        String(8), ForeignKey("provinces.code", ondelete="RESTRICT")
    )
    phone: Mapped[str | None] = mapped_column(String(32))
    description: Mapped[str | None] = mapped_column(Text)
    # When an agency acts as a supplier.
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="SET NULL"), unique=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="pending_verification"
    )
    status_reason: Mapped[str | None] = mapped_column(Text)
    operational_status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="active"
    )
    rating: Mapped[int | None] = mapped_column(Integer)  # 0..500 = 0.00..5.00 stars
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class SupplierUser(UUIDPk, Timestamps, Base):
    __tablename__ = "supplier_users"
    __table_args__ = (
        UniqueConstraint("supplier_id", "user_id"),
        CheckConstraint("status IN ('active','suspended','removed')", name="status_valid"),
        Index("ix_supplier_users_user", "user_id"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="active")


class SupplierCapability(UUIDPk, Base):
    __tablename__ = "supplier_capabilities"
    __table_args__ = (
        UniqueConstraint("supplier_id", "service_type"),
        CheckConstraint(f"service_type IN {SERVICE_TYPES}", name="service_valid"),
        CheckConstraint("booking_mode IN ('instant','request')", name="mode_valid"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False
    )
    service_type: Mapped[str] = mapped_column(String(16), nullable=False)
    booking_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )


class SupplierContract(UUIDPk, Timestamps, Base):
    """Commercial agreement between the platform and a supplier."""

    __tablename__ = "supplier_contracts"
    __table_args__ = (
        CheckConstraint("status IN ('draft','active','expired','terminated')", name="status_valid"),
        CheckConstraint("commission_bps >= 0 AND commission_bps <= 10000", name="commission_range"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="validity_order"),
        UniqueConstraint("supplier_id", "reference"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    reference: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="draft")
    commission_bps: Mapped[int] = mapped_column(Integer, nullable=False)  # 150 = 1.50%
    settlement_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="7")
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
    terms: Mapped[str | None] = mapped_column(Text)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class SupplierDocument(UUIDPk, Base):
    __tablename__ = "supplier_documents"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('license','registration','contract','national_card','other')",
            name="kind_valid",
        ),
        CheckConstraint("review_status IN ('pending','approved','rejected')", name="review_valid"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 10485760", name="size_limit"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    review_status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )


class ProviderConnection(UUIDPk, Timestamps, Base):
    """A supplier's API connection. Credentials are AES-GCM encrypted and never returned."""

    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint("supplier_id", "provider_code"),
        CheckConstraint(
            "status IN ('unverified','healthy','failing','disabled')", name="status_valid"
        ),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False
    )
    provider_code: Mapped[str] = mapped_column(String(64), nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(500))
    encrypted_credentials: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="unverified")
    last_health_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(500))
