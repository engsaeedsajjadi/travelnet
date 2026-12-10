"""Booking endpoints for agencies (B2B), customers (B2C), suppliers and platform staff.

Creating a booking requires an ``Idempotency-Key`` header: a retried request with the same key
and body returns the original booking (200) instead of creating a second one (201).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy.orm import Session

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
from app.core.db import get_db
from app.core.pagination import Page, PageParams, page_params
from app.modules.bookings import service
from app.modules.bookings.models import Booking
from app.modules.bookings.schemas import (
    BookingCreateIn,
    BookingOut,
    BookingSummaryOut,
    CancelIn,
    CancellationQuoteOut,
    ConfirmIn,
    PassengerDocumentOut,
    RejectIn,
)
from app.modules.identity.rbac import P
from app.modules.identity.router import _client

agency_bookings_router = APIRouter(prefix="/agencies/current/bookings", tags=["bookings"])
customer_bookings_router = APIRouter(prefix="/me/bookings", tags=["bookings"])
supplier_bookings_router = APIRouter(prefix="/suppliers/current/bookings", tags=["bookings"])
admin_bookings_router = APIRouter(prefix="/admin/bookings", tags=["admin"])

BOOKING_STATUS = "^(pending_supplier|confirmed|rejected|cancelled|expired)$"
IDEMPOTENCY_KEY = Header(
    alias="Idempotency-Key",
    min_length=8,
    max_length=128,
    pattern=r"^[A-Za-z0-9_\-:.]+$",
    description="Unique per booking attempt; reuse it when retrying the same request.",
)


def _page(db: Session, rows: list[Booking], total: int, pg: PageParams) -> Page[BookingSummaryOut]:
    return Page(
        items=service.booking_summaries(db, rows),
        total=total,
        page=pg.page,
        page_size=pg.page_size,
    )


def _create(
    db: Session,
    owner: service.Owner,
    body: BookingCreateIn,
    key: str,
    request: Request,
    response: Response,
) -> BookingOut:
    b, created = service.create_booking(db, owner, body, key, _client(request))
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return service.booking_out(db, b)


# ================================================================ agency (B2B)


@agency_bookings_router.post("", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def agency_create_booking(
    body: BookingCreateIn,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> BookingOut:
    """Book catalogue products or a price lock. Instant products with TravelNet capacity are
    confirmed from the supplier's allotment; everything else waits for the supplier. No
    payment is taken here, and a payment never confirms a booking."""
    owner = service.Owner(user=t.principal.user, agency=t.agency)
    return _create(db, owner, body, idempotency_key, request, response)


@agency_bookings_router.get("", response_model=Page[BookingSummaryOut])
def agency_bookings(
    booking_status: str | None = Query(default=None, alias="status", pattern=BOOKING_STATUS),
    q: str | None = Query(default=None, max_length=100),
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> Page[BookingSummaryOut]:
    rows, total = service.list_bookings(
        db, {"agency_id": t.agency.id}, booking_status, q, pg.offset, pg.page_size
    )
    return _page(db, rows, total, pg)


@agency_bookings_router.get("/{booking_id}", response_model=BookingOut)
def agency_booking(
    booking_id: uuid.UUID,
    t: TenantContext = Depends(require_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> BookingOut:
    service.expire_holds(db)
    return service.booking_out(db, service.get_booking(db, booking_id, agency_id=t.agency.id))


@agency_bookings_router.get("/{booking_id}/cancellation-quote", response_model=CancellationQuoteOut)
def agency_cancellation_quote(
    booking_id: uuid.UUID,
    t: TenantContext = Depends(require_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> CancellationQuoteOut:
    b = service.get_booking(db, booking_id, agency_id=t.agency.id)
    return service.cancellation_quote(db, b)


@agency_bookings_router.post("/{booking_id}/cancel", response_model=BookingOut)
def agency_cancel(
    booking_id: uuid.UUID,
    body: CancelIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> BookingOut:
    b = service.owner_cancel(
        db,
        {"agency_id": t.agency.id},
        "agency",
        t.principal.user.id,
        booking_id,
        body.reason,
        body.version,
        _client(request),
    )
    return service.booking_out(db, b)


@agency_bookings_router.get(
    "/{booking_id}/passengers/{passenger_id}/document", response_model=PassengerDocumentOut
)
def agency_passenger_document(
    booking_id: uuid.UUID,
    passenger_id: uuid.UUID,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> PassengerDocumentOut:
    """Full document number. Every view is written to the security audit log."""
    b = service.get_booking(db, booking_id, agency_id=t.agency.id)
    kind, number = service.passenger_document(
        db, b, passenger_id, t.principal.user.id, _client(request)
    )
    return PassengerDocumentOut(
        passenger_id=passenger_id, document_type=kind, document_number=number
    )


# ================================================================ customer (B2C)


@customer_bookings_router.post("", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def customer_create_booking(
    body: BookingCreateIn,
    request: Request,
    response: Response,
    idempotency_key: str = IDEMPOTENCY_KEY,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> BookingOut:
    """Book public products at the B2C price. Same confirmation rules as agency bookings."""
    owner = service.Owner(user=principal.user, agency=None)
    return _create(db, owner, body, idempotency_key, request, response)


@customer_bookings_router.get("", response_model=Page[BookingSummaryOut])
def customer_bookings(
    booking_status: str | None = Query(default=None, alias="status", pattern=BOOKING_STATUS),
    pg: PageParams = Depends(page_params),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> Page[BookingSummaryOut]:
    rows, total = service.list_bookings(
        db, {"customer_user_id": principal.user.id}, booking_status, None, pg.offset, pg.page_size
    )
    return _page(db, rows, total, pg)


@customer_bookings_router.get("/{booking_id}", response_model=BookingOut)
def customer_booking(
    booking_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> BookingOut:
    b = service.get_booking(db, booking_id, customer_user_id=principal.user.id)
    return service.booking_out(db, b)


@customer_bookings_router.get(
    "/{booking_id}/cancellation-quote", response_model=CancellationQuoteOut
)
def customer_cancellation_quote(
    booking_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> CancellationQuoteOut:
    b = service.get_booking(db, booking_id, customer_user_id=principal.user.id)
    return service.cancellation_quote(db, b)


@customer_bookings_router.post("/{booking_id}/cancel", response_model=BookingOut)
def customer_cancel(
    booking_id: uuid.UUID,
    body: CancelIn,
    request: Request,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> BookingOut:
    b = service.owner_cancel(
        db,
        {"customer_user_id": principal.user.id},
        "customer",
        principal.user.id,
        booking_id,
        body.reason,
        body.version,
        _client(request),
    )
    return service.booking_out(db, b)


# ================================================================ supplier


@supplier_bookings_router.get("", response_model=Page[BookingSummaryOut])
def supplier_bookings(
    booking_status: str | None = Query(default=None, alias="status", pattern=BOOKING_STATUS),
    q: str | None = Query(default=None, max_length=100),
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> Page[BookingSummaryOut]:
    rows, total = service.list_bookings(
        db, {"supplier_id": ctx.supplier.id}, booking_status, q, pg.offset, pg.page_size
    )
    return _page(db, rows, total, pg)


@supplier_bookings_router.get("/{booking_id}", response_model=BookingOut)
def supplier_booking(
    booking_id: uuid.UUID,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> BookingOut:
    service.expire_holds(db)
    b = service.get_booking(db, booking_id, supplier_id=ctx.supplier.id)
    return service.booking_out(db, b)


@supplier_bookings_router.post("/{booking_id}/confirm", response_model=BookingOut)
def supplier_confirm(
    booking_id: uuid.UUID,
    body: ConfirmIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_BOOKINGS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> BookingOut:
    """Confirm the reservation on the supplier's side (held capacity becomes sold)."""
    b = service.supplier_confirm(
        db,
        ctx.supplier.id,
        ctx.principal.user.id,
        booking_id,
        body.supplier_reference,
        body.note,
        _client(request),
    )
    return service.booking_out(db, b)


@supplier_bookings_router.post("/{booking_id}/reject", response_model=BookingOut)
def supplier_reject(
    booking_id: uuid.UUID,
    body: RejectIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> BookingOut:
    b = service.supplier_reject(
        db, ctx.supplier.id, ctx.principal.user.id, booking_id, body.reason, _client(request)
    )
    return service.booking_out(db, b)


@supplier_bookings_router.get(
    "/{booking_id}/passengers/{passenger_id}/document", response_model=PassengerDocumentOut
)
def supplier_passenger_document(
    booking_id: uuid.UUID,
    passenger_id: uuid.UUID,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_BOOKINGS_MANAGE)),
    db: Session = Depends(get_db),
) -> PassengerDocumentOut:
    """Full document number, for issuing the service. Every view is security-audited."""
    b = service.get_booking(db, booking_id, supplier_id=ctx.supplier.id)
    kind, number = service.passenger_document(
        db, b, passenger_id, ctx.principal.user.id, _client(request)
    )
    return PassengerDocumentOut(
        passenger_id=passenger_id, document_type=kind, document_number=number
    )


# ================================================================ platform


@admin_bookings_router.get("", response_model=Page[BookingSummaryOut])
def admin_bookings(
    booking_status: str | None = Query(default=None, alias="status", pattern=BOOKING_STATUS),
    q: str | None = Query(default=None, max_length=100),
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_BOOKINGS_READ)),
    db: Session = Depends(get_db),
) -> Page[BookingSummaryOut]:
    owner = {
        k: v for k, v in (("agency_id", agency_id), ("supplier_id", supplier_id)) if v is not None
    }
    rows, total = service.list_bookings(db, owner, booking_status, q, pg.offset, pg.page_size)
    return _page(db, rows, total, pg)


@admin_bookings_router.get("/{booking_id}", response_model=BookingOut)
def admin_booking(
    booking_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_BOOKINGS_READ)),
    db: Session = Depends(get_db),
) -> BookingOut:
    return service.booking_out(db, service.get_booking(db, booking_id))
