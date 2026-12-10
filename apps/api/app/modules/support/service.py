"""Support tickets and booking disputes (ADR-017).

Requesters are agencies, suppliers or direct customers. Every lookup is filtered by the
requester as well as RLS. Writes that the requester's RLS context may not perform
(status changes made on the platform's behalf, notifications to another tenant) run in
``platform_scope`` only after the caller was authorised here.
"""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.db import platform_scope
from app.core.errors import AppError, Conflict, Forbidden, InvalidState, NotFound
from app.core.storage import StoredFile
from app.modules.bookings.models import Booking
from app.modules.finance import ledger
from app.modules.finance.ledger import Line
from app.modules.finance.models import Payment, Refund
from app.modules.identity.models import User, UserPlatformRole
from app.modules.identity.service import ClientInfo
from app.modules.marketplace.service import notify
from app.modules.support.models import Dispute, DisputeEvidence, SupportMessage, SupportTicket

OPEN_DISPUTE = ("open", "under_review")
DISPUTABLE = ("confirmed", "cancelled")


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Requester:
    """Who is acting on the requester side of a ticket or dispute."""

    side: str  # agency | supplier | customer
    user_id: uuid.UUID
    agency_id: uuid.UUID | None = None
    supplier_id: uuid.UUID | None = None


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID,
    target_type: str,
    target_id: uuid.UUID,
    *,
    agency_id: uuid.UUID | None = None,
    client: ClientInfo | None = None,
    **data: Any,
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        agency_id=agency_id,
        category="support",
        target_type=target_type,
        target_id=target_id,
        data=data,
        request_id=client.request_id if client else None,
        ip=client.ip if client else None,
    )


def _notify_requester(
    db: Session, row: Any, kind: str, title: str, link: str, *, user_id: uuid.UUID | None = None
) -> None:
    """Notify the tenant (or the customer) on the requester side."""
    with platform_scope(db):
        if row.agency_id:
            notify(db, kind, title, agency_id=row.agency_id, link=link)
        elif getattr(row, "supplier_id", None) and getattr(row, "requester_side", "") == "supplier":
            notify(db, kind, title, supplier_id=row.supplier_id, link=link)
        elif user_id:
            _notify_user(db, user_id, kind, title, link)


def _notify_user(db: Session, user_id: uuid.UUID, kind: str, title: str, link: str) -> None:
    from sqlalchemy import insert  # noqa: PLC0415

    from app.modules.marketplace.models import Notification  # noqa: PLC0415

    db.execute(
        insert(Notification).values(
            id=uuid.uuid4(), user_id=user_id, kind=kind, title=title, link=link, data={}
        )
    )


# ================================================================ tickets


def _sla(priority: str, start: datetime) -> tuple[datetime, datetime]:
    first, resolve = get_settings().support_sla_hours[priority]
    return start + timedelta(hours=first), start + timedelta(hours=resolve)


def sla_state(t: SupportTicket, now: datetime | None = None) -> str:
    """ok | at_risk (less than a quarter of the window left) | breached | met."""
    now = now or _now()
    if t.status in ("resolved", "closed"):
        late = (t.resolved_at or t.closed_at or now) > t.resolution_due_at
        return "breached" if late else "met"
    due = t.resolution_due_at
    if t.first_responded_at is None:
        due = min(due, t.first_response_due_at)
    if now > due:
        return "breached"
    window = due - t.created_at
    return "at_risk" if due - now < window / 4 else "ok"


def _ticket_filter(r: Requester) -> Any:
    if r.side == "agency":
        return SupportTicket.agency_id == r.agency_id
    if r.side == "supplier":
        return SupportTicket.supplier_id == r.supplier_id
    return (SupportTicket.requester_side == "customer") & (SupportTicket.created_by == r.user_id)


def _visible_booking(db: Session, r: Requester, booking_id: uuid.UUID) -> Booking:
    stmt = select(Booking).where(Booking.id == booking_id)
    if r.side == "agency":
        stmt = stmt.where(Booking.agency_id == r.agency_id)
    elif r.side == "supplier":
        stmt = stmt.where(Booking.supplier_id == r.supplier_id)
    else:
        stmt = stmt.where(Booking.agency_id.is_(None), Booking.customer_user_id == r.user_id)
    b = db.execute(stmt).scalar_one_or_none()
    if b is None:
        raise NotFound("Booking not found", code="booking_not_found")
    return b


def _attach(stored: StoredFile | None) -> dict[str, Any]:
    if stored is None:
        return {}
    return {
        "storage_key": stored.key,
        "file_name": stored.file_name,
        "content_type": stored.content_type,
        "size_bytes": stored.size,
    }


def create_ticket(
    db: Session,
    r: Requester,
    data: dict[str, Any],
    stored: StoredFile | None,
    client: ClientInfo,
) -> SupportTicket:
    if data.get("booking_id"):
        _visible_booking(db, r, data["booking_id"])
    now = _now()
    first, resolve = _sla(data["priority"], now)
    t = SupportTicket(
        id=uuid.uuid4(),
        reference="TK-" + secrets.token_hex(4).upper(),
        requester_side=r.side,
        agency_id=r.agency_id if r.side == "agency" else None,
        supplier_id=r.supplier_id if r.side == "supplier" else None,
        created_by=r.user_id,
        subject=data["subject"],
        category=data["category"],
        priority=data["priority"],
        booking_id=data.get("booking_id"),
        first_response_due_at=first,
        resolution_due_at=resolve,
        last_message_at=now,
        created_at=now,
    )
    db.add(t)
    db.flush()
    db.add(
        SupportMessage(
            id=uuid.uuid4(),
            ticket_id=t.id,
            author_id=r.user_id,
            author_side="requester",
            body=data["body"],
            **_attach(stored),
        )
    )
    db.flush()
    _audit(
        db,
        "support.ticket.opened",
        r.user_id,
        "ticket",
        t.id,
        agency_id=r.agency_id,
        client=client,
        priority=t.priority,
    )
    return t


def requester_ticket(db: Session, r: Requester, ticket_id: uuid.UUID) -> SupportTicket:
    t = db.execute(
        select(SupportTicket).where(SupportTicket.id == ticket_id, _ticket_filter(r))
    ).scalar_one_or_none()
    if t is None:
        raise NotFound("Ticket not found", code="ticket_not_found")
    return t


def platform_ticket(db: Session, ticket_id: uuid.UUID) -> SupportTicket:
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise NotFound("Ticket not found", code="ticket_not_found")
    return t


def list_tickets(
    db: Session,
    r: Requester | None,
    *,
    status: str | None,
    priority: str | None = None,
    assigned_to: uuid.UUID | None = None,
    q: str | None = None,
    offset: int,
    limit: int,
) -> tuple[list[SupportTicket], int]:
    stmt = select(SupportTicket)
    if r is not None:
        stmt = stmt.where(_ticket_filter(r))
    if status == "active":
        stmt = stmt.where(SupportTicket.status.in_(("open", "awaiting_requester")))
    elif status:
        stmt = stmt.where(SupportTicket.status == status)
    if priority:
        stmt = stmt.where(SupportTicket.priority == priority)
    if assigned_to:
        stmt = stmt.where(SupportTicket.assigned_to == assigned_to)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(SupportTicket.subject.ilike(like), SupportTicket.reference.ilike(like))
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    order = (
        [SupportTicket.resolution_due_at.asc()]
        if r is None
        else [SupportTicket.last_message_at.desc()]
    )
    rows = db.execute(stmt.order_by(*order).offset(offset).limit(limit)).scalars()
    return list(rows), int(total)


def messages(db: Session, t: SupportTicket, include_internal: bool) -> list[SupportMessage]:
    stmt = select(SupportMessage).where(SupportMessage.ticket_id == t.id)
    if not include_internal:
        stmt = stmt.where(SupportMessage.internal.is_(False))
    return list(db.execute(stmt.order_by(SupportMessage.created_at)).scalars())


def requester_reply(
    db: Session,
    r: Requester,
    ticket_id: uuid.UUID,
    body: str,
    stored: StoredFile | None,
    client: ClientInfo,
) -> SupportTicket:
    t = requester_ticket(db, r, ticket_id)
    if t.status == "closed":
        raise InvalidState("This ticket is closed; open a new one", code="ticket_closed")
    now = _now()
    db.add(
        SupportMessage(
            id=uuid.uuid4(),
            ticket_id=t.id,
            author_id=r.user_id,
            author_side="requester",
            body=body,
            **_attach(stored),
        )
    )
    with platform_scope(db):
        if t.status == "resolved":
            t.resolved_at = None
            _audit(db, "support.ticket.reopened", r.user_id, "ticket", t.id, client=client)
        t.status = "open"
        t.last_message_at = now
        t.version += 1
        db.flush()
    return t


def requester_close(db: Session, r: Requester, ticket_id: uuid.UUID) -> SupportTicket:
    t = requester_ticket(db, r, ticket_id)
    if t.status == "closed":
        return t
    with platform_scope(db):
        t.status = "closed"
        t.closed_at = _now()
        t.version += 1
        db.flush()
    return t


def platform_reply(
    db: Session,
    staff: uuid.UUID,
    ticket_id: uuid.UUID,
    body: str,
    internal: bool,
    stored: StoredFile | None,
    client: ClientInfo,
) -> SupportTicket:
    t = platform_ticket(db, ticket_id)
    if t.status == "closed":
        raise InvalidState("This ticket is closed", code="ticket_closed")
    now = _now()
    db.add(
        SupportMessage(
            id=uuid.uuid4(),
            ticket_id=t.id,
            author_id=staff,
            author_side="platform",
            body=body,
            internal=internal,
            **_attach(stored),
        )
    )
    if not internal:
        t.status = "awaiting_requester"
        t.first_responded_at = t.first_responded_at or now
        t.last_message_at = now
        if t.assigned_to is None:
            t.assigned_to = staff
        _notify_requester(
            db,
            t,
            "support.reply",
            f"پاسخ پشتیبانی به تیکت {t.reference}",
            _ticket_link(t),
            user_id=t.created_by,
        )
    t.version += 1
    db.flush()
    _audit(db, "support.ticket.replied", staff, "ticket", t.id, client=client, internal=internal)
    return t


def _ticket_link(t: SupportTicket) -> str:
    if t.requester_side == "supplier":
        return f"/supplier/support/{t.id}"
    if t.requester_side == "agency":
        return f"/support/{t.id}"
    return f"/account/support/{t.id}"


def platform_update(
    db: Session, staff: uuid.UUID, ticket_id: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> SupportTicket:
    t = platform_ticket(db, ticket_id)
    if data.pop("version") != t.version:
        raise Conflict("Ticket changed meanwhile", code="stale_version")
    if "assigned_to" in data and data["assigned_to"] is not None:
        is_staff = db.execute(
            select(UserPlatformRole.user_id).where(UserPlatformRole.user_id == data["assigned_to"])
        ).first()
        if not is_staff:
            raise AppError(
                "Assignee must be platform staff", code="invalid_assignee", status_code=422
            )
        t.assigned_to = data["assigned_to"]
    if data.get("priority") and data["priority"] != t.priority:
        t.priority = data["priority"]
        t.first_response_due_at, t.resolution_due_at = _sla(t.priority, t.created_at)
    if data.get("status"):
        new = data["status"]
        if t.status == "closed":
            raise InvalidState("This ticket is closed", code="ticket_closed")
        t.status = new
        if new == "resolved":
            t.resolved_at = _now()
            _notify_requester(
                db,
                t,
                "support.resolved",
                f"تیکت {t.reference} حل شد",
                _ticket_link(t),
                user_id=t.created_by,
            )
        if new == "closed":
            t.closed_at = _now()
    t.version += 1
    db.flush()
    _audit(
        db,
        "support.ticket.updated",
        staff,
        "ticket",
        t.id,
        client=client,
        fields=sorted(k for k in data if k != "version"),
    )
    return t


def attachment(db: Session, msg_id: uuid.UUID, t: SupportTicket, platform: bool) -> SupportMessage:
    m = db.execute(
        select(SupportMessage).where(SupportMessage.id == msg_id, SupportMessage.ticket_id == t.id)
    ).scalar_one_or_none()
    if m is None or m.storage_key is None or (m.internal and not platform):
        raise NotFound("Attachment not found", code="not_found")
    return m


def users_brief(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str | None]:
    if not ids:
        return {}
    with platform_scope(db):
        return {
            i: n for i, n in db.execute(select(User.id, User.full_name).where(User.id.in_(ids)))
        }


# ================================================================ disputes


def _refundable(b: Booking) -> int:
    return b.paid_amount - b.refunded_amount


def _dispute_filter(r: Requester) -> Any:
    if r.side == "agency":
        return Dispute.agency_id == r.agency_id
    if r.side == "supplier":
        return Dispute.supplier_id == r.supplier_id
    return (Dispute.agency_id.is_(None)) & (Dispute.customer_user_id == r.user_id)


def open_dispute(
    db: Session, r: Requester, booking_id: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> Dispute:
    if r.side == "supplier":
        raise Forbidden("Only the buyer can open a dispute")
    b = _visible_booking(db, r, booking_id)
    if b.status not in DISPUTABLE or _refundable(b) <= 0:
        raise InvalidState(
            "Only a paid, confirmed or cancelled booking with money left can be disputed",
            code="not_disputable",
        )
    if data["claimed_amount"] > _refundable(b):
        raise AppError(
            "Claim is more than what was paid and not yet refunded",
            code="exceeds_balance",
            status_code=422,
            details={"refundable": _refundable(b)},
        )
    d = Dispute(
        id=uuid.uuid4(),
        reference="DS-" + secrets.token_hex(4).upper(),
        booking_id=b.id,
        opened_by_side=r.side,
        agency_id=b.agency_id,
        customer_user_id=b.customer_user_id if b.agency_id is None else None,
        supplier_id=b.supplier_id,
        opened_by=r.user_id,
        reason=data["reason"],
        description=data["description"],
        claimed_amount=data["claimed_amount"],
        currency=b.currency,
    )
    try:
        with db.begin_nested():
            db.add(d)
            db.flush()
    except IntegrityError as exc:  # unique partial index: one active dispute per booking
        raise Conflict("This booking already has an open dispute", code="dispute_exists") from exc
    with platform_scope(db):
        notify(
            db,
            "dispute.opened",
            f"اعتراض جدید به رزرو {b.reference}",
            supplier_id=b.supplier_id,
            link=f"/supplier/disputes/{d.id}",
        )
    _audit(
        db,
        "dispute.opened",
        r.user_id,
        "dispute",
        d.id,
        agency_id=b.agency_id,
        client=client,
        booking=str(b.id),
        claimed=d.claimed_amount,
    )
    return d


def requester_dispute(db: Session, r: Requester, dispute_id: uuid.UUID) -> Dispute:
    d = db.execute(
        select(Dispute).where(Dispute.id == dispute_id, _dispute_filter(r))
    ).scalar_one_or_none()
    if d is None:
        raise NotFound("Dispute not found", code="dispute_not_found")
    return d


def platform_dispute(db: Session, dispute_id: uuid.UUID) -> Dispute:
    d = db.get(Dispute, dispute_id)
    if d is None:
        raise NotFound("Dispute not found", code="dispute_not_found")
    return d


def list_disputes(
    db: Session, r: Requester | None, status: str | None, offset: int, limit: int
) -> tuple[list[Dispute], int]:
    stmt = select(Dispute)
    if r is not None:
        stmt = stmt.where(_dispute_filter(r))
    if status == "active":
        stmt = stmt.where(Dispute.status.in_(OPEN_DISPUTE))
    elif status:
        stmt = stmt.where(Dispute.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Dispute.created_at.desc()).offset(offset).limit(limit))
    return list(rows.scalars()), int(total)


def evidence(db: Session, d: Dispute) -> list[DisputeEvidence]:
    return list(
        db.execute(
            select(DisputeEvidence)
            .where(DisputeEvidence.dispute_id == d.id)
            .order_by(DisputeEvidence.created_at)
        ).scalars()
    )


def add_evidence(
    db: Session,
    d: Dispute,
    side: str,
    user_id: uuid.UUID,
    note: str | None,
    stored: StoredFile | None,
) -> DisputeEvidence:
    if d.status not in OPEN_DISPUTE:
        raise InvalidState("The dispute is closed", code="dispute_closed")
    if not note and stored is None:
        raise AppError("Add a note or a file", code="validation_error", status_code=422)
    e = DisputeEvidence(
        id=uuid.uuid4(),
        dispute_id=d.id,
        side=side,
        uploaded_by=user_id,
        note=note,
        **_attach(stored),
    )
    with platform_scope(db):
        db.add(e)
        d.updated_at = _now()
        db.flush()
    return e


def supplier_respond(
    db: Session, r: Requester, dispute_id: uuid.UUID, response: str, client: ClientInfo
) -> Dispute:
    d = requester_dispute(db, r, dispute_id)
    if d.status not in OPEN_DISPUTE:
        raise InvalidState("The dispute is closed", code="dispute_closed")
    with platform_scope(db):
        d.supplier_response = response
        d.supplier_responded_at = _now()
        d.version += 1
        db.flush()
    _audit(db, "dispute.supplier_responded", r.user_id, "dispute", d.id, client=client)
    return d


def withdraw(db: Session, r: Requester, dispute_id: uuid.UUID, client: ClientInfo) -> Dispute:
    d = requester_dispute(db, r, dispute_id)
    if r.side == "supplier":
        raise Forbidden("Only the buyer can withdraw a dispute")
    if d.status not in OPEN_DISPUTE:
        raise InvalidState("The dispute is closed", code="dispute_closed")
    with platform_scope(db):
        d.status = "withdrawn"
        d.version += 1
        db.flush()
        notify(
            db,
            "dispute.withdrawn",
            f"اعتراض {d.reference} پس گرفته شد",
            supplier_id=d.supplier_id,
            link=f"/supplier/disputes/{d.id}",
        )
    _audit(
        db, "dispute.withdrawn", r.user_id, "dispute", d.id, agency_id=d.agency_id, client=client
    )
    return d


def start_review(db: Session, staff: uuid.UUID, dispute_id: uuid.UUID) -> Dispute:
    d = platform_dispute(db, dispute_id)
    if d.status != "open":
        raise InvalidState("Only an open dispute can be taken for review")
    d.status = "under_review"
    d.version += 1
    db.flush()
    return d


def decide(
    db: Session,
    staff: uuid.UUID,
    dispute_id: uuid.UUID,
    *,
    version: int,
    outcome: str,
    amount: int | None,
    note: str,
    client: ClientInfo,
) -> Dispute:
    """Platform decision. A refund is borne by the supplier (debit of its payable, or of
    unearned funds if the booking was never recognised) and goes to the agency wallet (B2B)
    or back through the gateway (B2C)."""
    d = db.execute(
        select(Dispute).where(Dispute.id == dispute_id).with_for_update()
    ).scalar_one_or_none()
    if d is None:
        raise NotFound("Dispute not found", code="dispute_not_found")
    if d.version != version:
        raise Conflict("Dispute changed meanwhile", code="stale_version")
    if d.status not in OPEN_DISPUTE:
        raise InvalidState("The dispute is closed", code="dispute_closed")
    now = _now()
    if outcome == "rejected":
        d.status = "rejected"
    else:
        b = db.execute(
            select(Booking).where(Booking.id == d.booking_id).with_for_update()
        ).scalar_one()
        if amount is None or amount <= 0 or amount > _refundable(b):
            raise AppError(
                "Refund must be positive and at most what is left to refund",
                code="exceeds_balance",
                status_code=422,
                details={"refundable": _refundable(b)},
            )
        cur = b.currency
        source = (
            ledger.supplier_payable(db, b.supplier_id, cur)
            if b.recognized_at is not None
            else ledger.platform_account(db, "unearned", cur)
        )
        if b.agency_id is not None:
            dest = ledger.agency_wallet(db, b.agency_id, cur)
            method = "wallet"
        else:
            dest = ledger.platform_account(db, "refunds_payable", cur)
            method = "gateway"
        entry = ledger.post(
            db,
            kind="dispute_refund",
            source_key=f"dispute:{d.id}",
            memo=f"رأی اعتراض {d.reference} برای رزرو {b.reference}",
            lines=[Line(source, debit=amount), Line(dest, credit=amount)],
            currency=cur,
            booking_id=b.id,
            actor=staff,
            is_sandbox=get_settings().payment_gateway == "sandbox",
        )
        payment_id = None
        if method == "gateway":
            payment_id = db.execute(
                select(Payment.id)
                .where(Payment.booking_id == b.id, Payment.status == "succeeded")
                .order_by(Payment.verified_at)
                .limit(1)
            ).scalar_one_or_none()
        db.add(
            Refund(
                id=uuid.uuid4(),
                booking_id=b.id,
                payment_id=payment_id,
                agency_id=b.agency_id,
                user_id=b.customer_user_id,
                reason_key=f"dispute:{d.id}",
                method=method,
                amount=amount,
                currency=cur,
                status="succeeded" if method == "wallet" else "pending",
                completed_at=now if method == "wallet" else None,
            )
        )
        b.refunded_amount += amount
        b.payment_status = (
            "refunded" if b.refunded_amount == b.paid_amount else "partially_refunded"
        )
        d.status = "resolved"
        d.decision_amount = amount
        d.journal_entry_id = entry.id
    d.decision_note = note
    d.decided_by = staff
    d.decided_at = now
    d.version += 1
    db.flush()
    title = f"رأی اعتراض {d.reference} صادر شد"
    notify(
        db, "dispute.decided", title, supplier_id=d.supplier_id, link=f"/supplier/disputes/{d.id}"
    )
    if d.agency_id:
        notify(db, "dispute.decided", title, agency_id=d.agency_id, link=f"/disputes/{d.id}")
    elif d.customer_user_id:
        _notify_user(db, d.customer_user_id, "dispute.decided", title, f"/account/disputes/{d.id}")
    _audit(
        db,
        f"dispute.{d.status}",
        staff,
        "dispute",
        d.id,
        agency_id=d.agency_id,
        client=client,
        amount=amount,
    )
    return d
