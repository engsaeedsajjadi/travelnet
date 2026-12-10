"""Agency home KPIs, computed server-side in one call (RLS applies to every query)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import TenantContext, require_agency
from app.core.db import get_db
from app.modules.bookings.models import Booking, BookingItem
from app.modules.crm.models import CrmActivity, CrmCustomer
from app.modules.finance import service as finance
from app.modules.identity.rbac import P
from app.modules.subscriptions import service as subscriptions
from app.modules.support.models import Dispute, SupportTicket

router = APIRouter(prefix="/agencies/current", tags=["dashboard"])


class BookingKpis(BaseModel):
    month_count: int
    month_confirmed_amount: int
    pending_supplier: int
    unpaid_confirmed: int
    upcoming_7d: int


class WalletKpis(BaseModel):
    balance: int
    available: int
    credit_limit: int


class AgencyDashboardOut(BaseModel):
    currency: str = "IRR"
    month_start: datetime
    bookings: BookingKpis
    wallet: WalletKpis | None
    my_open_tasks: int
    overdue_tasks: int
    open_tickets: int
    active_disputes: int
    subscription_status: str | None
    subscription_plan: str | None


@router.get("/dashboard", response_model=AgencyDashboardOut)
def agency_dashboard(
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)), db: Session = Depends(get_db)
) -> AgencyDashboardOut:
    now = datetime.now(UTC)
    month = subscriptions.month_start_utc(now)
    aid = t.agency_id
    month_count, month_amount = db.execute(
        select(
            func.count(),
            func.coalesce(
                func.sum(case((Booking.status == "confirmed", Booking.total_amount), else_=0)), 0
            ),
        ).where(Booking.agency_id == aid, Booking.created_at >= month)
    ).one()
    pending, unpaid = db.execute(
        select(
            func.count().filter(Booking.status == "pending_supplier"),
            func.count().filter(Booking.status == "confirmed", Booking.payment_status == "unpaid"),
        ).where(Booking.agency_id == aid)
    ).one()
    today = now.astimezone(subscriptions.TEHRAN).date()
    upcoming = db.execute(
        select(func.count(func.distinct(Booking.id)))
        .join(BookingItem, BookingItem.booking_id == Booking.id)
        .where(
            Booking.agency_id == aid,
            Booking.status == "confirmed",
            BookingItem.service_date >= today,
            BookingItem.service_date <= today + timedelta(days=7),
        )
    ).scalar_one()
    me = t.principal.user_id
    tasks = (
        select(func.count())
        .select_from(CrmActivity)
        .join(CrmCustomer, CrmCustomer.id == CrmActivity.customer_id)
        .where(
            CrmActivity.agency_id == aid,
            CrmActivity.kind == "task",
            CrmActivity.done_at.is_(None),
            or_(CrmCustomer.assigned_to == me, CrmActivity.author_id == me),
        )
    )
    my_tasks = db.execute(tasks).scalar_one()
    overdue = db.execute(tasks.where(CrmActivity.due_at < now)).scalar_one()
    tickets = db.execute(
        select(func.count()).where(
            SupportTicket.agency_id == aid, SupportTicket.status.in_(("open", "awaiting_requester"))
        )
    ).scalar_one()
    disputes = db.execute(
        select(func.count()).where(
            Dispute.agency_id == aid, Dispute.status.in_(("open", "under_review"))
        )
    ).scalar_one()
    wallet = None
    if P.AGENCY_FINANCE_READ in t.permissions:
        w = finance.wallet_summary(db, aid)
        wallet = WalletKpis(
            balance=w["balance"], available=w["available"], credit_limit=w["credit_limit"]
        )
    ent = subscriptions.live_subscription(db, agency_id=aid)
    plan = None
    if ent is not None:
        ent = subscriptions.refresh(db, ent)
        plan = subscriptions.get_plan(db, ent.plan_id).name_fa
    return AgencyDashboardOut(
        month_start=month,
        bookings=BookingKpis(
            month_count=month_count,
            month_confirmed_amount=int(month_amount),
            pending_supplier=pending,
            unpaid_confirmed=unpaid,
            upcoming_7d=upcoming,
        ),
        wallet=wallet,
        my_open_tasks=my_tasks,
        overdue_tasks=overdue,
        open_tickets=tickets,
        active_disputes=disputes,
        subscription_status=ent.status if ent is not None else None,
        subscription_plan=plan,
    )
