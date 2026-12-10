"""Subscription endpoints: public plan list, tenant subscription and invoices, admin plans."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth import (
    Principal,
    SupplierContext,
    TenantContext,
    get_principal,
    require_agency,
    require_platform,
    require_supplier,
)
from app.core.db import get_db
from app.core.errors import InvalidState
from app.core.pagination import Page, PageParams, page_params
from app.modules.bookings.router import IDEMPOTENCY_KEY
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.subscriptions import service
from app.modules.subscriptions.schemas import (
    AdminSubscriptionRow,
    InvoiceOut,
    InvoicePayIn,
    InvoicePayOut,
    PlanIn,
    PlanOut,
    PlanStatusIn,
    PlanUpdateIn,
    SubscribeIn,
    SubscriptionOut,
    SubscriptionSummaryOut,
)

plans_router = APIRouter(prefix="/subscription-plans", tags=["subscriptions"])
agency_sub_router = APIRouter(prefix="/agencies/current", tags=["subscriptions"])
supplier_sub_router = APIRouter(prefix="/suppliers/current", tags=["subscriptions"])
admin_sub_router = APIRouter(prefix="/admin/subscriptions", tags=["admin"])

INVOICE_STATUS = "^(open|paid|void)$"
SUB_STATUS = "^(trialing|incomplete|active|past_due|cancelled|expired)$"


def _summary(data: dict[str, Any]) -> SubscriptionSummaryOut:
    return SubscriptionSummaryOut(
        subscription=SubscriptionOut.model_validate(data["subscription"])
        if data["subscription"]
        else None,
        plan=PlanOut.model_validate(data["plan"]) if data["plan"] else None,
        entitled=data["entitled"],
        enforcement=data["enforcement"],
        usage=data["usage"],
        open_invoices=[InvoiceOut.model_validate(i) for i in data["open_invoices"]],
    )


def _page[T](items: list[T], total: int, pg: PageParams) -> Page[T]:
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


@plans_router.get("", response_model=list[PlanOut])
def list_active_plans(
    audience: str = Query(pattern="^(agency|supplier)$"),
    _: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> list[PlanOut]:
    return [PlanOut.model_validate(p) for p in service.list_plans(db, audience, active_only=True)]


# ================================================================ agency


@agency_sub_router.get("/subscription", response_model=SubscriptionSummaryOut)
def agency_subscription(
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)), db: Session = Depends(get_db)
) -> SubscriptionSummaryOut:
    return _summary(service.summary(db, agency_id=t.agency_id))


@agency_sub_router.post("/subscription", response_model=SubscriptionSummaryOut)
def agency_subscribe(
    body: SubscribeIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_SUBSCRIPTION_MANAGE)),
    db: Session = Depends(get_db),
) -> SubscriptionSummaryOut:
    """Start (or switch to) a plan. A paid plan without trial waits for its first invoice."""
    service.subscribe(
        db, t.principal.user_id, body.plan_id, _client(request), agency_id=t.agency_id
    )
    return _summary(service.summary(db, agency_id=t.agency_id))


@agency_sub_router.post("/subscription/cancel", response_model=SubscriptionSummaryOut)
def agency_cancel(
    request: Request,
    resume: bool = False,
    t: TenantContext = Depends(require_agency(P.AGENCY_SUBSCRIPTION_MANAGE)),
    db: Session = Depends(get_db),
) -> SubscriptionSummaryOut:
    service.cancel(db, t.principal.user_id, _client(request), resume=resume, agency_id=t.agency_id)
    return _summary(service.summary(db, agency_id=t.agency_id))


@agency_sub_router.get("/subscription/invoices", response_model=Page[InvoiceOut])
def agency_invoices(
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)),
    db: Session = Depends(get_db),
) -> Page[InvoiceOut]:
    rows, total = service.list_invoices(db, pg.offset, pg.page_size, agency_id=t.agency_id)
    return _page([InvoiceOut.model_validate(r) for r in rows], total, pg)


@agency_sub_router.post("/subscription/invoices/{invoice_id}/pay", response_model=InvoicePayOut)
def agency_pay_invoice(
    invoice_id: uuid.UUID,
    body: InvoicePayIn,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    t: TenantContext = Depends(require_agency(P.AGENCY_SUBSCRIPTION_MANAGE)),
    db: Session = Depends(get_db),
) -> InvoicePayOut:
    client = _client(request)
    if body.method == "wallet":
        inv = service.pay_from_wallet(db, t.agency_id, t.principal.user_id, invoice_id, client)
        return InvoicePayOut(invoice=InvoiceOut.model_validate(inv))
    _p, url, created = service.start_gateway_payment(
        db, invoice_id, t.principal.user_id, idempotency_key, client, agency_id=t.agency_id
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    inv = service.tenant_invoice(db, invoice_id, agency_id=t.agency_id)
    return InvoicePayOut(invoice=InvoiceOut.model_validate(inv), redirect_url=url or None)


# ================================================================ supplier


@supplier_sub_router.get("/subscription", response_model=SubscriptionSummaryOut)
def supplier_subscription(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> SubscriptionSummaryOut:
    return _summary(service.summary(db, supplier_id=ctx.supplier_id))


@supplier_sub_router.post("/subscription", response_model=SubscriptionSummaryOut)
def supplier_subscribe(
    body: SubscribeIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_SUBSCRIPTION_MANAGE)),
    db: Session = Depends(get_db),
) -> SubscriptionSummaryOut:
    service.subscribe(
        db, ctx.principal.user_id, body.plan_id, _client(request), supplier_id=ctx.supplier_id
    )
    return _summary(service.summary(db, supplier_id=ctx.supplier_id))


@supplier_sub_router.post("/subscription/cancel", response_model=SubscriptionSummaryOut)
def supplier_cancel(
    request: Request,
    resume: bool = False,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_SUBSCRIPTION_MANAGE)),
    db: Session = Depends(get_db),
) -> SubscriptionSummaryOut:
    service.cancel(
        db, ctx.principal.user_id, _client(request), resume=resume, supplier_id=ctx.supplier_id
    )
    return _summary(service.summary(db, supplier_id=ctx.supplier_id))


@supplier_sub_router.get("/subscription/invoices", response_model=Page[InvoiceOut])
def supplier_invoices(
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> Page[InvoiceOut]:
    rows, total = service.list_invoices(db, pg.offset, pg.page_size, supplier_id=ctx.supplier_id)
    return _page([InvoiceOut.model_validate(r) for r in rows], total, pg)


@supplier_sub_router.post("/subscription/invoices/{invoice_id}/pay", response_model=InvoicePayOut)
def supplier_pay_invoice(
    invoice_id: uuid.UUID,
    body: InvoicePayIn,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_SUBSCRIPTION_MANAGE)),
    db: Session = Depends(get_db),
) -> InvoicePayOut:
    """Suppliers have no wallet: invoices are paid on the gateway."""
    if body.method != "gateway":
        raise InvalidState("Suppliers pay invoices online", code="wallet_unavailable")
    _p, url, created = service.start_gateway_payment(
        db,
        invoice_id,
        ctx.principal.user_id,
        idempotency_key,
        _client(request),
        supplier_id=ctx.supplier_id,
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    inv = service.tenant_invoice(db, invoice_id, supplier_id=ctx.supplier_id)
    return InvoicePayOut(invoice=InvoiceOut.model_validate(inv), redirect_url=url or None)


# ================================================================ platform

PLANS = require_platform(P.ADMIN_PLANS_MANAGE)


@admin_sub_router.get("/plans", response_model=list[PlanOut])
def admin_plans(_: Principal = Depends(PLANS), db: Session = Depends(get_db)) -> list[PlanOut]:
    return [PlanOut.model_validate(p) for p in service.list_plans(db)]


@admin_sub_router.post("/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def admin_create_plan(
    body: PlanIn,
    request: Request,
    principal: Principal = Depends(PLANS),
    db: Session = Depends(get_db),
) -> PlanOut:
    plan = service.create_plan(db, principal.user_id, body.model_dump(), _client(request))
    return PlanOut.model_validate(plan)


@admin_sub_router.patch("/plans/{plan_id}", response_model=PlanOut)
def admin_update_plan(
    plan_id: uuid.UUID,
    body: PlanUpdateIn,
    request: Request,
    principal: Principal = Depends(PLANS),
    db: Session = Depends(get_db),
) -> PlanOut:
    data = body.model_dump(exclude_unset=True)
    data["version"] = body.version
    plan = service.update_plan(db, principal.user_id, plan_id, data, _client(request))
    return PlanOut.model_validate(plan)


@admin_sub_router.post("/plans/{plan_id}/status", response_model=PlanOut)
def admin_plan_status(
    plan_id: uuid.UUID,
    body: PlanStatusIn,
    request: Request,
    principal: Principal = Depends(PLANS),
    db: Session = Depends(get_db),
) -> PlanOut:
    plan = service.set_plan_status(db, principal.user_id, plan_id, body.status, _client(request))
    return PlanOut.model_validate(plan)


@admin_sub_router.get("", response_model=Page[AdminSubscriptionRow])
def admin_subscriptions(
    sub_status: str | None = Query(default=None, alias="status", pattern=SUB_STATUS),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(PLANS),
    db: Session = Depends(get_db),
) -> Page[AdminSubscriptionRow]:
    rows, total = service.admin_subscriptions(db, sub_status, pg.offset, pg.page_size)
    return _page([AdminSubscriptionRow(**r) for r in rows], total, pg)


@admin_sub_router.get("/invoices", response_model=Page[InvoiceOut])
def admin_invoices(
    inv_status: str | None = Query(default=None, alias="status", pattern=INVOICE_STATUS),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(PLANS),
    db: Session = Depends(get_db),
) -> Page[InvoiceOut]:
    rows, total = service.list_invoices(db, pg.offset, pg.page_size, status=inv_status)
    return _page([InvoiceOut.model_validate(r) for r in rows], total, pg)
