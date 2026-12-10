from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["booking", "payment", "account", "technical", "other"]
Priority = Literal["low", "normal", "high", "urgent"]


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    requester_side: str
    agency_id: uuid.UUID | None
    supplier_id: uuid.UUID | None
    subject: str
    category: str
    priority: str
    status: str
    booking_id: uuid.UUID | None
    assigned_to: uuid.UUID | None
    first_response_due_at: datetime
    resolution_due_at: datetime
    first_responded_at: datetime | None
    resolved_at: datetime | None
    closed_at: datetime | None
    last_message_at: datetime
    created_at: datetime
    version: int
    sla_state: str = "ok"


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author_side: str
    author_name: str | None = None
    body: str
    internal: bool
    file_name: str | None
    content_type: str | None
    size_bytes: int | None
    created_at: datetime


class TicketDetailOut(TicketOut):
    messages: list[MessageOut]
    requester_name: str | None = None


class TicketUpdateIn(BaseModel):
    version: int
    status: Literal["open", "awaiting_requester", "resolved", "closed"] | None = None
    priority: Priority | None = None
    assigned_to: uuid.UUID | None = None


class DisputeIn(BaseModel):
    reason: Literal["service_not_provided", "quality", "overcharge", "cancellation", "other"]
    description: str = Field(min_length=10, max_length=4000)
    claimed_amount: int = Field(gt=0, description="Integer rials")


class DisputeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    booking_id: uuid.UUID
    opened_by_side: str
    agency_id: uuid.UUID | None
    supplier_id: uuid.UUID
    reason: str
    description: str
    claimed_amount: int
    currency: str
    status: str
    supplier_response: str | None
    supplier_responded_at: datetime | None
    decision_amount: int | None
    decision_note: str | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    side: str
    note: str | None
    file_name: str | None
    content_type: str | None
    size_bytes: int | None
    created_at: datetime


class DisputeDetailOut(DisputeOut):
    evidence: list[EvidenceOut]
    booking_reference: str | None = None
    refundable: int | None = None


class SupplierResponseIn(BaseModel):
    response: str = Field(min_length=5, max_length=4000)


class DecisionIn(BaseModel):
    version: int
    outcome: Literal["refund", "rejected"]
    amount: int | None = Field(default=None, gt=0)
    note: str = Field(min_length=5, max_length=4000)
