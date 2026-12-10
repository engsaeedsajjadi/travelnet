"""Support tickets between tenants (or customers) and the platform, and booking disputes.

* A ticket belongs to exactly one requester: an agency, a supplier or a direct customer.
* Messages and dispute evidence are append-only. Internal platform notes are never shown to
  the requester (filtered in SQL, not in the UI).
* A dispute is opened on a paid booking by its buyer; the supplier answers; platform finance
  decides. A refund decision posts a ledger entry (ADR-017).
"""

from __future__ import annotations

import uuid
from datetime import datetime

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
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk

ONE_REQUESTER = (
    "(requester_side = 'agency' AND agency_id IS NOT NULL AND supplier_id IS NULL) OR "
    "(requester_side = 'supplier' AND supplier_id IS NOT NULL AND agency_id IS NULL) OR "
    "(requester_side = 'customer' AND agency_id IS NULL AND supplier_id IS NULL)"
)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SupportTicket(UUIDPk, Timestamps, Base):
    __tablename__ = "support_tickets"
    __table_args__ = (
        UniqueConstraint("reference"),
        CheckConstraint(ONE_REQUESTER, name="one_requester"),
        CheckConstraint(
            "category IN ('booking','payment','account','technical','other')",
            name="category_valid",
        ),
        CheckConstraint("priority IN ('low','normal','high','urgent')", name="priority_valid"),
        CheckConstraint(
            "status IN ('open','awaiting_requester','resolved','closed')", name="status_valid"
        ),
        Index("ix_support_tickets_agency", "agency_id", "last_message_at"),
        Index("ix_support_tickets_supplier", "supplier_id", "last_message_at"),
        Index("ix_support_tickets_user", "created_by", "last_message_at"),
        Index("ix_support_tickets_queue", "status", "resolution_due_at"),
    )

    reference: Mapped[str] = mapped_column(String(16), nullable=False)
    requester_side: Mapped[str] = mapped_column(String(10), nullable=False)
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE")
    )
    supplier_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="CASCADE")
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(10), nullable=False)
    priority: Mapped[str] = mapped_column(String(8), nullable=False, server_default="normal")
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="open")
    booking_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="SET NULL")
    )
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    first_response_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolution_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    first_responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class SupportMessage(UUIDPk, Base):
    __tablename__ = "support_messages"
    __table_args__ = (
        CheckConstraint("author_side IN ('requester','platform')", name="side_valid"),
        CheckConstraint("NOT internal OR author_side = 'platform'", name="internal_platform"),
        CheckConstraint(
            "(storage_key IS NULL) = (file_name IS NULL) AND (storage_key IS NULL) = "
            "(content_type IS NULL) AND (storage_key IS NULL OR size_bytes BETWEEN 1 AND 10485760)",
            name="attachment_consistent",
        ),
        Index("ix_support_messages_ticket", "ticket_id", "created_at"),
    )

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    author_side: Mapped[str] = mapped_column(String(10), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    internal: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    storage_key: Mapped[str | None] = mapped_column(String(300))
    file_name: Mapped[str | None] = mapped_column(String(200))
    content_type: Mapped[str | None] = mapped_column(String(60))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _created()


class Dispute(UUIDPk, Timestamps, Base):
    __tablename__ = "disputes"
    __table_args__ = (
        UniqueConstraint("reference"),
        CheckConstraint("opened_by_side IN ('agency','customer')", name="side_valid"),
        CheckConstraint(
            "reason IN ('service_not_provided','quality','overcharge','cancellation','other')",
            name="reason_valid",
        ),
        CheckConstraint(
            "status IN ('open','under_review','resolved','rejected','withdrawn')",
            name="status_valid",
        ),
        CheckConstraint("claimed_amount > 0", name="claim_positive"),
        CheckConstraint(
            "(status = 'resolved') = (decision_amount IS NOT NULL) AND "
            "(decision_amount IS NULL OR decision_amount > 0)",
            name="decision_consistent",
        ),
        Index(
            "uq_disputes_active_booking",
            "booking_id",
            unique=True,
            postgresql_where=text("status IN ('open','under_review')"),
        ),
        Index("ix_disputes_supplier", "supplier_id", "created_at"),
        Index("ix_disputes_agency", "agency_id", "created_at"),
    )

    reference: Mapped[str] = mapped_column(String(16), nullable=False)
    booking_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bookings.id", ondelete="RESTRICT"), nullable=False
    )
    opened_by_side: Mapped[str] = mapped_column(String(10), nullable=False)
    agency_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="RESTRICT")
    )
    customer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    opened_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    claimed_amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(14), nullable=False, server_default="open")
    supplier_response: Mapped[str | None] = mapped_column(Text)
    supplier_responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_amount: Mapped[int | None] = mapped_column(BigInteger)
    decision_note: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    journal_entry_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("journal_entries.id", ondelete="RESTRICT")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class DisputeEvidence(UUIDPk, Base):
    __tablename__ = "dispute_evidence"
    __table_args__ = (
        CheckConstraint("side IN ('agency','customer','supplier','platform')", name="side_valid"),
        CheckConstraint("size_bytes IS NULL OR size_bytes BETWEEN 1 AND 10485760", name="size"),
        CheckConstraint("storage_key IS NOT NULL OR note IS NOT NULL", name="not_empty"),
        Index("ix_dispute_evidence_dispute", "dispute_id", "created_at"),
    )

    dispute_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("disputes.id", ondelete="CASCADE"), nullable=False
    )
    side: Mapped[str] = mapped_column(String(10), nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text)
    storage_key: Mapped[str | None] = mapped_column(String(300))
    file_name: Mapped[str | None] = mapped_column(String(200))
    content_type: Mapped[str | None] = mapped_column(String(60))
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _created()
