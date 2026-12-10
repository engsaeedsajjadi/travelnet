"""Agency CRM: customers (people or companies), their contacts and activities.

Everything is owned by one agency (RLS). National ID numbers are encrypted like passenger
documents; only the last four digits are stored in clear.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk


class CrmCustomer(UUIDPk, Timestamps, Base):
    __tablename__ = "crm_customers"
    __table_args__ = (
        CheckConstraint("kind IN ('person','company')", name="kind_valid"),
        CheckConstraint("status IN ('lead','active','inactive')", name="status_valid"),
        CheckConstraint(
            "source IN ('walk_in','phone','web','referral','social','other')", name="source_valid"
        ),
        CheckConstraint("mobile IS NULL OR mobile ~ '^\\+989[0-9]{9}$'", name="mobile_e164"),
        Index(
            "uq_crm_customers_agency_mobile",
            "agency_id",
            "mobile",
            unique=True,
            postgresql_where=text("mobile IS NOT NULL"),
        ),
        Index("ix_crm_customers_agency", "agency_id", "created_at"),
        Index("ix_crm_customers_assignee", "agency_id", "assigned_to"),
    )

    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False, server_default="person")
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    mobile: Mapped[str | None] = mapped_column(String(13))
    email: Mapped[str | None] = mapped_column(String(254))
    national_id_enc: Mapped[str | None] = mapped_column(Text)
    national_id_last4: Mapped[str | None] = mapped_column(String(4))
    city: Mapped[str | None] = mapped_column(String(80))
    tags: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default=text("'{}'")
    )
    source: Mapped[str] = mapped_column(String(10), nullable=False, server_default="other")
    status: Mapped[str] = mapped_column(String(8), nullable=False, server_default="lead")
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class CrmContact(UUIDPk, Timestamps, Base):
    __tablename__ = "crm_contacts"
    __table_args__ = (
        CheckConstraint("mobile IS NULL OR mobile ~ '^\\+989[0-9]{9}$'", name="mobile_e164"),
        Index("ix_crm_contacts_customer", "customer_id"),
    )

    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_customers.id", ondelete="CASCADE"), nullable=False
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role_title: Mapped[str | None] = mapped_column(String(80))
    mobile: Mapped[str | None] = mapped_column(String(13))
    email: Mapped[str | None] = mapped_column(String(254))


class CrmActivity(UUIDPk, Base):
    __tablename__ = "crm_activities"
    __table_args__ = (
        CheckConstraint("kind IN ('note','call','meeting','task')", name="kind_valid"),
        CheckConstraint("kind = 'task' OR (due_at IS NULL AND done_at IS NULL)", name="task_only"),
        Index("ix_crm_activities_customer", "customer_id", "created_at"),
        Index("ix_crm_activities_open_tasks", "agency_id", "due_at"),
    )

    agency_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agencies.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("crm_customers.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
