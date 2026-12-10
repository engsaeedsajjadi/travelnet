"""Finance core: a double-entry ledger in integer minor units, gateway payments, refunds and
supplier payouts (ADR-016).

* Every money movement is one balanced ``journal_entry`` with two or more ``journal_lines``.
  Deferred constraint triggers re-check at commit that each entry balances and that no
  account without ``allow_negative`` falls below ``-credit_limit``.
* Entries and lines are append-only (no UPDATE/DELETE grant). A correction is a new entry.
* ``source_key`` is unique: every business event (a verified payment, a recognition, a refund)
  posts at most once, so retries and duplicate gateway callbacks are harmless.
* Balances are always computed from lines; there is no editable balance column.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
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
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LedgerAccount(UUIDPk, Base):
    __tablename__ = "ledger_accounts"
    __table_args__ = (
        UniqueConstraint("code"),
        CheckConstraint("kind IN ('asset','liability','revenue','expense')", name="kind_valid"),
        CheckConstraint("normal_side IN ('debit','credit')", name="side_valid"),
        CheckConstraint(
            "(owner = 'platform' AND agency_id IS NULL AND supplier_id IS NULL) OR "
            "(owner = 'agency' AND agency_id IS NOT NULL AND supplier_id IS NULL) OR "
            "(owner = 'supplier' AND supplier_id IS NOT NULL AND agency_id IS NULL)",
            name="owner_valid",
        ),
        CheckConstraint("credit_limit >= 0", name="credit_limit_nonneg"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        Index("ix_ledger_accounts_agency", "agency_id"),
        Index("ix_ledger_accounts_supplier", "supplier_id"),
    )

    code: Mapped[str] = mapped_column(String(120), nullable=False)
    name_fa: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    normal_side: Mapped[str] = mapped_column(String(6), nullable=False)
    owner: Mapped[str] = mapped_column(String(10), nullable=False)
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default="IRR")
    allow_negative: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    credit_limit: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    created_at: Mapped[datetime] = _created()


class JournalEntry(UUIDPk, Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        UniqueConstraint("reference"),
        UniqueConstraint("source_key"),
        CheckConstraint(
            "kind IN ('wallet_topup','booking_payment','overpayment','recognition',"
            "'booking_refund','gateway_refund','psp_settlement','supplier_payout',"
            "'subscription_payment','dispute_refund')",
            name="kind_valid",
        ),
        Index("ix_journal_entries_booking", "booking_id"),
        Index("ix_journal_entries_created", "created_at"),
    )

    reference: Mapped[str] = mapped_column(String(20), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    source_key: Mapped[str] = mapped_column(String(120), nullable=False)
    booking_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="RESTRICT")
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payments.id", ondelete="RESTRICT")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    memo: Mapped[str] = mapped_column(String(300), nullable=False)
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    created_at: Mapped[datetime] = _created()


class JournalLine(UUIDPk, Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)", name="one_side"
        ),
        Index("ix_journal_lines_entry", "entry_id"),
        Index("ix_journal_lines_account", "account_id", "created_at"),
    )

    entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=False
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ledger_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    debit: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    credit: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    created_at: Mapped[datetime] = _created()


class Payment(UUIDPk, Base):
    """One attempt to collect money through the configured gateway (hosted page).

    A payment counts only after server-side verification; it never confirms a booking.
    """

    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("reference"),
        UniqueConstraint("gateway", "gateway_ref"),
        UniqueConstraint("created_by", "idempotency_key"),
        CheckConstraint(
            "purpose IN ('wallet_topup','booking','subscription')", name="purpose_valid"
        ),
        CheckConstraint(
            "status IN ('pending','succeeded','failed','cancelled')", name="status_valid"
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "(purpose = 'wallet_topup' AND agency_id IS NOT NULL AND booking_id IS NULL) OR "
            "(purpose = 'booking' AND booking_id IS NOT NULL) OR "
            "(purpose = 'subscription' AND subscription_invoice_id IS NOT NULL "
            "AND booking_id IS NULL AND (agency_id IS NULL OR supplier_id IS NULL))",
            name="purpose_target",
        ),
        Index("ix_payments_agency", "agency_id", "created_at"),
        Index("ix_payments_user", "user_id", "created_at"),
        Index("ix_payments_booking", "booking_id"),
    )

    reference: Mapped[str] = mapped_column(String(20), nullable=False)
    purpose: Mapped[str] = mapped_column(String(14), nullable=False)
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    booking_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="RESTRICT")
    )
    # Subscription payments (Phase 7): the paying supplier, if any, and the invoice.
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT")
    )
    subscription_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscription_invoices.id", ondelete="RESTRICT")
    )
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    gateway: Mapped[str] = mapped_column(String(32), nullable=False)
    gateway_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    tracking_code: Mapped[str | None] = mapped_column(String(64))
    failure_reason: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = _created()
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Refund(UUIDPk, Base):
    """Money owed back to a payer. Wallet refunds complete immediately; gateway refunds are
    executed by ``process-refunds`` (marked ``processing`` and committed before the gateway is
    called, so a crash can never refund twice)."""

    __tablename__ = "refunds"
    __table_args__ = (
        UniqueConstraint("booking_id", "reason_key"),
        CheckConstraint("method IN ('wallet','gateway')", name="method_valid"),
        CheckConstraint(
            "status IN ('pending','processing','succeeded','failed')", name="status_valid"
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("method = 'wallet' OR payment_id IS NOT NULL", name="gateway_has_payment"),
        Index("ix_refunds_status", "status", "created_at"),
    )

    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payments.id", ondelete="RESTRICT")
    )
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    reason_key: Mapped[str] = mapped_column(String(60), nullable=False)
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    tracking_code: Mapped[str | None] = mapped_column(String(64))
    last_error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = _created()
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SupplierPayout(UUIDPk, Base):
    """Record of a bank transfer to a supplier that finance staff ALREADY made outside
    TravelNet. TravelNet never initiates or simulates the transfer itself."""

    __tablename__ = "supplier_payouts"
    __table_args__ = (
        UniqueConstraint("bank_reference"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_supplier_payouts_supplier", "supplier_id", "created_at"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    bank_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    journal_entry_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("journal_entries.id", ondelete="RESTRICT"), nullable=False
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = _created()
