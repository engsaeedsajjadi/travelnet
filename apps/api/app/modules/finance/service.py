"""Finance flows (ADR-016).

Money map (all amounts integer minor units, one balanced journal entry per business event):

* wallet top-up verified       Dr gateway_clearing      Cr agency wallet
* booking paid from wallet     Dr agency wallet         Cr unearned
* booking paid via gateway     Dr gateway_clearing      Cr unearned
* booking confirmed AND paid   Dr unearned (total)      Cr supplier payable (net)
  ("recognition")                                       Cr commission revenue (contract bps)
                                                        Cr agency wallet (partnership bps)
* booking closed while paid    reverse the recognised shares in proportion to the refund
                               (or release unearned), Cr agency wallet / refunds_payable
* gateway refund executed      Dr refunds_payable       Cr gateway_clearing
* PSP settles to our bank      Dr bank                  Cr gateway_clearing
* supplier payout recorded     Dr supplier payable      Cr bank

A payment never changes a booking's status; only its ``payment_status``.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, insert, or_, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.db import platform_scope
from app.core.errors import AppError, Conflict, InvalidState, NotFound
from app.integrations.payments.base import (
    PaymentGatewayError,
    PaymentStatus,
    get_payment_gateway,
)
from app.modules.bookings.models import Booking, BookingEvent, BookingItem
from app.modules.finance import ledger
from app.modules.finance.ledger import Line
from app.modules.finance.models import (
    JournalEntry,
    JournalLine,
    LedgerAccount,
    Payment,
    Refund,
    SupplierPayout,
)
from app.modules.identity.service import ClientInfo
from app.modules.marketplace.models import Partnership
from app.modules.marketplace.service import notify
from app.modules.suppliers.models import SupplierContract

TEHRAN = ZoneInfo("Asia/Tehran")
PAYABLE_STATUSES = ("pending_supplier", "confirmed")


def _now() -> datetime:
    return datetime.now(UTC)


def _sandbox() -> bool:
    return get_settings().payment_gateway == "sandbox"


# ---------------------------------------------------------------- commission snapshot


def commission_terms(
    db: Session, supplier_id: uuid.UUID, agency_id: uuid.UUID | None
) -> tuple[int, int, int]:
    """(platform bps, agency bps, settlement days) to snapshot on a new booking.

    Platform commission and settlement days come from the supplier's active TravelNet
    contract; the agency commission from an active partnership (B2B only). Read in platform
    context because the booking party may not see the other side's agreements.
    """
    today = datetime.now(TEHRAN).date()
    with platform_scope(db):
        contract = db.execute(
            select(SupplierContract.commission_bps, SupplierContract.settlement_days)
            .where(
                SupplierContract.supplier_id == supplier_id,
                SupplierContract.status == "active",
                SupplierContract.valid_from <= today,
                or_(SupplierContract.valid_to.is_(None), SupplierContract.valid_to >= today),
            )
            .order_by(SupplierContract.valid_from.desc())
            .limit(1)
        ).one_or_none()
        agency_bps = 0
        if agency_id is not None:
            agency_bps = (
                db.execute(
                    select(Partnership.commission_bps).where(
                        Partnership.agency_id == agency_id,
                        Partnership.supplier_id == supplier_id,
                        Partnership.status == "active",
                    )
                ).scalar_one_or_none()
                or 0
            )
    platform_bps = contract.commission_bps if contract else 0
    days = contract.settlement_days if contract else 7
    return platform_bps, min(agency_bps, 10_000 - platform_bps), days


# ---------------------------------------------------------------- helpers


def _booking_event(
    db: Session, b: Booking, side: str, actor: uuid.UUID | None, note: str, data: dict[str, Any]
) -> None:
    db.execute(
        insert(BookingEvent).values(
            id=uuid.uuid4(),
            booking_id=b.id,
            from_status=b.status,
            to_status=b.status,
            actor_side=side,
            actor_user_id=actor,
            note=note,
            data=data,
        )
    )


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID | None,
    *,
    agency_id: uuid.UUID | None = None,
    target_type: str,
    target_id: uuid.UUID,
    client: ClientInfo | None = None,
    **data: Any,
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        agency_id=agency_id,
        category="finance",
        target_type=target_type,
        target_id=target_id,
        data=data,
        request_id=client.request_id if client else None,
        ip=client.ip if client else None,
    )


def _lock_booking(db: Session, booking_id: uuid.UUID, **owner: uuid.UUID) -> Booking:
    stmt = select(Booking).where(Booking.id == booking_id)
    for col, value in owner.items():
        stmt = stmt.where(getattr(Booking, col) == value)
    b = db.execute(stmt.with_for_update()).scalar_one_or_none()
    if b is None:
        raise NotFound("Booking not found", code="booking_not_found")
    return b


def _assert_payable(b: Booking) -> None:
    if b.status not in PAYABLE_STATUSES:
        raise InvalidState("This booking can not be paid", details={"status": b.status})
    if b.status == "pending_supplier" and b.hold_expires_at and b.hold_expires_at <= _now():
        raise InvalidState("The confirmation window has passed", code="hold_expired")
    if b.payment_status != "unpaid":
        raise Conflict("This booking is already paid", code="already_paid")
    if b.total_amount <= 0:
        raise InvalidState("Nothing to pay", code="nothing_to_pay")


def _mark_paid(db: Session, b: Booking, method: str, side: str, actor: uuid.UUID | None) -> None:
    b.paid_amount = b.total_amount
    b.payment_status = "paid"
    b.payment_method = method
    db.flush()
    _booking_event(
        db,
        b,
        side,
        actor,
        "پرداخت شد" + (" (از کیف پول)" if method == "wallet" else " (درگاه پرداخت)"),
        {"payment": method, "amount": b.total_amount},
    )


# ---------------------------------------------------------------- recognition


def recognize(db: Session, b: Booking, actor: uuid.UUID | None = None) -> None:
    """Move a confirmed AND paid booking's money from unearned to the parties' accounts."""
    if b.recognized_at is not None or b.status != "confirmed" or b.payment_status != "paid":
        return
    total = b.total_amount
    platform_part = total * b.platform_commission_bps // 10_000
    agency_part = total * b.agency_commission_bps // 10_000 if b.agency_id else 0
    net = total - platform_part - agency_part
    cur = b.currency
    lines = [
        Line(ledger.platform_account(db, "unearned", cur), debit=total),
        Line(ledger.supplier_payable(db, b.supplier_id, cur), credit=net),
        Line(ledger.platform_account(db, "commission_revenue", cur), credit=platform_part),
    ]
    if agency_part and b.agency_id:
        lines.append(Line(ledger.agency_wallet(db, b.agency_id, cur), credit=agency_part))
    ledger.post(
        db,
        kind="recognition",
        source_key=f"recognize:{b.id}",
        memo=f"تسهیم وجه رزرو {b.reference}",
        lines=lines,
        currency=cur,
        booking_id=b.id,
        actor=actor,
        is_sandbox=_sandbox(),
    )
    b.recognized_at = _now()
    b.supplier_net = net
    b.platform_commission = platform_part
    b.agency_commission = agency_part
    db.flush()


def on_booking_confirmed(db: Session, b: Booking, actor: uuid.UUID | None) -> None:
    recognize(db, b, actor)


def on_booking_closed(db: Session, b: Booking, actor: uuid.UUID | None, side: str) -> None:
    """Refund what is due after a paid booking was cancelled, rejected or expired."""
    if b.paid_amount <= 0 or b.refunded_amount > 0:
        return
    cur = b.currency
    penalty = min(b.cancellation_penalty or 0, b.paid_amount) if b.recognized_at else 0
    refund = b.paid_amount - penalty
    if refund <= 0:
        return
    if b.agency_id is not None:
        dest = ledger.agency_wallet(db, b.agency_id, cur)
        method = "wallet"
    else:
        dest = ledger.platform_account(db, "refunds_payable", cur)
        method = "gateway"
    if b.recognized_at is not None:
        platform_back = (b.platform_commission or 0) * refund // b.total_amount
        agency_back = (b.agency_commission or 0) * refund // b.total_amount
        supplier_back = refund - platform_back - agency_back
        lines = [
            Line(ledger.supplier_payable(db, b.supplier_id, cur), debit=supplier_back),
            Line(ledger.platform_account(db, "commission_revenue", cur), debit=platform_back),
            Line(dest, credit=refund),
        ]
        if agency_back and b.agency_id:
            lines.append(Line(ledger.agency_wallet(db, b.agency_id, cur), debit=agency_back))
    else:
        lines = [
            Line(ledger.platform_account(db, "unearned", cur), debit=refund),
            Line(dest, credit=refund),
        ]
    ledger.post(
        db,
        kind="booking_refund",
        source_key=f"close:{b.id}",
        memo=f"بازگشت وجه رزرو {b.reference}",
        lines=lines,
        currency=cur,
        booking_id=b.id,
        actor=actor,
        is_sandbox=_sandbox(),
    )
    payment_id = None
    if method == "gateway":
        payment_id = db.execute(
            select(Payment.id).where(Payment.booking_id == b.id, Payment.status == "succeeded")
        ).scalar_one_or_none()
    with platform_scope(db):
        db.add(
            Refund(
                id=uuid.uuid4(),
                booking_id=b.id,
                payment_id=payment_id,
                agency_id=b.agency_id,
                user_id=b.customer_user_id,
                reason_key="close",
                method=method,
                amount=refund,
                currency=cur,
                status="succeeded" if method == "wallet" else "pending",
                completed_at=_now() if method == "wallet" else None,
            )
        )
        db.flush()
    b.refunded_amount = refund
    b.payment_status = "refunded" if refund == b.paid_amount else "partially_refunded"
    db.flush()
    _booking_event(
        db,
        b,
        side,
        actor,
        "بازگشت وجه به کیف پول" if method == "wallet" else "بازگشت وجه از طریق درگاه در صف اجرا",
        {"refund": refund, "penalty": penalty, "method": method},
    )


# ---------------------------------------------------------------- wallet


def wallet_summary(db: Session, agency_id: uuid.UUID, currency: str = "IRR") -> dict[str, Any]:
    acc = ledger.find_account(db, f"agency:{agency_id}:wallet:{currency}")
    bal = ledger.balance(db, acc) if acc else 0
    limit = acc.credit_limit if acc else 0
    return {
        "account_id": acc.id if acc else None,
        "currency": currency,
        "balance": bal,
        "credit_limit": limit,
        "available": bal + limit,
        "is_sandbox": _sandbox(),
    }


def pay_from_wallet(
    db: Session,
    agency_id: uuid.UUID,
    actor: uuid.UUID,
    booking_id: uuid.UUID,
    client: ClientInfo,
) -> Booking:
    b = _lock_booking(db, booking_id, agency_id=agency_id)
    _assert_payable(b)
    cur = b.currency
    ledger.post(
        db,
        kind="booking_payment",
        source_key=f"booking-pay:{b.id}",
        memo=f"پرداخت رزرو {b.reference} از کیف پول",
        lines=[
            Line(ledger.agency_wallet(db, agency_id, cur), debit=b.total_amount),
            Line(ledger.platform_account(db, "unearned", cur), credit=b.total_amount),
        ],
        currency=cur,
        booking_id=b.id,
        actor=actor,
        is_sandbox=_sandbox(),
    )
    _mark_paid(db, b, "wallet", "agency", actor)
    recognize(db, b, actor)
    _audit(
        db,
        "finance.booking.paid",
        actor,
        agency_id=agency_id,
        target_type="booking",
        target_id=b.id,
        client=client,
        method="wallet",
        amount=b.total_amount,
    )
    return b


# ---------------------------------------------------------------- gateway payments


def _callback_url() -> str:
    s = get_settings()
    return f"{s.payment_callback_base_url.rstrip('/')}{s.api_prefix}/payments/callback"


def start_payment(
    db: Session,
    *,
    purpose: str,
    payer: uuid.UUID,
    agency_id: uuid.UUID | None,
    booking: Booking | None,
    amount: int,
    currency: str,
    idem_key: str,
    description: str,
    client: ClientInfo,
    supplier_id: uuid.UUID | None = None,
    invoice_id: uuid.UUID | None = None,
) -> tuple[Payment, str, bool]:
    """Create a gateway payment and return (payment, redirect_url, created)."""
    existing = db.execute(
        select(Payment).where(Payment.created_by == payer, Payment.idempotency_key == idem_key)
    ).scalar_one_or_none()
    try:
        gw = get_payment_gateway()
    except PaymentGatewayError as exc:
        raise AppError(str(exc), code="payment_unavailable", status_code=503) from exc
    if existing is not None:
        same = (
            existing.purpose == purpose
            and existing.amount == amount
            and existing.booking_id == (booking.id if booking else None)
            and existing.subscription_invoice_id == invoice_id
        )
        if not same:
            raise Conflict(
                "This Idempotency-Key was already used with a different request",
                code="idempotency_conflict",
            )
        if existing.status != "pending":
            return existing, "", False
        init = gw.initiate(
            order_ref=existing.reference,
            amount=existing.amount,
            currency=existing.currency,
            callback_url=_callback_url(),
            description=description,
        )
        return existing, init.redirect_url, False

    reference = "PAY-" + secrets.token_hex(5).upper()
    try:
        init = gw.initiate(
            order_ref=reference,
            amount=amount,
            currency=currency,
            callback_url=_callback_url(),
            description=description,
        )
    except PaymentGatewayError as exc:
        raise AppError(str(exc), code="payment_unavailable", status_code=503) from exc
    p = Payment(
        id=uuid.uuid4(),
        reference=reference,
        purpose=purpose,
        agency_id=agency_id,
        user_id=payer,
        booking_id=booking.id if booking else None,
        supplier_id=supplier_id,
        subscription_invoice_id=invoice_id,
        amount=amount,
        currency=currency,
        gateway=init.gateway,
        gateway_ref=init.gateway_ref,
        is_sandbox=init.is_sandbox,
        idempotency_key=idem_key,
        created_by=payer,
    )
    db.add(p)
    db.flush()
    _audit(
        db,
        "finance.payment.started",
        payer,
        agency_id=agency_id,
        target_type="payment",
        target_id=p.id,
        client=client,
        purpose=purpose,
        amount=amount,
        sandbox=init.is_sandbox,
    )
    return p, init.redirect_url, True


def start_topup(
    db: Session, agency_id: uuid.UUID, payer: uuid.UUID, amount: int, key: str, client: ClientInfo
) -> tuple[Payment, str, bool]:
    return start_payment(
        db,
        purpose="wallet_topup",
        payer=payer,
        agency_id=agency_id,
        booking=None,
        amount=amount,
        currency="IRR",
        idem_key=key,
        description="شارژ کیف پول آژانس در تراول‌نت",
        client=client,
    )


def start_booking_payment(
    db: Session,
    *,
    booking_id: uuid.UUID,
    payer: uuid.UUID,
    agency_id: uuid.UUID | None,
    key: str,
    client: ClientInfo,
) -> tuple[Payment, str, bool]:
    owner = {"agency_id": agency_id} if agency_id else {"customer_user_id": payer}
    b = _lock_booking(db, booking_id, **owner)
    replay = db.execute(
        select(Payment.id).where(Payment.created_by == payer, Payment.idempotency_key == key)
    ).scalar_one_or_none()
    if replay is None:
        _assert_payable(b)
    return start_payment(
        db,
        purpose="booking",
        payer=payer,
        agency_id=agency_id,
        booking=b,
        amount=b.total_amount,
        currency=b.currency,
        idem_key=key,
        description=f"پرداخت رزرو {b.reference}",
        client=client,
    )


def complete_payment(db: Session, payment_id: uuid.UUID) -> Payment:
    """Verify with the gateway (server side) and post the money exactly once.

    Safe to call repeatedly and concurrently (gateway callback, user retry, reconciliation):
    the payment row is locked and only a ``pending`` payment is processed.
    """
    with platform_scope(db):
        p = db.execute(
            select(Payment).where(Payment.id == payment_id).with_for_update()
        ).scalar_one_or_none()
        if p is None:
            raise NotFound("Payment not found", code="payment_not_found")
        if p.status != "pending":
            return p
        gw = get_payment_gateway()
        if gw.name != p.gateway:
            raise AppError("Payment gateway changed", code="payment_unavailable", status_code=503)
        try:
            v = gw.verify(gateway_ref=p.gateway_ref, amount=p.amount, currency=p.currency)
        except PaymentGatewayError as exc:
            raise AppError(str(exc), code="payment_unavailable", status_code=503) from exc
        if v.status == PaymentStatus.PENDING:
            return p
        p.verified_at = _now()
        if v.status != PaymentStatus.SUCCEEDED:
            p.status = "failed" if v.status == PaymentStatus.FAILED else "cancelled"
            p.failure_reason = "gateway reported " + str(v.status)
            db.flush()
            _audit(
                db,
                "finance.payment.failed",
                None,
                agency_id=p.agency_id,
                target_type="payment",
                target_id=p.id,
                status=p.status,
            )
            return p
        p.status = "succeeded"
        p.tracking_code = v.tracking_code
        db.flush()
        _post_succeeded(db, p)
        _audit(
            db,
            "finance.payment.succeeded",
            None,
            agency_id=p.agency_id,
            target_type="payment",
            target_id=p.id,
            amount=p.amount,
            tracking_code=p.tracking_code,
            sandbox=p.is_sandbox,
        )
        return p


def _post_succeeded(db: Session, p: Payment) -> None:
    cur = p.currency
    clearing = ledger.platform_account(db, "gateway_clearing", cur)
    if p.purpose == "wallet_topup":
        assert p.agency_id is not None
        ledger.post(
            db,
            kind="wallet_topup",
            source_key=f"payment:{p.id}",
            memo=f"شارژ کیف پول ({p.reference})",
            lines=[
                Line(clearing, debit=p.amount),
                Line(ledger.agency_wallet(db, p.agency_id, cur), credit=p.amount),
            ],
            currency=cur,
            payment_id=p.id,
            is_sandbox=p.is_sandbox,
        )
        if p.agency_id:
            notify(
                db,
                "finance.topup",
                "کیف پول شارژ شد",
                agency_id=p.agency_id,
                link="/finance",
                data={"payment_id": p.id, "amount": p.amount},
            )
        return
    if p.purpose == "subscription":
        from app.modules.subscriptions import service as subscriptions  # noqa: PLC0415

        subscriptions.on_gateway_payment(db, p)
        return

    assert p.booking_id is not None
    b = db.execute(select(Booking).where(Booking.id == p.booking_id).with_for_update()).scalar_one()
    payable = (
        b.status in PAYABLE_STATUSES
        and b.payment_status == "unpaid"
        and b.total_amount == p.amount
        and b.currency == cur
    )
    if payable:
        ledger.post(
            db,
            kind="booking_payment",
            source_key=f"payment:{p.id}",
            memo=f"پرداخت رزرو {b.reference} از درگاه ({p.reference})",
            lines=[
                Line(clearing, debit=p.amount),
                Line(ledger.platform_account(db, "unearned", cur), credit=p.amount),
            ],
            currency=cur,
            booking_id=b.id,
            payment_id=p.id,
            is_sandbox=p.is_sandbox,
        )
        _mark_paid(db, b, "gateway", "agency" if b.agency_id else "customer", p.user_id)
        recognize(db, b, p.user_id)
        return

    # Paid twice, or the booking closed while the payer was on the gateway page: the money
    # is not kept against the booking. Agencies get it in their wallet; customers a refund.
    if b.agency_id is not None:
        dest = ledger.agency_wallet(db, b.agency_id, cur)
    else:
        dest = ledger.platform_account(db, "refunds_payable", cur)
    ledger.post(
        db,
        kind="overpayment",
        source_key=f"payment:{p.id}",
        memo=f"وجه اضافه برای رزرو {b.reference} ({p.reference})",
        lines=[Line(clearing, debit=p.amount), Line(dest, credit=p.amount)],
        currency=cur,
        booking_id=b.id,
        payment_id=p.id,
        is_sandbox=p.is_sandbox,
    )
    db.add(
        Refund(
            id=uuid.uuid4(),
            booking_id=b.id,
            payment_id=p.id,
            agency_id=b.agency_id,
            user_id=b.customer_user_id,
            reason_key=f"overpay:{p.id}",
            method="wallet" if b.agency_id else "gateway",
            amount=p.amount,
            currency=cur,
            status="succeeded" if b.agency_id else "pending",
            completed_at=_now() if b.agency_id else None,
        )
    )
    db.flush()


def payment_return_url(p: Payment) -> str:
    s = get_settings()
    if p.purpose == "subscription":
        base = f"{s.agency_app_url.rstrip('/')}"
        page = "/supplier/subscription" if p.supplier_id else "/subscription"
        return f"{base}{page}?payment={p.id}"
    if p.purpose == "wallet_topup":
        return f"{s.agency_app_url.rstrip('/')}/finance?payment={p.id}"
    if p.agency_id is not None:
        return f"{s.agency_app_url.rstrip('/')}/bookings/{p.booking_id}?payment={p.id}"
    return f"{s.web_app_url.rstrip('/')}/account/bookings/{p.booking_id}?payment={p.id}"


def find_payment_by_gateway_ref(db: Session, gateway_ref: str) -> Payment:
    with platform_scope(db):
        p = db.execute(
            select(Payment).where(Payment.gateway_ref == gateway_ref)
        ).scalar_one_or_none()
    if p is None:
        raise NotFound("Payment not found", code="payment_not_found")
    return p


# ---------------------------------------------------------------- refunds via gateway


def process_refund(refund_id: uuid.UUID) -> Refund:
    """Execute one pending gateway refund. Uses its own transactions: the refund is marked
    ``processing`` and committed BEFORE the gateway is called, so a crash can never send the
    same refund twice (a stuck ``processing`` refund needs a manual check)."""
    from app.core.db import DbContext, apply_context, get_sessionmaker  # noqa: PLC0415

    sm = get_sessionmaker()
    with sm() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        r = db.execute(
            select(Refund).where(Refund.id == refund_id).with_for_update()
        ).scalar_one_or_none()
        if r is None:
            raise NotFound("Refund not found", code="refund_not_found")
        if r.method != "gateway" or r.status not in ("pending", "failed"):
            return r
        r.status = "processing"
        r.attempts += 1
        p = db.get(Payment, r.payment_id)
        assert p is not None
        gateway_ref, amount, currency = p.gateway_ref, r.amount, r.currency
    error: str | None = None
    tracking: str | None = None
    try:
        v = get_payment_gateway().refund(gateway_ref=gateway_ref, amount=amount, currency=currency)
        tracking = v.tracking_code
    except PaymentGatewayError as exc:
        error = str(exc)[:300]
    with sm() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        r = db.execute(select(Refund).where(Refund.id == refund_id).with_for_update()).scalar_one()
        if error is not None:
            r.status = "failed"
            r.last_error = error
        else:
            ledger.post(
                db,
                kind="gateway_refund",
                source_key=f"refund:{r.id}",
                memo="بازپرداخت از طریق درگاه",
                lines=[
                    Line(ledger.platform_account(db, "refunds_payable", currency), debit=amount),
                    Line(ledger.platform_account(db, "gateway_clearing", currency), credit=amount),
                ],
                currency=currency,
                booking_id=r.booking_id,
                payment_id=r.payment_id,
                is_sandbox=_sandbox(),
            )
            r.status = "succeeded"
            r.tracking_code = tracking
            r.completed_at = _now()
        db.flush()
        _audit(
            db,
            "finance.refund." + r.status,
            None,
            agency_id=r.agency_id,
            target_type="refund",
            target_id=r.id,
            amount=r.amount,
            error=error,
        )
        db.expunge(r)
        return r


def pending_refund_ids(db: Session, limit: int = 100) -> list[uuid.UUID]:
    with platform_scope(db):
        return list(
            db.execute(
                select(Refund.id)
                .where(Refund.method == "gateway", Refund.status == "pending")
                .order_by(Refund.created_at)
                .limit(limit)
            ).scalars()
        )


# ---------------------------------------------------------------- settlements & payouts


def record_psp_settlement(
    db: Session,
    actor: uuid.UUID,
    amount: int,
    bank_reference: str,
    settled_on: date,
    client: ClientInfo,
    currency: str = "IRR",
) -> JournalEntry:
    clearing = ledger.platform_account(db, "gateway_clearing", currency)
    ledger.lock(db, clearing)
    with platform_scope(db):
        dup = db.execute(
            select(JournalEntry.id).where(JournalEntry.source_key == f"psp:{bank_reference}")
        ).scalar_one_or_none()
    if dup is not None:
        raise Conflict("This bank reference was already recorded", code="duplicate_reference")
    if amount > ledger.balance(db, clearing):
        raise InvalidState("Amount is more than the gateway owes TravelNet", code="exceeds_balance")
    entry = ledger.post(
        db,
        kind="psp_settlement",
        source_key=f"psp:{bank_reference}",
        memo=f"تسویه درگاه به حساب بانکی ({bank_reference}، {settled_on.isoformat()})",
        lines=[
            Line(ledger.platform_account(db, "bank", currency), debit=amount),
            Line(clearing, credit=amount),
        ],
        currency=currency,
        actor=actor,
        is_sandbox=_sandbox(),
    )
    _audit(
        db,
        "finance.psp_settlement.recorded",
        actor,
        target_type="journal_entry",
        target_id=entry.id,
        client=client,
        amount=amount,
        bank_reference=bank_reference,
    )
    return entry


def supplier_position(db: Session, supplier_id: uuid.UUID, currency: str = "IRR") -> dict[str, Any]:
    """Payable balance and how much of it is due (service ended + settlement days)."""
    acc = ledger.find_account(db, f"supplier:{supplier_id}:payable:{currency}")
    if acc is None:
        with platform_scope(db):
            acc = db.execute(
                select(LedgerAccount).where(
                    LedgerAccount.code == f"supplier:{supplier_id}:payable:{currency}"
                )
            ).scalar_one_or_none()
    bal = ledger.balance(db, acc) if acc else 0
    today = datetime.now(TEHRAN).date()
    last_day = (
        select(BookingItem.booking_id, func.max(BookingItem.service_date).label("last_day"))
        .group_by(BookingItem.booking_id)
        .subquery()
    )
    with platform_scope(db):
        rows = db.execute(
            select(Booking.supplier_net, Booking.settlement_days, last_day.c.last_day)
            .join(last_day, last_day.c.booking_id == Booking.id)
            .where(
                Booking.supplier_id == supplier_id,
                Booking.currency == currency,
                Booking.status == "confirmed",
                Booking.recognized_at.is_not(None),
            )
        ).all()
        paid_out = db.execute(
            select(func.coalesce(func.sum(SupplierPayout.amount), 0)).where(
                SupplierPayout.supplier_id == supplier_id, SupplierPayout.currency == currency
            )
        ).scalar_one()
    not_due = sum(
        int(r.supplier_net or 0)
        for r in rows
        if r.last_day + timedelta(days=int(r.settlement_days)) > today
    )
    return {
        "currency": currency,
        "balance": bal,
        "not_yet_due": not_due,
        "available": max(bal - not_due, 0),
        "paid_out": int(paid_out),
        "is_sandbox": _sandbox(),
    }


def record_payout(
    db: Session,
    actor: uuid.UUID,
    supplier_id: uuid.UUID,
    amount: int,
    bank_reference: str,
    paid_on: date,
    note: str | None,
    client: ClientInfo,
    currency: str = "IRR",
) -> SupplierPayout:
    payable = ledger.supplier_payable(db, supplier_id, currency)
    ledger.lock(db, payable)
    with platform_scope(db):
        dup = db.execute(
            select(SupplierPayout.id).where(SupplierPayout.bank_reference == bank_reference)
        ).scalar_one_or_none()
    if dup is not None:
        raise Conflict("This bank reference was already recorded", code="duplicate_reference")
    pos = supplier_position(db, supplier_id, currency)
    if amount > pos["available"]:
        raise InvalidState(
            "Amount is more than is due to the supplier",
            code="exceeds_balance",
            details={"available": pos["available"]},
        )
    entry = ledger.post(
        db,
        kind="supplier_payout",
        source_key=f"payout:{bank_reference}",
        memo=f"واریز به تأمین‌کننده ({bank_reference})",
        lines=[
            Line(payable, debit=amount),
            Line(ledger.platform_account(db, "bank", currency), credit=amount),
        ],
        currency=currency,
        actor=actor,
        is_sandbox=_sandbox(),
    )
    with platform_scope(db):
        payout = SupplierPayout(
            id=uuid.uuid4(),
            supplier_id=supplier_id,
            amount=amount,
            currency=currency,
            bank_reference=bank_reference,
            paid_on=paid_on,
            note=note,
            journal_entry_id=entry.id,
            created_by=actor,
        )
        db.add(payout)
        db.flush()
        notify(
            db,
            "finance.payout",
            "واریز تسویه ثبت شد",
            supplier_id=supplier_id,
            link="/supplier/finance",
            data={"amount": amount},
        )
    _audit(
        db,
        "finance.payout.recorded",
        actor,
        target_type="supplier",
        target_id=supplier_id,
        client=client,
        amount=amount,
        bank_reference=bank_reference,
    )
    return payout


def set_credit_limit(
    db: Session,
    actor: uuid.UUID,
    agency_id: uuid.UUID,
    limit: int,
    reason: str,
    client: ClientInfo,
    currency: str = "IRR",
) -> dict[str, Any]:
    acc = ledger.agency_wallet(db, agency_id, currency)
    before = acc.credit_limit
    with platform_scope(db):
        acc.credit_limit = limit
        db.flush()
    _audit(
        db,
        "finance.credit_limit.changed",
        actor,
        agency_id=agency_id,
        target_type="agency",
        target_id=agency_id,
        client=client,
        before=before,
        after=limit,
        reason=reason,
    )
    return wallet_summary(db, agency_id, currency)


# ---------------------------------------------------------------- statements


def account_lines(
    db: Session, account: LedgerAccount, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    """Lines of one account, newest first, with the signed effect on its balance."""
    base = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.account_id == account.id)
    )
    total = db.execute(
        select(func.count()).select_from(JournalLine).where(JournalLine.account_id == account.id)
    ).scalar_one()
    rows = db.execute(
        base.order_by(JournalLine.created_at.desc(), JournalLine.id).offset(offset).limit(limit)
    ).all()
    out = []
    for line, entry in rows:
        amount = (
            line.credit - line.debit
            if account.normal_side == "credit"
            else line.debit - line.credit
        )
        out.append(
            {
                "id": line.id,
                "entry_reference": entry.reference,
                "kind": entry.kind,
                "memo": entry.memo,
                "booking_id": entry.booking_id,
                "amount": amount,
                "currency": entry.currency,
                "is_sandbox": entry.is_sandbox,
                "created_at": line.created_at,
            }
        )
    return out, int(total)


def overview(db: Session) -> dict[str, Any]:
    """Platform books: account balances by type and the trial balance check."""
    with platform_scope(db):
        rows = db.execute(
            select(
                LedgerAccount.code,
                LedgerAccount.name_fa,
                LedgerAccount.owner,
                LedgerAccount.normal_side,
                LedgerAccount.currency,
                func.coalesce(func.sum(JournalLine.debit), 0).label("d"),
                func.coalesce(func.sum(JournalLine.credit), 0).label("c"),
            )
            .outerjoin(JournalLine, JournalLine.account_id == LedgerAccount.id)
            .group_by(LedgerAccount.id)
        ).all()
        refunds = dict(
            db.execute(
                select(Refund.status, func.count())
                .where(Refund.method == "gateway")
                .group_by(Refund.status)
            ).all()
        )
    platform = []
    agency_wallets = supplier_payables = 0
    total_d = total_c = 0
    for r in rows:
        bal = int(r.c - r.d) if r.normal_side == "credit" else int(r.d - r.c)
        total_d += int(r.d)
        total_c += int(r.c)
        if r.owner == "platform":
            platform.append(
                {
                    "code": r.code.split(":")[1],
                    "name_fa": r.name_fa,
                    "currency": r.currency,
                    "balance": bal,
                }
            )
        elif r.owner == "agency":
            agency_wallets += bal
        else:
            supplier_payables += bal
    return {
        "platform_accounts": sorted(platform, key=lambda x: x["code"]),
        "agency_wallets_total": agency_wallets,
        "supplier_payables_total": supplier_payables,
        "total_debit": total_d,
        "total_credit": total_c,
        "balanced": total_d == total_c,
        "refunds_pending": int(refunds.get("pending", 0)),
        "refunds_processing": int(refunds.get("processing", 0)),
        "refunds_failed": int(refunds.get("failed", 0)),
        "is_sandbox": _sandbox(),
    }


def list_payments(
    db: Session, owner: dict[str, uuid.UUID | None], status: str | None, offset: int, limit: int
) -> tuple[list[Payment], int]:
    stmt = select(Payment)
    for col, value in owner.items():
        stmt = stmt.where(
            getattr(Payment, col).is_(None) if value is None else getattr(Payment, col) == value
        )
    if status:
        stmt = stmt.where(Payment.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Payment.created_at.desc()).offset(offset).limit(limit))
    return list(rows.scalars()), int(total)


def list_refunds(
    db: Session, status: str | None, offset: int, limit: int
) -> tuple[list[Refund], int]:
    stmt = select(Refund)
    if status:
        stmt = stmt.where(Refund.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Refund.created_at.desc()).offset(offset).limit(limit))
    return list(rows.scalars()), int(total)


def list_payouts(
    db: Session, supplier_id: uuid.UUID | None, offset: int, limit: int
) -> tuple[list[SupplierPayout], int]:
    stmt = select(SupplierPayout)
    if supplier_id:
        stmt = stmt.where(SupplierPayout.supplier_id == supplier_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(SupplierPayout.created_at.desc()).offset(offset).limit(limit))
    return list(rows.scalars()), int(total)


def list_entries(db: Session, offset: int, limit: int) -> tuple[list[dict[str, Any]], int]:
    total = db.execute(select(func.count()).select_from(JournalEntry)).scalar_one()
    entries = list(
        db.execute(
            select(JournalEntry)
            .order_by(JournalEntry.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).scalars()
    )
    ids = [e.id for e in entries]
    lines = (
        db.execute(
            select(JournalLine, LedgerAccount.code, LedgerAccount.name_fa)
            .join(LedgerAccount, LedgerAccount.id == JournalLine.account_id)
            .where(JournalLine.entry_id.in_(ids))
            .order_by(JournalLine.credit, JournalLine.debit.desc())
        ).all()
        if ids
        else []
    )
    by_entry: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for line, code, name in lines:
        by_entry.setdefault(line.entry_id, []).append(
            {"account": code, "name_fa": name, "debit": line.debit, "credit": line.credit}
        )
    out = [
        {
            "id": e.id,
            "reference": e.reference,
            "kind": e.kind,
            "memo": e.memo,
            "booking_id": e.booking_id,
            "currency": e.currency,
            "is_sandbox": e.is_sandbox,
            "created_at": e.created_at,
            "lines": by_entry.get(e.id, []),
        }
        for e in entries
    ]
    return out, int(total)


def supplier_positions(db: Session) -> list[dict[str, Any]]:
    from app.modules.suppliers.models import Supplier  # noqa: PLC0415

    with platform_scope(db):
        sups = db.execute(
            select(Supplier.id, Supplier.name_fa).where(
                Supplier.id.in_(
                    select(LedgerAccount.supplier_id).where(and_(LedgerAccount.owner == "supplier"))
                )
            )
        ).all()
    return [
        {"supplier_id": s.id, "name_fa": s.name_fa, **supplier_position(db, s.id)} for s in sups
    ]
