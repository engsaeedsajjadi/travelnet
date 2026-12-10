"""Finance endpoints: agency wallet and payments, booking payment, gateway callback, supplier
balance, and the platform finance desk (ADR-016)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.auth import (
    Principal,
    SupplierContext,
    TenantContext,
    get_principal,
    require_agency,
    require_platform,
    require_supplier,
    require_verified_agency,
)
from app.core.db import DbContext, apply_context, get_db
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.integrations.payments.base import callback_ref
from app.modules.agencies.models import Agency
from app.modules.bookings import service as bookings
from app.modules.bookings.router import IDEMPOTENCY_KEY
from app.modules.finance import ledger, service
from app.modules.finance.schemas import (
    CreditLimitIn,
    EntryOut,
    OverviewOut,
    PayIn,
    PaymentOut,
    PaymentStartOut,
    PayOut,
    PayoutIn,
    PayoutOut,
    RefundOut,
    SettlementIn,
    StatementLineOut,
    SupplierPositionOut,
    SupplierPositionRow,
    TopupIn,
    WalletOut,
)
from app.modules.identity.rbac import P
from app.modules.identity.router import _client

agency_finance_router = APIRouter(prefix="/agencies/current", tags=["finance"])
customer_finance_router = APIRouter(prefix="/me", tags=["finance"])
payments_router = APIRouter(prefix="/payments", tags=["finance"])
supplier_finance_router = APIRouter(prefix="/suppliers/current", tags=["finance"])
admin_finance_router = APIRouter(prefix="/admin/finance", tags=["admin"])

PAYMENT_STATUS = "^(pending|succeeded|failed|cancelled)$"
REFUND_STATUS = "^(pending|processing|succeeded|failed)$"


def _page[T](items: list[T], total: int, pg: PageParams) -> Page[T]:
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


def _start_out(p: object, url: str, created: bool, response: Response) -> PaymentStartOut:
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return PaymentStartOut(payment=PaymentOut.model_validate(p), redirect_url=url)


# ================================================================ agency


@agency_finance_router.get("/wallet", response_model=WalletOut)
def agency_wallet(
    t: TenantContext = Depends(require_agency(P.AGENCY_FINANCE_READ)),
    db: Session = Depends(get_db),
) -> WalletOut:
    return WalletOut(**service.wallet_summary(db, t.agency.id))


@agency_finance_router.get("/wallet/transactions", response_model=Page[StatementLineOut])
def agency_wallet_transactions(
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_FINANCE_READ)),
    db: Session = Depends(get_db),
) -> Page[StatementLineOut]:
    acc = ledger.find_account(db, f"agency:{t.agency.id}:wallet:IRR")
    if acc is None:
        return _page([], 0, pg)
    rows, total = service.account_lines(db, acc, pg.offset, pg.page_size)
    return _page([StatementLineOut(**r) for r in rows], total, pg)


@agency_finance_router.post(
    "/wallet/topups", response_model=PaymentStartOut, status_code=status.HTTP_201_CREATED
)
def agency_topup(
    body: TopupIn,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_FINANCE_MANAGE)),
    db: Session = Depends(get_db),
) -> PaymentStartOut:
    """Start a wallet top-up on the configured gateway's hosted page. The wallet is credited
    only after the gateway callback is verified server-side."""
    p, url, created = service.start_topup(
        db, t.agency.id, t.principal.user.id, body.amount, idempotency_key, _client(request)
    )
    return _start_out(p, url, created, response)


@agency_finance_router.get("/payments", response_model=Page[PaymentOut])
def agency_payments(
    payment_status: str | None = Query(default=None, alias="status", pattern=PAYMENT_STATUS),
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_FINANCE_READ)),
    db: Session = Depends(get_db),
) -> Page[PaymentOut]:
    rows, total = service.list_payments(
        db, {"agency_id": t.agency.id}, payment_status, pg.offset, pg.page_size
    )
    return _page([PaymentOut.model_validate(p) for p in rows], total, pg)


@agency_finance_router.post("/payments/{payment_id}/verify", response_model=PaymentOut)
def agency_verify_payment(
    payment_id: uuid.UUID,
    t: TenantContext = Depends(require_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> PaymentOut:
    """Ask the gateway again (e.g. the browser never came back from the payment page)."""
    rows, _ = service.list_payments(db, {"agency_id": t.agency.id, "id": payment_id}, None, 0, 1)
    if not rows:
        raise NotFound("Payment not found", code="payment_not_found")
    return PaymentOut.model_validate(service.complete_payment(db, payment_id))


@agency_finance_router.post("/bookings/{booking_id}/pay", response_model=PayOut)
def agency_pay_booking(
    booking_id: uuid.UUID,
    body: PayIn,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> PayOut:
    """Pay a booking from the agency wallet (immediate) or on the gateway (redirect).
    Paying never confirms a booking; it only changes its payment status."""
    if body.method == "wallet":
        b = service.pay_from_wallet(
            db, t.agency.id, t.principal.user.id, booking_id, _client(request)
        )
        return PayOut(booking=bookings.booking_out(db, b))
    p, url, created = service.start_booking_payment(
        db,
        booking_id=booking_id,
        payer=t.principal.user.id,
        agency_id=t.agency.id,
        key=idempotency_key,
        client=_client(request),
    )
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return PayOut(payment=PaymentOut.model_validate(p), redirect_url=url)


# ================================================================ customer (B2C)


@customer_finance_router.post("/bookings/{booking_id}/pay", response_model=PaymentStartOut)
def customer_pay_booking(
    booking_id: uuid.UUID,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> PaymentStartOut:
    p, url, created = service.start_booking_payment(
        db,
        booking_id=booking_id,
        payer=principal.user.id,
        agency_id=None,
        key=idempotency_key,
        client=_client(request),
    )
    return _start_out(p, url, created, response)


@customer_finance_router.get("/payments", response_model=Page[PaymentOut])
def customer_payments(
    pg: PageParams = Depends(page_params),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> Page[PaymentOut]:
    rows, total = service.list_payments(
        db, {"user_id": principal.user.id, "agency_id": None}, None, pg.offset, pg.page_size
    )
    return _page([PaymentOut.model_validate(p) for p in rows], total, pg)


# ================================================================ gateway callback


@payments_router.api_route("/callback", methods=["GET", "POST"], include_in_schema=False)
async def payment_callback(request: Request, db: Session = Depends(get_db)) -> RedirectResponse:
    """The gateway sends the payer's browser here (GET or form POST, per PSP). Nothing in the
    request is trusted except the token used to find the payment: the payment is verified
    with the gateway server-to-server, once."""
    ref = await callback_ref(request)
    if ref is None:
        raise NotFound("Payment not found", code="payment_not_found")
    return await run_in_threadpool(_complete_by_ref, db, ref)


def _complete_by_ref(db: Session, ref: str) -> RedirectResponse:
    apply_context(db, DbContext(is_platform=True))
    p = service.find_payment_by_gateway_ref(db, ref)
    p = service.complete_payment(db, p.id)
    return RedirectResponse(service.payment_return_url(p), status_code=303)


# ================================================================ supplier


@supplier_finance_router.get("/finance", response_model=SupplierPositionOut)
def supplier_finance(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_FINANCE_READ)),
    db: Session = Depends(get_db),
) -> SupplierPositionOut:
    return SupplierPositionOut(**service.supplier_position(db, ctx.supplier.id))


@supplier_finance_router.get("/finance/transactions", response_model=Page[StatementLineOut])
def supplier_transactions(
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_FINANCE_READ)),
    db: Session = Depends(get_db),
) -> Page[StatementLineOut]:
    acc = ledger.find_account(db, f"supplier:{ctx.supplier.id}:payable:IRR")
    if acc is None:
        return _page([], 0, pg)
    rows, total = service.account_lines(db, acc, pg.offset, pg.page_size)
    return _page([StatementLineOut(**r) for r in rows], total, pg)


@supplier_finance_router.get("/payouts", response_model=Page[PayoutOut])
def supplier_payouts(
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_FINANCE_READ)),
    db: Session = Depends(get_db),
) -> Page[PayoutOut]:
    rows, total = service.list_payouts(db, ctx.supplier.id, pg.offset, pg.page_size)
    return _page([PayoutOut.model_validate(x) for x in rows], total, pg)


# ================================================================ platform finance desk

FINANCE = require_platform(P.ADMIN_FINANCE_MANAGE)


@admin_finance_router.get("/overview", response_model=OverviewOut)
def admin_overview(_: Principal = Depends(FINANCE), db: Session = Depends(get_db)) -> OverviewOut:
    return OverviewOut(**service.overview(db))


@admin_finance_router.get("/entries", response_model=Page[EntryOut])
def admin_entries(
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> Page[EntryOut]:
    rows, total = service.list_entries(db, pg.offset, pg.page_size)
    return _page([EntryOut(**r) for r in rows], total, pg)


@admin_finance_router.get("/payments", response_model=Page[PaymentOut])
def admin_payments(
    payment_status: str | None = Query(default=None, alias="status", pattern=PAYMENT_STATUS),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> Page[PaymentOut]:
    rows, total = service.list_payments(db, {}, payment_status, pg.offset, pg.page_size)
    return _page([PaymentOut.model_validate(p) for p in rows], total, pg)


@admin_finance_router.get("/refunds", response_model=Page[RefundOut])
def admin_refunds(
    refund_status: str | None = Query(default=None, alias="status", pattern=REFUND_STATUS),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> Page[RefundOut]:
    rows, total = service.list_refunds(db, refund_status, pg.offset, pg.page_size)
    return _page([RefundOut.model_validate(r) for r in rows], total, pg)


@admin_finance_router.post("/refunds/{refund_id}/process", response_model=RefundOut)
def admin_process_refund(
    refund_id: uuid.UUID,
    _: Principal = Depends(FINANCE),
) -> RefundOut:
    """Execute a pending (or retry a failed) gateway refund. Runs in its own transactions."""
    return RefundOut.model_validate(service.process_refund(refund_id))


@admin_finance_router.post(
    "/psp-settlements", response_model=EntryOut, status_code=status.HTTP_201_CREATED
)
def admin_psp_settlement(
    body: SettlementIn,
    request: Request,
    principal: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> EntryOut:
    """Record money the gateway (PSP) actually deposited into TravelNet's bank account."""
    e = service.record_psp_settlement(
        db, principal.user.id, body.amount, body.bank_reference, body.settled_on, _client(request)
    )
    rows, _total = service.list_entries(db, 0, 1)
    return EntryOut(**next(r for r in rows if r["id"] == e.id))


@admin_finance_router.get("/suppliers", response_model=list[SupplierPositionRow])
def admin_supplier_positions(
    _: Principal = Depends(FINANCE), db: Session = Depends(get_db)
) -> list[SupplierPositionRow]:
    return [SupplierPositionRow(**r) for r in service.supplier_positions(db)]


@admin_finance_router.get("/payouts", response_model=Page[PayoutOut])
def admin_payouts(
    supplier_id: uuid.UUID | None = None,
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> Page[PayoutOut]:
    rows, total = service.list_payouts(db, supplier_id, pg.offset, pg.page_size)
    return _page([PayoutOut.model_validate(x) for x in rows], total, pg)


@admin_finance_router.post(
    "/payouts", response_model=PayoutOut, status_code=status.HTTP_201_CREATED
)
def admin_record_payout(
    body: PayoutIn,
    request: Request,
    principal: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> PayoutOut:
    """Record a bank transfer to a supplier that was ALREADY made outside TravelNet (with its
    bank reference). TravelNet never initiates or simulates transfers."""
    p = service.record_payout(
        db,
        principal.user.id,
        body.supplier_id,
        body.amount,
        body.bank_reference,
        body.paid_on,
        body.note,
        _client(request),
    )
    return PayoutOut.model_validate(p)


@admin_finance_router.put("/agencies/{agency_id}/credit-limit", response_model=WalletOut)
def admin_credit_limit(
    agency_id: uuid.UUID,
    body: CreditLimitIn,
    request: Request,
    principal: Principal = Depends(FINANCE),
    db: Session = Depends(get_db),
) -> WalletOut:
    if db.get(Agency, agency_id) is None:
        raise NotFound("Agency not found", code="agency_not_found")
    return WalletOut(
        **service.set_credit_limit(
            db, principal.user.id, agency_id, body.credit_limit, body.reason, _client(request)
        )
    )


@admin_finance_router.get("/agencies/{agency_id}/wallet", response_model=WalletOut)
def admin_agency_wallet(
    agency_id: uuid.UUID, _: Principal = Depends(FINANCE), db: Session = Depends(get_db)
) -> WalletOut:
    return WalletOut(**service.wallet_summary(db, agency_id))
