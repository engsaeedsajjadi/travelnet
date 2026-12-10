"""Subscription plans, lifecycle, invoices and plan limits (ADR-017).

Lifecycle::

    subscribe ─┬─ trial available ──> trialing ──(trial ends)──> invoice ──> past_due
               ├─ free plan ────────> active (free invoice, no ledger entry)
               └─ paid plan ────────> incomplete (invoice due now)
    invoice paid ──> active for the invoice's period
    period ends ──> next invoice ──> past_due (still entitled for the grace days) ──> expired
    cancel ──> cancel_at_period_end (incomplete: cancelled at once)

``refresh`` applies due transitions to one subscription; it runs lazily on reads and from the
``run-subscriptions`` CLI job, and is idempotent (one invoice per period start).
"""

from __future__ import annotations

import calendar
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.db import platform_scope
from app.core.errors import AppError, Conflict, InvalidState, NotFound
from app.core.jalali import jalali_month_start
from app.modules.finance import ledger
from app.modules.finance.ledger import Line
from app.modules.identity.service import ClientInfo
from app.modules.marketplace.service import notify
from app.modules.subscriptions.models import (
    LIVE,
    Subscription,
    SubscriptionInvoice,
    SubscriptionPlan,
)

TEHRAN = ZoneInfo("Asia/Tehran")
ENTITLED = ("trialing", "active", "past_due")
LIMIT_KEYS = {
    "agency": ("members", "branches", "monthly_bookings"),
    "supplier": ("members", "products"),
}
LIMIT_LABELS = {
    "members": "کاربران",
    "branches": "شعب",
    "monthly_bookings": "رزرو در ماه",
    "products": "محصولات",
}


def _now() -> datetime:
    return datetime.now(UTC)


def add_months(dt: datetime, months: int) -> datetime:
    """Calendar months, clamped to the last day (Jan 31 + 1 month = Feb 28/29)."""
    m = dt.month - 1 + months
    year, month = dt.year + m // 12, m % 12 + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def _tenant(agency_id: uuid.UUID | None, supplier_id: uuid.UUID | None) -> dict[str, Any]:
    if (agency_id is None) == (supplier_id is None):
        raise ValueError("exactly one of agency_id / supplier_id")
    return {"agency_id": agency_id, "supplier_id": supplier_id}


def _where_tenant(model: Any, agency_id: uuid.UUID | None, supplier_id: uuid.UUID | None) -> Any:
    if agency_id is not None:
        return model.agency_id == agency_id
    return model.supplier_id == supplier_id


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID | None,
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
        category="subscription",
        target_type=target_type,
        target_id=target_id,
        data=data,
        request_id=client.request_id if client else None,
        ip=client.ip if client else None,
    )


def _notify(db: Session, sub: Subscription, kind: str, title: str, body: str | None = None) -> None:
    link = "/subscription" if sub.agency_id else "/supplier/subscription"
    notify(
        db, kind, title, agency_id=sub.agency_id, supplier_id=sub.supplier_id, body=body, link=link
    )


# ---------------------------------------------------------------- plans (platform)


def validate_limits(audience: str, limits: dict[str, int | None]) -> dict[str, int]:
    allowed = LIMIT_KEYS[audience]
    out: dict[str, int] = {}
    for k, v in limits.items():
        if k not in allowed:
            raise AppError(
                f"Unknown limit '{k}' for {audience} plans",
                code="validation_error",
                status_code=422,
                details={"allowed": list(allowed)},
            )
        if v is not None:
            out[k] = v
    return out


def create_plan(
    db: Session, actor: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> SubscriptionPlan:
    data["limits"] = validate_limits(data["audience"], data.get("limits") or {})
    if db.execute(select(SubscriptionPlan.id).where(SubscriptionPlan.code == data["code"])).first():
        raise Conflict("A plan with this code exists", code="plan_exists")
    plan = SubscriptionPlan(id=uuid.uuid4(), created_by=actor, status="draft", **data)
    db.add(plan)
    db.flush()
    _audit(db, "subscription.plan.created", actor, "plan", plan.id, client=client, code=plan.code)
    return plan


def get_plan(db: Session, plan_id: uuid.UUID) -> SubscriptionPlan:
    plan = db.get(SubscriptionPlan, plan_id)
    if plan is None:
        raise NotFound("Plan not found", code="plan_not_found")
    return plan


def update_plan(
    db: Session, actor: uuid.UUID, plan_id: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> SubscriptionPlan:
    """Prices and periods apply to invoices issued after the change; issued invoices keep
    their snapshot."""
    plan = get_plan(db, plan_id)
    version = data.pop("version")
    if version != plan.version:
        raise Conflict("Plan changed meanwhile", code="stale_version")
    if "limits" in data and data["limits"] is not None:
        data["limits"] = validate_limits(plan.audience, data["limits"])
    before = {k: getattr(plan, k) for k in data}
    for k, v in data.items():
        if v is not None:
            setattr(plan, k, v)
    plan.version += 1
    db.flush()
    _audit(
        db,
        "subscription.plan.updated",
        actor,
        "plan",
        plan.id,
        client=client,
        before={k: str(v) for k, v in before.items()},
    )
    return plan


def set_plan_status(
    db: Session, actor: uuid.UUID, plan_id: uuid.UUID, status: str, client: ClientInfo
) -> SubscriptionPlan:
    plan = get_plan(db, plan_id)
    allowed = {"draft": {"active"}, "active": {"archived"}, "archived": {"active"}}
    if status not in allowed[plan.status]:
        raise InvalidState(
            f"Cannot move a {plan.status} plan to {status}",
            details={"status": plan.status},
        )
    plan.status = status
    plan.version += 1
    db.flush()
    _audit(db, f"subscription.plan.{status}", actor, "plan", plan.id, client=client)
    return plan


def list_plans(
    db: Session, audience: str | None = None, active_only: bool = False
) -> list[SubscriptionPlan]:
    stmt = select(SubscriptionPlan).order_by(
        SubscriptionPlan.audience, SubscriptionPlan.sort_order, SubscriptionPlan.price_amount
    )
    if audience:
        stmt = stmt.where(SubscriptionPlan.audience == audience)
    if active_only:
        stmt = stmt.where(SubscriptionPlan.status == "active")
    return list(db.execute(stmt).scalars())


# ---------------------------------------------------------------- invoices


def _issue_invoice(
    db: Session,
    sub: Subscription,
    plan: SubscriptionPlan,
    start: datetime,
    end: datetime,
    due: datetime,
) -> SubscriptionInvoice:
    """Idempotent: one invoice per (subscription, period start)."""
    with platform_scope(db):
        existing = db.execute(
            select(SubscriptionInvoice).where(
                SubscriptionInvoice.subscription_id == sub.id,
                SubscriptionInvoice.period_start == start,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        seq = db.execute(text("SELECT nextval('subscription_invoice_number_seq')")).scalar_one()
        free = plan.price_amount == 0
        now = _now()
        rate = get_settings().vat_rate_bps
        tax = vat_amount(plan.price_amount, rate)
        db.execute(
            pg_insert(SubscriptionInvoice)
            .values(
                id=uuid.uuid4(),
                number=f"INV-{seq:08d}",
                subscription_id=sub.id,
                agency_id=sub.agency_id,
                supplier_id=sub.supplier_id,
                plan_code=plan.code,
                plan_name_fa=plan.name_fa,
                period_start=start,
                period_end=end,
                amount=plan.price_amount,
                tax_rate_bps=rate,
                tax_amount=tax,
                total=plan.price_amount + tax,
                currency=plan.currency,
                status="paid" if free else "open",
                due_at=due,
                paid_at=now if free else None,
                payment_method="free" if free else None,
            )
            .on_conflict_do_nothing(index_elements=["subscription_id", "period_start"])
        )
        return db.execute(
            select(SubscriptionInvoice).where(
                SubscriptionInvoice.subscription_id == sub.id,
                SubscriptionInvoice.period_start == start,
            )
        ).scalar_one()


def _void_open_invoices(db: Session, sub: Subscription) -> None:
    with platform_scope(db):
        db.execute(
            update(SubscriptionInvoice)
            .where(
                SubscriptionInvoice.subscription_id == sub.id,
                SubscriptionInvoice.status == "open",
            )
            .values(status="void")
        )


def _activate(db: Session, sub: Subscription, inv: SubscriptionInvoice) -> None:
    if sub.status in ("incomplete", "past_due", "trialing", "active"):
        sub.status = "active"
        sub.current_period_start = inv.period_start
        sub.current_period_end = inv.period_end
        sub.version += 1
        db.flush()


def _lock_invoice(db: Session, invoice_id: uuid.UUID) -> SubscriptionInvoice:
    inv = db.execute(
        select(SubscriptionInvoice).where(SubscriptionInvoice.id == invoice_id).with_for_update()
    ).scalar_one_or_none()
    if inv is None:
        raise NotFound("Invoice not found", code="invoice_not_found")
    return inv


def tenant_invoice(
    db: Session,
    invoice_id: uuid.UUID,
    *,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> SubscriptionInvoice:
    inv = db.execute(
        select(SubscriptionInvoice).where(
            SubscriptionInvoice.id == invoice_id,
            _where_tenant(SubscriptionInvoice, agency_id, supplier_id),
        )
    ).scalar_one_or_none()
    if inv is None:
        raise NotFound("Invoice not found", code="invoice_not_found")
    return inv


def _assert_payable(inv: SubscriptionInvoice) -> None:
    if inv.status == "paid":
        raise Conflict("Invoice already paid", code="already_paid")
    if inv.status != "open":
        raise InvalidState("This invoice is void", code="invoice_void")


def pay_from_wallet(
    db: Session, agency_id: uuid.UUID, actor: uuid.UUID, invoice_id: uuid.UUID, client: ClientInfo
) -> SubscriptionInvoice:
    tenant_invoice(db, invoice_id, agency_id=agency_id)
    with platform_scope(db):
        inv = _lock_invoice(db, invoice_id)
        _assert_payable(inv)
        entry = ledger.post(
            db,
            kind="subscription_payment",
            source_key=f"subscription:{inv.id}",
            memo=f"اشتراک {inv.plan_name_fa} ({inv.number})",
            lines=[
                Line(ledger.agency_wallet(db, agency_id, inv.currency), debit=inv.total),
                *_revenue_lines(db, inv),
            ],
            currency=inv.currency,
            actor=actor,
            is_sandbox=get_settings().payment_gateway == "sandbox",
        )
        _mark_paid(db, inv, "wallet", entry.id)
    _audit(
        db,
        "subscription.invoice.paid",
        actor,
        "invoice",
        inv.id,
        agency_id=agency_id,
        client=client,
        method="wallet",
        amount=inv.total,
    )
    return inv


def vat_amount(net: int, rate_bps: int) -> int:
    """VAT in rials, rounded half up (integer arithmetic only)."""
    return (net * rate_bps + 5_000) // 10_000


def _revenue_lines(db: Session, inv: SubscriptionInvoice) -> list[Line]:
    lines = [
        Line(ledger.platform_account(db, "subscription_revenue", inv.currency), credit=inv.amount)
    ]
    if inv.tax_amount:
        lines.append(
            Line(ledger.platform_account(db, "vat_payable", inv.currency), credit=inv.tax_amount)
        )
    return lines


def _mark_paid(
    db: Session, inv: SubscriptionInvoice, method: str, entry_id: uuid.UUID | None
) -> None:
    inv.status = "paid"
    inv.paid_at = _now()
    inv.payment_method = method
    inv.journal_entry_id = entry_id
    if get_settings().einvoice_mode != "disabled" and inv.total > 0:
        inv.einvoice_status = "pending"
    db.flush()
    sub = db.execute(
        select(Subscription).where(Subscription.id == inv.subscription_id).with_for_update()
    ).scalar_one()
    _activate(db, sub, inv)


def on_gateway_payment(db: Session, p: Any) -> None:
    """Called by finance.complete_payment (platform context, payment row locked) for a
    verified subscription payment."""
    inv = _lock_invoice(db, p.subscription_invoice_id)
    cur = p.currency
    clearing = Line(ledger.platform_account(db, "gateway_clearing", cur), debit=p.amount)
    if inv.status == "open" and p.amount == inv.total:
        entry = ledger.post(
            db,
            kind="subscription_payment",
            source_key=f"subscription:{inv.id}",
            memo=f"اشتراک {inv.plan_name_fa} ({inv.number})",
            lines=[clearing, *_revenue_lines(db, inv)],
            currency=cur,
            payment_id=p.id,
            is_sandbox=p.is_sandbox,
        )
        _mark_paid(db, inv, "gateway", entry.id)
        return
    # Paid twice, or after the invoice was voided: give the money back to the tenant.
    dest = (
        ledger.agency_wallet(db, inv.agency_id, cur)
        if inv.agency_id
        else ledger.supplier_payable(db, inv.supplier_id, cur)  # type: ignore[arg-type]
    )
    ledger.post(
        db,
        kind="overpayment",
        source_key=f"overpay:{p.id}",
        memo=f"پرداخت مازاد صورت‌حساب {inv.number}",
        lines=[clearing, Line(dest, credit=p.amount)],
        currency=cur,
        payment_id=p.id,
        is_sandbox=p.is_sandbox,
    )


def start_gateway_payment(
    db: Session,
    invoice_id: uuid.UUID,
    payer: uuid.UUID,
    key: str,
    client: ClientInfo,
    *,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> tuple[Any, str, bool]:
    from app.modules.finance import service as finance  # noqa: PLC0415
    from app.modules.finance.models import Payment  # noqa: PLC0415

    inv = tenant_invoice(db, invoice_id, agency_id=agency_id, supplier_id=supplier_id)
    replay = db.execute(
        select(func.count())
        .select_from(Payment)
        .where(Payment.created_by == payer, Payment.idempotency_key == key)
    ).scalar_one()
    if not replay:
        _assert_payable(inv)
    return finance.start_payment(
        db,
        purpose="subscription",
        payer=payer,
        agency_id=agency_id,
        booking=None,
        amount=inv.total,
        currency=inv.currency,
        idem_key=key,
        description=f"اشتراک تراول‌نت - {inv.plan_name_fa} ({inv.number})",
        client=client,
        supplier_id=supplier_id,
        invoice_id=inv.id,
    )


# ---------------------------------------------------------------- lifecycle


def live_subscription(
    db: Session, agency_id: uuid.UUID | None = None, supplier_id: uuid.UUID | None = None
) -> Subscription | None:
    return db.execute(
        select(Subscription).where(
            _where_tenant(Subscription, agency_id, supplier_id), Subscription.status.in_(LIVE)
        )
    ).scalar_one_or_none()


def subscribe(
    db: Session,
    actor: uuid.UUID,
    plan_id: uuid.UUID,
    client: ClientInfo,
    *,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> Subscription:
    tenant = _tenant(agency_id, supplier_id)
    audience = "agency" if agency_id else "supplier"
    plan = db.get(SubscriptionPlan, plan_id)
    if plan is None or plan.status != "active" or plan.audience != audience:
        raise NotFound("Plan not found", code="plan_not_found")
    now = _now()
    with platform_scope(db):
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"subscription:{agency_id or supplier_id}"},
        )
        current = live_subscription(db, agency_id, supplier_id)
        if current is not None and current.plan_id == plan.id and current.status != "incomplete":
            raise Conflict("Already subscribed to this plan", code="already_subscribed")
        had_trial = db.execute(
            select(func.count())
            .select_from(Subscription)
            .where(
                _where_tenant(Subscription, agency_id, supplier_id),
                Subscription.trial_ends_at.is_not(None),
            )
        ).scalar_one()
        if current is not None:
            # Plan change takes effect now; the unused part of a paid period is not prorated.
            current.status = "cancelled"
            current.ended_at = now
            current.version += 1
            _void_open_invoices(db, current)
            db.flush()
        trial = plan.trial_days > 0 and not had_trial
        if trial:
            end = now + timedelta(days=plan.trial_days)
            status = "trialing"
        else:
            end = add_months(now, plan.period_months)
            status = "active" if plan.price_amount == 0 else "incomplete"
        sub = Subscription(
            id=uuid.uuid4(),
            plan_id=plan.id,
            status=status,
            trial_ends_at=end if trial else None,
            current_period_start=now,
            current_period_end=end,
            created_by=actor,
            **tenant,
        )
        db.add(sub)
        db.flush()
        if not trial:
            _issue_invoice(db, sub, plan, now, end, now)
    _audit(
        db,
        "subscription.started",
        actor,
        "subscription",
        sub.id,
        agency_id=agency_id,
        client=client,
        plan=plan.code,
        status=status,
        replaced=str(current.id) if current else None,
    )
    return sub


def cancel(
    db: Session,
    actor: uuid.UUID,
    client: ClientInfo,
    *,
    resume: bool = False,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> Subscription:
    sub = live_subscription(db, agency_id, supplier_id)
    if sub is None:
        raise NotFound("No active subscription", code="subscription_not_found")
    with platform_scope(db):
        if not resume and sub.status == "incomplete":
            sub.status = "cancelled"
            sub.ended_at = _now()
            _void_open_invoices(db, sub)
        else:
            sub.cancel_at_period_end = not resume
        sub.version += 1
        db.flush()
    _audit(
        db,
        "subscription.resumed" if resume else "subscription.cancel_requested",
        actor,
        "subscription",
        sub.id,
        agency_id=agency_id,
        client=client,
    )
    return sub


def refresh(db: Session, sub: Subscription, now: datetime | None = None) -> Subscription:
    """Apply every transition that is due. Safe to call repeatedly and concurrently."""
    now = now or _now()
    grace = timedelta(days=get_settings().subscription_grace_days)
    with platform_scope(db):
        sub = db.execute(
            select(Subscription).where(Subscription.id == sub.id).with_for_update()
        ).scalar_one()
        before = (sub.status, sub.current_period_end)
        for _ in range(24):  # catch up at most two years of missed periods per call
            if sub.status not in LIVE:
                break
            plan = db.get(SubscriptionPlan, sub.plan_id)
            assert plan is not None
            if sub.status in ("incomplete", "past_due"):
                open_inv = db.execute(
                    select(SubscriptionInvoice)
                    .where(
                        SubscriptionInvoice.subscription_id == sub.id,
                        SubscriptionInvoice.status == "open",
                    )
                    .order_by(SubscriptionInvoice.due_at)
                    .limit(1)
                ).scalar_one_or_none()
                if open_inv is None or open_inv.due_at + grace > now:
                    break
                sub.status = "expired"
                sub.ended_at = now
                _void_open_invoices(db, sub)
                _notify(db, sub, "subscription.expired", "اشتراک شما منقضی شد")
                break
            if sub.current_period_end > now:
                break
            if sub.cancel_at_period_end:
                sub.status = "cancelled"
                sub.ended_at = sub.current_period_end
                _notify(db, sub, "subscription.cancelled", "اشتراک شما پایان یافت")
                break
            start = sub.current_period_end
            end = add_months(start, plan.period_months)
            inv = _issue_invoice(db, sub, plan, start, end, start)
            if inv.status == "paid":
                _activate(db, sub, inv)
                continue
            sub.status = "past_due"
            sub.current_period_start, sub.current_period_end = start, end
            _notify(
                db,
                sub,
                "subscription.invoice",
                "صورت‌حساب تمدید اشتراک صادر شد",
                f"شماره {inv.number}؛ مهلت پرداخت: {get_settings().subscription_grace_days} روز",
            )
        if (sub.status, sub.current_period_end) != before:
            sub.version += 1
            db.flush()
    return sub


def run_due(db: Session, now: datetime | None = None, limit: int = 500) -> int:
    """Refresh every subscription that may have a due transition. Returns how many changed."""
    now = now or _now()
    with platform_scope(db):
        ids = list(
            db.execute(
                select(Subscription.id)
                .where(
                    Subscription.status.in_(LIVE),
                    (Subscription.current_period_end <= now)
                    | Subscription.status.in_(("incomplete", "past_due")),
                )
                .order_by(Subscription.current_period_end)
                .limit(limit)
            ).scalars()
        )
        n = 0
        for sid in ids:
            sub = db.get(Subscription, sid)
            assert sub is not None
            before = sub.status
            sub = refresh(db, sub, now)
            n += sub.status != before
    return n


# ---------------------------------------------------------------- entitlement & limits


def entitlement(
    db: Session, agency_id: uuid.UUID | None = None, supplier_id: uuid.UUID | None = None
) -> tuple[Subscription, SubscriptionPlan] | None:
    sub = live_subscription(db, agency_id, supplier_id)
    if sub is None:
        return None
    sub = refresh(db, sub)
    if sub.status not in ENTITLED:
        return None
    with platform_scope(db):
        plan = db.get(SubscriptionPlan, sub.plan_id)
    assert plan is not None
    return sub, plan


def check_limit(
    db: Session,
    key: str,
    count: Callable[[], int],
    *,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
) -> None:
    """Raise when one more ``key`` would exceed the tenant's plan.

    Without an entitled subscription: allowed unless SUBSCRIPTION_ENFORCEMENT is on.
    """
    ent = entitlement(db, agency_id, supplier_id)
    if ent is None:
        if get_settings().subscription_enforcement:
            raise AppError(
                "An active subscription is required",
                code="subscription_required",
                status_code=402,
            )
        return
    limit = ent[1].limits.get(key)
    if limit is None:
        return
    used = count()
    if used >= int(limit):
        raise Conflict(
            f"Your plan allows {limit} {key}",
            code="plan_limit_reached",
            details={"limit": key, "allowed": int(limit), "used": used},
        )


def month_start_utc(now: datetime | None = None) -> datetime:
    """Start of the current Jalali month (Tehran midnight) as a UTC instant."""
    local = (now or _now()).astimezone(TEHRAN)
    first = jalali_month_start(local.date())
    return datetime(first.year, first.month, first.day, tzinfo=TEHRAN).astimezone(UTC)


# ---------------------------------------------------------------- usage


def _count(db: Session, stmt: Any) -> int:
    return int(db.execute(stmt).scalar_one())


def count_agency_members(db: Session, agency_id: uuid.UUID) -> int:
    from app.modules.agencies.models import AgencyUser  # noqa: PLC0415

    return _count(
        db,
        select(func.count())
        .select_from(AgencyUser)
        .where(AgencyUser.agency_id == agency_id, AgencyUser.status == "active"),
    )


def count_agency_branches(db: Session, agency_id: uuid.UUID) -> int:
    from app.modules.agencies.models import AgencyBranch  # noqa: PLC0415

    return _count(
        db,
        select(func.count())
        .select_from(AgencyBranch)
        .where(AgencyBranch.agency_id == agency_id, AgencyBranch.is_active.is_(True)),
    )


def count_agency_monthly_bookings(db: Session, agency_id: uuid.UUID) -> int:
    from app.modules.bookings.models import Booking  # noqa: PLC0415

    return _count(
        db,
        select(func.count())
        .select_from(Booking)
        .where(Booking.agency_id == agency_id, Booking.created_at >= month_start_utc()),
    )


def count_supplier_members(db: Session, supplier_id: uuid.UUID) -> int:
    from app.modules.suppliers.models import SupplierUser  # noqa: PLC0415

    return _count(
        db,
        select(func.count())
        .select_from(SupplierUser)
        .where(SupplierUser.supplier_id == supplier_id, SupplierUser.status == "active"),
    )


def count_supplier_products(db: Session, supplier_id: uuid.UUID) -> int:
    from app.modules.catalog.models import TravelProduct  # noqa: PLC0415

    return _count(
        db,
        select(func.count())
        .select_from(TravelProduct)
        .where(TravelProduct.supplier_id == supplier_id, TravelProduct.status != "archived"),
    )


def usage(
    db: Session, agency_id: uuid.UUID | None = None, supplier_id: uuid.UUID | None = None
) -> dict[str, int]:
    if agency_id is not None:
        return {
            "members": count_agency_members(db, agency_id),
            "branches": count_agency_branches(db, agency_id),
            "monthly_bookings": count_agency_monthly_bookings(db, agency_id),
        }
    assert supplier_id is not None
    return {
        "members": count_supplier_members(db, supplier_id),
        "products": count_supplier_products(db, supplier_id),
    }


def summary(
    db: Session, agency_id: uuid.UUID | None = None, supplier_id: uuid.UUID | None = None
) -> dict[str, Any]:
    sub = live_subscription(db, agency_id, supplier_id)
    if sub is not None:
        sub = refresh(db, sub)
    if sub is None or sub.status not in LIVE:
        # show the most recent one (cancelled/expired) for context
        sub = db.execute(
            select(Subscription)
            .where(_where_tenant(Subscription, agency_id, supplier_id))
            .order_by(Subscription.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
    plan = None
    if sub is not None:
        with platform_scope(db):
            plan = db.get(SubscriptionPlan, sub.plan_id)
    used = usage(db, agency_id, supplier_id)
    limits = plan.limits if plan is not None and sub is not None and sub.status in ENTITLED else {}
    invoices = list(
        db.execute(
            select(SubscriptionInvoice)
            .where(
                _where_tenant(SubscriptionInvoice, agency_id, supplier_id),
                SubscriptionInvoice.status == "open",
            )
            .order_by(SubscriptionInvoice.due_at)
        ).scalars()
    )
    return {
        "subscription": sub,
        "plan": plan,
        "entitled": sub is not None and sub.status in ENTITLED,
        "enforcement": get_settings().subscription_enforcement,
        "usage": [
            {"key": k, "label_fa": LIMIT_LABELS[k], "used": v, "limit": limits.get(k)}
            for k, v in used.items()
        ],
        "open_invoices": invoices,
    }


def list_invoices(
    db: Session,
    offset: int,
    limit: int,
    *,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    status: str | None = None,
) -> tuple[list[SubscriptionInvoice], int]:
    stmt = select(SubscriptionInvoice)
    if agency_id is not None or supplier_id is not None:
        stmt = stmt.where(_where_tenant(SubscriptionInvoice, agency_id, supplier_id))
    if status:
        stmt = stmt.where(SubscriptionInvoice.status == status)
    total = _count(db, select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(
        stmt.order_by(SubscriptionInvoice.issued_at.desc()).offset(offset).limit(limit)
    ).scalars()
    return list(rows), total


def admin_subscriptions(
    db: Session, status: str | None, offset: int, limit: int
) -> tuple[list[dict[str, Any]], int]:
    from app.modules.agencies.models import Agency  # noqa: PLC0415
    from app.modules.suppliers.models import Supplier  # noqa: PLC0415

    stmt = (
        select(
            Subscription,
            SubscriptionPlan.code,
            SubscriptionPlan.name_fa,
            func.coalesce(Agency.name_fa, Supplier.name_fa).label("tenant"),
        )
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .outerjoin(Agency, Agency.id == Subscription.agency_id)
        .outerjoin(Supplier, Supplier.id == Subscription.supplier_id)
    )
    if status:
        stmt = stmt.where(Subscription.status == status)
    total = _count(db, select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(
        stmt.order_by(Subscription.created_at.desc()).offset(offset).limit(limit)
    ).all()
    out = []
    for sub, code, name, tenant in rows:
        d = {c.key: getattr(sub, c.key) for c in Subscription.__table__.columns}
        d.update(plan_code=code, plan_name_fa=name, tenant_name_fa=tenant)
        out.append(d)
    return out, total
