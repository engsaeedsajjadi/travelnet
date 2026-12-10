from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import (
    Principal,
    SupplierContext,
    TenantContext,
    require_agency,
    require_platform,
    require_supplier,
    require_verified_agency,
)
from app.core.db import get_db
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.modules.bookings import service as booking_service
from app.modules.bookings.schemas import AvailabilityOut
from app.modules.catalog import service as catalog_service
from app.modules.catalog.models import TravelProduct
from app.modules.catalog.router import SERVICE_PATTERN, filter_products, page_products
from app.modules.catalog.schemas import ProductOut, QuoteOut
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.marketplace import service
from app.modules.marketplace.models import Notification, PriceLock, Rfq
from app.modules.marketplace.schemas import (
    AcceptOut,
    AgencyDirectoryOut,
    AgencyPartnershipRequestIn,
    AgreeIn,
    CounterIn,
    NotificationOut,
    NotificationPage,
    OfferDecisionIn,
    OfferIn,
    OfferOut,
    PartnershipActionIn,
    PartnershipOut,
    PartnershipTermsIn,
    PriceLockOut,
    RfqDetailOut,
    RfqIn,
    RfqOut,
    SupplierDirectoryOut,
    SupplierPartnershipInviteIn,
    SupplierRfqOut,
)

marketplace_router = APIRouter(prefix="/marketplace", tags=["marketplace"])
supplier_marketplace_router = APIRouter(prefix="/suppliers/current", tags=["supplier-marketplace"])
admin_marketplace_router = APIRouter(prefix="/admin/marketplace", tags=["admin"])
notifications_router = APIRouter(tags=["notifications"])

PARTNERSHIP_STATUS = "^(pending|active|rejected|cancelled|terminated)$"
RFQ_STATUS = "^(open|awarded|cancelled)$"
OFFER_STATUS = "^(pending_agency|pending_supplier|accepted|rejected|declined|withdrawn|expired)$"


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class MarkReadIn(BaseModel):
    id: uuid.UUID | None = None


def _page[T](items: list[T], total: int, pg: PageParams) -> Page[T]:
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


# ================================================================ agency side

# ---------------------------------------------------------------- B2B product listing


@marketplace_router.get("/products", response_model=Page[ProductOut])
def b2b_products(
    service_type: str | None = Query(default=None, pattern=SERVICE_PATTERN),
    q: str | None = Query(default=None, max_length=100),
    city_id: uuid.UUID | None = None,
    origin_city_id: uuid.UUID | None = None,
    destination_city_id: uuid.UUID | None = None,
    origin_iata: str | None = Query(default=None, pattern="^[A-Z]{3}$"),
    destination_iata: str | None = Query(default=None, pattern="^[A-Z]{3}$"),
    on: date | None = None,
    supplier_id: uuid.UUID | None = None,
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> Page[ProductOut]:
    """Published products an agency may sell: public, b2b, and private products of suppliers
    it has an active partnership with (visibility is enforced by RLS)."""
    stmt = select(TravelProduct).where(TravelProduct.status == "published")
    if supplier_id:
        stmt = stmt.where(TravelProduct.supplier_id == supplier_id)
    stmt = filter_products(
        stmt,
        service_type=service_type,
        q=q,
        city_id=city_id,
        origin_city_id=origin_city_id,
        destination_city_id=destination_city_id,
        origin_iata=origin_iata,
        destination_iata=destination_iata,
        on=on,
    )
    return page_products(db, stmt, pg)


def _b2b_product(db: Session, product_id: uuid.UUID) -> TravelProduct:
    p = db.execute(
        select(TravelProduct).where(
            TravelProduct.id == product_id, TravelProduct.status == "published"
        )
    ).scalar_one_or_none()
    if p is None:
        raise NotFound("Product not found")
    return p


@marketplace_router.get("/products/{product_id}", response_model=ProductOut)
def b2b_product(
    product_id: uuid.UUID,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> ProductOut:
    return catalog_service.product_out(db, _b2b_product(db, product_id))


@marketplace_router.get("/products/{product_id}/quote", response_model=QuoteOut)
def b2b_quote(
    product_id: uuid.UUID,
    service_date: date,
    unit_code: str | None = Query(default=None, max_length=32),
    adults: int = Query(default=0, ge=0, le=50),
    children: int = Query(default=0, ge=0, le=50),
    infants: int = Query(default=0, ge=0, le=50),
    units: int = Query(default=0, ge=0, le=50),
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> QuoteOut:
    """Agency (b2b channel) price. Not final: the booking phase re-prices and confirms."""
    return catalog_service.quote(
        db,
        _b2b_product(db, product_id),
        service_date=service_date,
        unit_code=unit_code,
        channel="b2b",
        pax={"adult": adults, "child": children, "infant": infants, "unit": units},
    )


@marketplace_router.get("/products/{product_id}/availability", response_model=list[AvailabilityOut])
def b2b_availability(
    product_id: uuid.UUID,
    service_date: date,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> list[AvailabilityOut]:
    """Units with TravelNet-managed capacity on a date. An empty list means the supplier
    checks availability itself when confirming the booking request."""
    return booking_service.availability(db, _b2b_product(db, product_id), service_date)


@marketplace_router.get("/suppliers", response_model=Page[SupplierDirectoryOut])
def supplier_directory(
    q: str | None = Query(default=None, max_length=100),
    service_type: str | None = Query(default=None, pattern=SERVICE_PATTERN),
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> Page[SupplierDirectoryOut]:
    items, total = service.supplier_directory(
        db, t, q=q, service_type=service_type, offset=pg.offset, limit=pg.page_size
    )
    return _page(items, total, pg)


# ---------------------------------------------------------------- agency partnerships


@marketplace_router.get("/partnerships", response_model=Page[PartnershipOut])
def agency_partnerships(
    partnership_status: str | None = Query(
        default=None, alias="status", pattern=PARTNERSHIP_STATUS
    ),
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> Page[PartnershipOut]:
    rows, total = service.list_partnerships(
        db, {"agency_id": t.agency_id}, partnership_status, pg.offset, pg.page_size
    )
    return _page([service.partnership_out(db, p) for p in rows], total, pg)


@marketplace_router.post(
    "/partnerships", response_model=PartnershipOut, status_code=status.HTTP_201_CREATED
)
def request_partnership(
    body: AgencyPartnershipRequestIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_PARTNERSHIPS_MANAGE)),
    db: Session = Depends(get_db),
) -> PartnershipOut:
    p = service.agency_request_partnership(db, t, body, _client(request))
    return service.partnership_out(db, p)


@marketplace_router.post("/partnerships/{partnership_id}/{action}", response_model=PartnershipOut)
def agency_partnership_action(
    partnership_id: uuid.UUID,
    action: str,
    body: PartnershipActionIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_PARTNERSHIPS_MANAGE)),
    db: Session = Depends(get_db),
) -> PartnershipOut:
    """Actions: accept, reject (an invitation), cancel (own request), terminate."""
    p = service.partnership_action(
        db,
        side="agency",
        actor=t.principal.user_id,
        owner={"agency_id": t.agency_id},
        partnership_id=partnership_id,
        action=action,
        body=body,
        client=_client(request),
    )
    return service.partnership_out(db, p)


# ---------------------------------------------------------------- agency RFQs


@marketplace_router.get("/rfqs", response_model=Page[RfqOut])
def agency_rfqs(
    rfq_status: str | None = Query(default=None, alias="status", pattern=RFQ_STATUS),
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> Page[RfqOut]:
    rows, total = service.list_agency_rfqs(db, t, rfq_status, pg.offset, pg.page_size)
    return _page([service.rfq_out(db, r) for r in rows], total, pg)


@marketplace_router.post("/rfqs", response_model=RfqDetailOut, status_code=status.HTTP_201_CREATED)
def create_rfq(
    body: RfqIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> RfqDetailOut:
    return service.rfq_detail(db, service.create_rfq(db, t, body, _client(request)))


@marketplace_router.get("/rfqs/{rfq_id}", response_model=RfqDetailOut)
def agency_rfq(
    rfq_id: uuid.UUID,
    t: TenantContext = Depends(require_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> RfqDetailOut:
    service.expire_stale(db)
    return service.rfq_detail(db, service.get_agency_rfq(db, t, rfq_id))


@marketplace_router.post("/rfqs/{rfq_id}/cancel", response_model=RfqDetailOut)
def cancel_rfq(
    rfq_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> RfqDetailOut:
    return service.rfq_detail(db, service.cancel_rfq(db, t, rfq_id, body.reason, _client(request)))


@marketplace_router.post("/offers/{offer_id}/counter", response_model=OfferOut)
def agency_counter(
    offer_id: uuid.UUID,
    body: CounterIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> OfferOut:
    return service.offer_out(db, service.agency_counter(db, t, offer_id, body, _client(request)))


@marketplace_router.post("/offers/{offer_id}/reject", response_model=OfferOut)
def agency_reject(
    offer_id: uuid.UUID,
    body: OfferDecisionIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> OfferOut:
    return service.offer_out(db, service.agency_reject(db, t, offer_id, body, _client(request)))


@marketplace_router.post("/offers/{offer_id}/accept", response_model=AcceptOut)
def agency_accept(
    offer_id: uuid.UUID,
    body: OfferDecisionIn,
    request: Request,
    t: TenantContext = Depends(require_verified_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> AcceptOut:
    """Award the RFQ to this offer and lock its price. This is NOT a booking: nothing is
    reserved or confirmed with the supplier until the booking flow (Phase 5) does so."""
    offer, lock = service.agency_accept(db, t, offer_id, body, _client(request))
    return AcceptOut(
        offer=service.offer_out(db, offer), price_lock=PriceLockOut.model_validate(lock)
    )


@marketplace_router.get("/price-locks", response_model=Page[PriceLockOut])
def price_locks(
    lock_status: str | None = Query(
        default=None, alias="status", pattern="^(active|consumed|expired|cancelled)$"
    ),
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_RFQ_MANAGE)),
    db: Session = Depends(get_db),
) -> Page[PriceLockOut]:
    rows, total = service.list_price_locks(db, t, lock_status, pg.offset, pg.page_size)
    return _page([PriceLockOut.model_validate(x) for x in rows], total, pg)


# ================================================================ supplier side


@supplier_marketplace_router.get("/agency-directory", response_model=Page[AgencyDirectoryOut])
def agency_directory(
    q: str | None = Query(default=None, max_length=100),
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PARTNERSHIPS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> Page[AgencyDirectoryOut]:
    items, total = service.agency_directory(db, ctx, q=q, offset=pg.offset, limit=pg.page_size)
    return _page(items, total, pg)


@supplier_marketplace_router.get("/partnerships", response_model=Page[PartnershipOut])
def supplier_partnerships(
    partnership_status: str | None = Query(
        default=None, alias="status", pattern=PARTNERSHIP_STATUS
    ),
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> Page[PartnershipOut]:
    rows, total = service.list_partnerships(
        db, {"supplier_id": ctx.supplier_id}, partnership_status, pg.offset, pg.page_size
    )
    return _page([service.partnership_out(db, p) for p in rows], total, pg)


@supplier_marketplace_router.post(
    "/partnerships", response_model=PartnershipOut, status_code=status.HTTP_201_CREATED
)
def invite_agency(
    body: SupplierPartnershipInviteIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PARTNERSHIPS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> PartnershipOut:
    return service.partnership_out(
        db, service.supplier_invite_agency(db, ctx, body, _client(request))
    )


@supplier_marketplace_router.patch("/partnerships/{partnership_id}", response_model=PartnershipOut)
def update_partnership_terms(
    partnership_id: uuid.UUID,
    body: PartnershipTermsIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PARTNERSHIPS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> PartnershipOut:
    return service.partnership_out(
        db, service.supplier_update_terms(db, ctx, partnership_id, body, _client(request))
    )


@supplier_marketplace_router.post(
    "/partnerships/{partnership_id}/{action}", response_model=PartnershipOut
)
def supplier_partnership_action(
    partnership_id: uuid.UUID,
    action: str,
    body: PartnershipActionIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PARTNERSHIPS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> PartnershipOut:
    """Actions: accept (optionally with commission_bps), reject, cancel, terminate."""
    p = service.partnership_action(
        db,
        side="supplier",
        actor=ctx.principal.user_id,
        owner={"supplier_id": ctx.supplier_id},
        partnership_id=partnership_id,
        action=action,
        body=body,
        client=_client(request),
    )
    return service.partnership_out(db, p)


@supplier_marketplace_router.get("/rfqs", response_model=Page[SupplierRfqOut])
def supplier_rfqs(
    scope: str = Query(default="open", pattern="^(open|mine)$"),
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> Page[SupplierRfqOut]:
    items, total = service.list_supplier_rfqs(db, ctx, scope, pg.offset, pg.page_size)
    return _page(items, total, pg)


@supplier_marketplace_router.get("/rfqs/{rfq_id}", response_model=SupplierRfqOut)
def supplier_rfq(
    rfq_id: uuid.UUID,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> SupplierRfqOut:
    return service.supplier_rfq_out(db, ctx, service.get_supplier_rfq(db, ctx, rfq_id))


@supplier_marketplace_router.post(
    "/rfqs/{rfq_id}/offers", response_model=OfferOut, status_code=status.HTTP_201_CREATED
)
def submit_offer(
    rfq_id: uuid.UUID,
    body: OfferIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> OfferOut:
    return service.offer_out(db, service.submit_offer(db, ctx, rfq_id, body, _client(request)))


@supplier_marketplace_router.get("/offers", response_model=Page[OfferOut])
def supplier_offers(
    offer_status: str | None = Query(default=None, alias="status", pattern=OFFER_STATUS),
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE)),
    db: Session = Depends(get_db),
) -> Page[OfferOut]:
    items, total = service.list_supplier_offers(db, ctx, offer_status, pg.offset, pg.page_size)
    return _page(items, total, pg)


@supplier_marketplace_router.post("/offers/{offer_id}/counter", response_model=OfferOut)
def supplier_counter(
    offer_id: uuid.UUID,
    body: CounterIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> OfferOut:
    return service.offer_out(
        db, service.supplier_counter(db, ctx, offer_id, body, _client(request))
    )


@supplier_marketplace_router.post("/offers/{offer_id}/agree", response_model=OfferOut)
def supplier_agree(
    offer_id: uuid.UUID,
    body: AgreeIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE, verified=True)),
    db: Session = Depends(get_db),
) -> OfferOut:
    return service.offer_out(db, service.supplier_agree(db, ctx, offer_id, body, _client(request)))


@supplier_marketplace_router.post("/offers/{offer_id}/withdraw", response_model=OfferOut)
def supplier_withdraw(
    offer_id: uuid.UUID,
    body: OfferDecisionIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_OFFERS_MANAGE)),
    db: Session = Depends(get_db),
) -> OfferOut:
    return service.offer_out(
        db, service.supplier_withdraw(db, ctx, offer_id, body, _client(request))
    )


# ================================================================ notifications


def _notifications(
    db: Session, recipient: object, unread_only: bool, pg: PageParams
) -> NotificationPage:
    rows, total, unread = service.list_notifications(
        db, recipient, unread_only=unread_only, offset=pg.offset, limit=pg.page_size
    )
    return NotificationPage(
        items=[NotificationOut.model_validate(n) for n in rows],
        total=total,
        unread=unread,
        page=pg.page,
        page_size=pg.page_size,
    )


@notifications_router.get("/agencies/current/notifications", response_model=NotificationPage)
def agency_notifications(
    unread_only: bool = False,
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)),
    db: Session = Depends(get_db),
) -> NotificationPage:
    return _notifications(db, Notification.agency_id == t.agency_id, unread_only, pg)


@notifications_router.post("/agencies/current/notifications/read")
def agency_mark_read(
    body: MarkReadIn,
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return {"updated": service.mark_read(db, Notification.agency_id == t.agency_id, body.id)}


@notifications_router.get("/suppliers/current/notifications", response_model=NotificationPage)
def supplier_notifications(
    unread_only: bool = False,
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> NotificationPage:
    return _notifications(db, Notification.supplier_id == ctx.supplier_id, unread_only, pg)


@notifications_router.post("/suppliers/current/notifications/read")
def supplier_mark_read(
    body: MarkReadIn,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    return {"updated": service.mark_read(db, Notification.supplier_id == ctx.supplier_id, body.id)}


# ================================================================ platform (read-only)


@admin_marketplace_router.get("/rfqs", response_model=Page[RfqOut])
def admin_rfqs(
    rfq_status: str | None = Query(default=None, alias="status", pattern=RFQ_STATUS),
    service_type: str | None = Query(default=None, pattern=SERVICE_PATTERN),
    agency_id: uuid.UUID | None = None,
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> Page[RfqOut]:
    stmt = select(Rfq)
    if rfq_status:
        stmt = stmt.where(Rfq.status == rfq_status)
    if service_type:
        stmt = stmt.where(Rfq.service_type == service_type)
    if agency_id:
        stmt = stmt.where(Rfq.agency_id == agency_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Rfq.created_at.desc()).offset(pg.offset).limit(pg.page_size)
    ).scalars()
    return _page([service.rfq_out(db, r) for r in rows], total, pg)


@admin_marketplace_router.get("/rfqs/{rfq_id}", response_model=RfqDetailOut)
def admin_rfq(
    rfq_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> RfqDetailOut:
    r = db.get(Rfq, rfq_id)
    if r is None:
        raise NotFound("RFQ not found", code="rfq_not_found")
    return service.rfq_detail(db, r)


@admin_marketplace_router.get("/partnerships", response_model=Page[PartnershipOut])
def admin_partnerships(
    partnership_status: str | None = Query(
        default=None, alias="status", pattern=PARTNERSHIP_STATUS
    ),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> Page[PartnershipOut]:
    rows, total = service.list_partnerships(db, None, partnership_status, pg.offset, pg.page_size)
    return _page([service.partnership_out(db, p) for p in rows], total, pg)


@admin_marketplace_router.get("/price-locks", response_model=Page[PriceLockOut])
def admin_price_locks(
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_MARKETPLACE_READ)),
    db: Session = Depends(get_db),
) -> Page[PriceLockOut]:
    stmt = select(PriceLock).order_by(PriceLock.created_at.desc())
    total = db.execute(select(func.count()).select_from(PriceLock)).scalar_one()
    rows = db.execute(stmt.offset(pg.offset).limit(pg.page_size)).scalars()
    return _page([PriceLockOut.model_validate(x) for x in rows], total, pg)


__all__ = [
    "admin_marketplace_router",
    "marketplace_router",
    "notifications_router",
    "supplier_marketplace_router",
]
