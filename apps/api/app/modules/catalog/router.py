from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import Select, func, select, union
from sqlalchemy.orm import Session

from app.core.auth import Principal, SupplierContext, require_platform, require_supplier
from app.core.db import get_db
from app.core.errors import NotFound
from app.core.pagination import Page, PageParams, page_params
from app.locale.text import normalize_fa
from app.modules.catalog import service
from app.modules.catalog.models import (
    BusDetails,
    FlightDetails,
    HotelDetails,
    Inventory,
    InventoryHistory,
    PricingRule,
    TourDetails,
    TrainDetails,
    TransferDetails,
    TravelProduct,
)
from app.modules.catalog.schemas import (
    CityOut,
    InventoryHistoryOut,
    InventoryIn,
    InventoryOut,
    InventoryUpdateIn,
    ModerationIn,
    PricingRuleIn,
    PricingRuleOut,
    ProductCreateIn,
    ProductOut,
    ProductUpdateIn,
    ProvinceOut,
    QuoteOut,
)
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.reference.models import City, Province

supplier_catalog_router = APIRouter(prefix="/suppliers/current", tags=["supplier-catalog"])
catalog_router = APIRouter(prefix="/catalog", tags=["catalog"])
admin_catalog_router = APIRouter(prefix="/admin/catalog", tags=["admin"])
reference_router = APIRouter(prefix="/reference", tags=["reference"])

SERVICE_PATTERN = "^(flight|train|bus|hotel|tour|transfer)$"


def page_products(db: Session, stmt: object, pg: PageParams) -> Page[ProductOut]:
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()  # type: ignore[attr-defined]
    rows = list(
        db.execute(
            stmt.order_by(TravelProduct.created_at.desc())  # type: ignore[attr-defined]
            .offset(pg.offset)
            .limit(pg.page_size)
        ).scalars()
    )
    loaded = service.preload(db, rows)
    items = [service.product_out(db, p) for p in rows]
    del loaded
    return Page(
        items=items,
        total=total,
        page=pg.page,
        page_size=pg.page_size,
    )


def filter_products(
    stmt: Select[Any],
    *,
    service_type: str | None,
    q: str | None,
    city_id: uuid.UUID | None,
    origin_city_id: uuid.UUID | None,
    destination_city_id: uuid.UUID | None,
    origin_iata: str | None,
    destination_iata: str | None,
    on: date | None,
) -> Select[Any]:
    """Search filters shared by the public catalogue and the agency marketplace."""
    if service_type:
        stmt = stmt.where(TravelProduct.service_type == service_type)
    if q:
        stmt = stmt.where(TravelProduct.search_text.contains(normalize_fa(q)))
    if on:
        stmt = stmt.where(TravelProduct.valid_from <= on).where(
            (TravelProduct.valid_to.is_(None)) | (TravelProduct.valid_to >= on)
        )
    if city_id:
        ids = union(
            select(HotelDetails.product_id).where(HotelDetails.city_id == city_id),
            select(TransferDetails.product_id).where(TransferDetails.city_id == city_id),
            select(TourDetails.product_id).where(TourDetails.destination_city_id == city_id),
        )
        stmt = stmt.where(TravelProduct.id.in_(ids))
    if origin_city_id or destination_city_id:
        sub = []
        for model in (TrainDetails, BusDetails):
            s = select(model.product_id)
            if origin_city_id:
                s = s.where(model.origin_city_id == origin_city_id)
            if destination_city_id:
                s = s.where(model.destination_city_id == destination_city_id)
            sub.append(s)
        stmt = stmt.where(TravelProduct.id.in_(sub[0].union(sub[1])))
    if origin_iata or destination_iata:
        f = select(FlightDetails.product_id)
        if origin_iata:
            f = f.where(FlightDetails.origin_iata == origin_iata)
        if destination_iata:
            f = f.where(FlightDetails.destination_iata == destination_iata)
        stmt = stmt.where(TravelProduct.id.in_(f))
    return stmt


# ---------------------------------------------------------------- supplier: products


@supplier_catalog_router.get("/products", response_model=Page[ProductOut])
def list_my_products(
    product_status: str | None = Query(default=None, alias="status", max_length=20),
    service_type: str | None = Query(default=None, pattern=SERVICE_PATTERN),
    pg: PageParams = Depends(page_params),
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> Page[ProductOut]:
    stmt = select(TravelProduct).where(TravelProduct.supplier_id == ctx.supplier_id)
    if product_status:
        stmt = stmt.where(TravelProduct.status == product_status)
    if service_type:
        stmt = stmt.where(TravelProduct.service_type == service_type)
    return page_products(db, stmt, pg)


@supplier_catalog_router.post(
    "/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED
)
def create_product(
    body: ProductCreateIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PRODUCTS_MANAGE)),
    db: Session = Depends(get_db),
) -> ProductOut:
    return service.product_out(db, service.create_product(db, ctx, body, _client(request)))


@supplier_catalog_router.get("/products/{product_id}", response_model=ProductOut)
def get_my_product(
    product_id: uuid.UUID,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> ProductOut:
    return service.product_out(db, service.get_own_product(db, ctx, product_id))


@supplier_catalog_router.patch("/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: uuid.UUID,
    body: ProductUpdateIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PRODUCTS_MANAGE)),
    db: Session = Depends(get_db),
) -> ProductOut:
    return service.product_out(
        db, service.update_product(db, ctx, product_id, body, _client(request))
    )


# ---------------------------------------------------------------- supplier: inventory


@supplier_catalog_router.get("/products/{product_id}/inventory", response_model=list[InventoryOut])
def list_inventory(
    product_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> list[InventoryOut]:
    service.get_own_product(db, ctx, product_id)
    stmt = select(Inventory).where(Inventory.product_id == product_id)
    if date_from:
        stmt = stmt.where(Inventory.service_date >= date_from)
    if date_to:
        stmt = stmt.where(Inventory.service_date <= date_to)
    rows = db.execute(
        stmt.order_by(Inventory.service_date, Inventory.unit_code).limit(1000)
    ).scalars()
    return [service.inventory_out(i) for i in rows]


@supplier_catalog_router.post(
    "/products/{product_id}/inventory",
    response_model=InventoryOut,
    status_code=status.HTTP_201_CREATED,
)
def create_inventory(
    product_id: uuid.UUID,
    body: InventoryIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
) -> InventoryOut:
    return service.inventory_out(
        service.create_inventory(db, ctx, product_id, body, _client(request))
    )


@supplier_catalog_router.patch("/inventory/{inventory_id}", response_model=InventoryOut)
def update_inventory(
    inventory_id: uuid.UUID,
    body: InventoryUpdateIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_INVENTORY_MANAGE)),
    db: Session = Depends(get_db),
) -> InventoryOut:
    return service.inventory_out(service.set_total(db, ctx, inventory_id, body, _client(request)))


@supplier_catalog_router.get(
    "/inventory/{inventory_id}/history", response_model=list[InventoryHistoryOut]
)
def inventory_history(
    inventory_id: uuid.UUID,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> list[InventoryHistory]:
    service.get_own_inventory(db, ctx, inventory_id)
    return list(
        db.execute(
            select(InventoryHistory)
            .where(InventoryHistory.inventory_id == inventory_id)
            .order_by(InventoryHistory.created_at.desc())
            .limit(500)
        ).scalars()
    )


# ---------------------------------------------------------------- supplier: pricing


@supplier_catalog_router.get(
    "/products/{product_id}/pricing-rules", response_model=list[PricingRuleOut]
)
def list_rules(
    product_id: uuid.UUID,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> list[PricingRule]:
    service.get_own_product(db, ctx, product_id)
    return list(
        db.execute(
            select(PricingRule)
            .where(PricingRule.product_id == product_id)
            .order_by(PricingRule.valid_from, PricingRule.priority.desc())
        ).scalars()
    )


@supplier_catalog_router.post(
    "/products/{product_id}/pricing-rules",
    response_model=PricingRuleOut,
    status_code=status.HTTP_201_CREATED,
)
def create_rule(
    product_id: uuid.UUID,
    body: PricingRuleIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PRICING_MANAGE)),
    db: Session = Depends(get_db),
) -> PricingRule:
    return service.create_rule(db, ctx, product_id, body, _client(request))


@supplier_catalog_router.put("/pricing-rules/{rule_id}", response_model=PricingRuleOut)
def update_rule(
    rule_id: uuid.UUID,
    body: PricingRuleIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PRICING_MANAGE)),
    db: Session = Depends(get_db),
) -> PricingRule:
    return service.update_rule(db, ctx, rule_id, body, _client(request))


# ---------------------------------------------------------------- public catalog


@catalog_router.get("/products", response_model=Page[ProductOut])
def browse_products(
    service_type: str | None = Query(default=None, pattern=SERVICE_PATTERN),
    q: str | None = Query(default=None, max_length=100),
    city_id: uuid.UUID | None = None,
    origin_city_id: uuid.UUID | None = None,
    destination_city_id: uuid.UUID | None = None,
    origin_iata: str | None = Query(default=None, pattern="^[A-Z]{3}$"),
    destination_iata: str | None = Query(default=None, pattern="^[A-Z]{3}$"),
    on: date | None = Query(default=None, description="Product valid on this date"),
    pg: PageParams = Depends(page_params),
    db: Session = Depends(get_db),
) -> Page[ProductOut]:
    """Published public products only (B2B products appear in the agency marketplace)."""
    stmt = select(TravelProduct).where(
        TravelProduct.status == "published", TravelProduct.visibility == "public"
    )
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


def _visible_product(db: Session, product_id: uuid.UUID) -> TravelProduct:
    p = db.execute(
        select(TravelProduct).where(
            TravelProduct.id == product_id,
            TravelProduct.status == "published",
            TravelProduct.visibility == "public",
        )
    ).scalar_one_or_none()
    if p is None:
        raise NotFound("Product not found")
    return p


@catalog_router.get("/products/{product_id}", response_model=ProductOut)
def product_detail(product_id: uuid.UUID, db: Session = Depends(get_db)) -> ProductOut:
    return service.product_out(db, _visible_product(db, product_id))


@catalog_router.get("/products/{product_id}/availability", response_model=list[InventoryOut])
def product_availability(
    product_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
) -> list[InventoryOut]:
    _visible_product(db, product_id)
    stmt = select(Inventory).where(Inventory.product_id == product_id)
    if date_from:
        stmt = stmt.where(Inventory.service_date >= date_from)
    if date_to:
        stmt = stmt.where(Inventory.service_date <= date_to)
    rows = db.execute(stmt.order_by(Inventory.service_date).limit(400)).scalars()
    return [service.inventory_out(i) for i in rows]


@catalog_router.get("/products/{product_id}/quote", response_model=QuoteOut)
def product_quote(
    product_id: uuid.UUID,
    service_date: date,
    unit_code: str | None = Query(default=None, max_length=32),
    adults: int = Query(default=0, ge=0, le=50),
    children: int = Query(default=0, ge=0, le=50),
    infants: int = Query(default=0, ge=0, le=50),
    units: int = Query(default=0, ge=0, le=50),
    db: Session = Depends(get_db),
) -> QuoteOut:
    p = _visible_product(db, product_id)
    return service.quote(
        db,
        p,
        service_date=service_date,
        unit_code=unit_code,
        channel="b2c",
        pax={"adult": adults, "child": children, "infant": infants, "unit": units},
    )


# ---------------------------------------------------------------- admin moderation


@admin_catalog_router.get("/products", response_model=Page[ProductOut])
def admin_list_products(
    product_status: str | None = Query(default=None, alias="status", max_length=20),
    supplier_id: uuid.UUID | None = None,
    service_type: str | None = Query(default=None, pattern=SERVICE_PATTERN),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_CATALOG_MODERATE)),
    db: Session = Depends(get_db),
) -> Page[ProductOut]:
    stmt = select(TravelProduct)
    if product_status:
        stmt = stmt.where(TravelProduct.status == product_status)
    if supplier_id:
        stmt = stmt.where(TravelProduct.supplier_id == supplier_id)
    if service_type:
        stmt = stmt.where(TravelProduct.service_type == service_type)
    return page_products(db, stmt, pg)


@admin_catalog_router.post("/products/{product_id}/{action}", response_model=ProductOut)
def admin_product_action(
    product_id: uuid.UUID,
    action: str,
    body: ModerationIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_CATALOG_MODERATE)),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Actions: publish, reject, suspend, reinstate."""
    return service.product_out(
        db, service.admin_transition(db, p, product_id, action, body.note, _client(request))
    )


# ---------------------------------------------------------------- reference data


@reference_router.get("/provinces", response_model=list[ProvinceOut])
def provinces(db: Session = Depends(get_db)) -> list[Province]:
    return list(db.execute(select(Province).order_by(Province.name_fa)).scalars())


@reference_router.get("/cities", response_model=list[CityOut])
def cities(
    province_code: str | None = Query(default=None, max_length=8),
    q: str | None = Query(default=None, max_length=80),
    has_airport: bool | None = None,
    db: Session = Depends(get_db),
) -> list[City]:
    stmt = select(City)
    if province_code:
        stmt = stmt.where(City.province_code == province_code)
    if q:
        stmt = stmt.where(City.search_text.contains(normalize_fa(q)))
    if has_airport:
        stmt = stmt.where(City.iata_code.is_not(None))
    return list(
        db.execute(stmt.order_by(City.is_capital.desc(), City.name_fa).limit(200)).scalars()
    )


@supplier_catalog_router.post("/products/{product_id}/{action}", response_model=ProductOut)
def product_action(
    product_id: uuid.UUID,
    action: str,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_PRODUCTS_MANAGE)),
    db: Session = Depends(get_db),
) -> ProductOut:
    """Actions: submit (for review), withdraw, archive."""
    return service.product_out(
        db, service.supplier_transition(db, ctx, product_id, action, _client(request))
    )
