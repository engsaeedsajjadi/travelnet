"""Subscription plans, tenant subscriptions and their invoices (ADR-017).

* Plans are defined by platform staff; nothing is priced in code.
* A tenant (agency or supplier) has at most one *live* subscription
  (``trialing``, ``incomplete``, ``active`` or ``past_due``), enforced by partial unique indexes.
* Invoices are issued once per (subscription, period_start) so the renewal job is idempotent;
  paying one posts a ledger entry (wallet or gateway -> subscription revenue).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

LIVE = ("trialing", "incomplete", "active", "past_due")
ONE_TENANT = "(agency_id IS NOT NULL)::int + (supplier_id IS NOT NULL)::int = 1"


class SubscriptionPlan(UUIDPk, Timestamps, Base):
    __tablename__ = "subscription_plans"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint("code ~ '^[a-z0-9_-]{2,40}$'", name="code_format"),
        CheckConstraint("audience IN ('agency','supplier')", name="audience_valid"),
        CheckConstraint("status IN ('draft','active','archived')", name="status_valid"),
        CheckConstraint("price_amount >= 0", name="price_nonneg"),
        CheckConstraint("period_months IN (1,3,6,12)", name="period_valid"),
        CheckConstraint("trial_days BETWEEN 0 AND 90", name="trial_range"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint("jsonb_typeof(limits) = 'object'", name="limits_object"),
    )

    code: Mapped[str] = mapped_column(String(40), nullable=False)
    audience: Mapped[str] = mapped_column(String(10), nullable=False)
    name_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    description_fa: Mapped[str | None] = mapped_column(Text)
    price_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="IRR")
    period_months: Mapped[int] = mapped_column(Integer, nullable=False)
    trial_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # {"members": 5, "branches": 2, "monthly_bookings": 300, "products": 50}; missing = unlimited
    limits: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="draft")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Subscription(UUIDPk, Timestamps, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint(ONE_TENANT, name="one_tenant"),
        CheckConstraint(
            "status IN ('trialing','incomplete','active','past_due','cancelled','expired')",
            name="status_valid",
        ),
        CheckConstraint("current_period_end > current_period_start", name="period_order"),
        Index(
            "uq_subscriptions_live_agency",
            "agency_id",
            unique=True,
            postgresql_where=text("status IN ('trialing','incomplete','active','past_due')"),
        ),
        Index(
            "uq_subscriptions_live_supplier",
            "supplier_id",
            unique=True,
            postgresql_where=text("status IN ('trialing','incomplete','active','past_due')"),
        ),
        Index("ix_subscriptions_due", "status", "current_period_end"),
    )

    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT")
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscription_plans.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(12), nullable=False)
    trial_ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class SubscriptionInvoice(UUIDPk, Base):
    __tablename__ = "subscription_invoices"
    __table_args__ = (
        UniqueConstraint("number"),
        UniqueConstraint("subscription_id", "period_start"),
        CheckConstraint(ONE_TENANT, name="one_tenant"),
        CheckConstraint("status IN ('open','paid','void')", name="status_valid"),
        CheckConstraint(
            "amount >= 0 AND tax_amount >= 0 AND total = amount + tax_amount", name="money_valid"
        ),
        CheckConstraint(
            "payment_method IS NULL OR payment_method IN ('wallet','gateway','free')",
            name="method_valid",
        ),
        CheckConstraint("status <> 'paid' OR paid_at IS NOT NULL", name="paid_consistent"),
        CheckConstraint(
            "einvoice_status IN ('not_required','pending','exported','submitted','failed')",
            name="einvoice_status_valid",
        ),
        Index(
            "ix_subscription_invoices_einvoice_pending",
            "paid_at",
            postgresql_where=text("einvoice_status = 'pending'"),
        ),
        Index("ix_subscription_invoices_agency", "agency_id", "issued_at"),
        Index("ix_subscription_invoices_supplier", "supplier_id", "issued_at"),
    )

    number: Mapped[str] = mapped_column(String(24), nullable=False)
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="RESTRICT"), nullable=False
    )
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT")
    )
    plan_code: Mapped[str] = mapped_column(String(40), nullable=False)
    plan_name_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # VAT_RATE_BPS (default 0 until the accountant confirms, B-07); fixed when issued.
    tax_rate_bps: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tax_amount: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(6), nullable=False, server_default="open")
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_method: Mapped[str | None] = mapped_column(String(8))
    # Electronic invoice (سامانه مودیان) hand-off, see EINVOICE_MODE.
    einvoice_status: Mapped[str] = mapped_column(
        String(12), nullable=False, server_default="not_required"
    )
    einvoice_ref: Mapped[str | None] = mapped_column(String(120))
    einvoice_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        # use_alter breaks the journal_entries -> payments -> invoices -> journal_entries cycle
        ForeignKey("journal_entries.id", ondelete="RESTRICT", use_alter=True),
    )
