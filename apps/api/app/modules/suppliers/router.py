from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import (
    Principal,
    SupplierContext,
    get_principal,
    require_platform,
    require_supplier,
)
from app.core.db import get_db
from app.core.errors import InvalidState, NotFound
from app.core.pagination import Page, PageParams, page_params
from app.integrations.travel.base import provider_classes
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.suppliers import service
from app.modules.suppliers.models import ProviderConnection, Supplier, SupplierContract
from app.modules.suppliers.schemas import (
    CapabilityIn,
    CapabilityOut,
    ConnectionIn,
    ConnectionOut,
    ConnectionUpdateIn,
    ContractIn,
    ContractOut,
    ContractStatusIn,
    ProviderAdapterOut,
    SupplierCreateIn,
    SupplierDecisionIn,
    SupplierMemberAddIn,
    SupplierMemberOut,
    SupplierMembershipOut,
    SupplierMemberUpdateIn,
    SupplierOut,
    SupplierUpdateIn,
)

suppliers_router = APIRouter(prefix="/suppliers", tags=["suppliers"])
admin_suppliers_router = APIRouter(prefix="/admin", tags=["admin"])


@suppliers_router.post("", response_model=SupplierOut, status_code=status.HTTP_201_CREATED)
def register_supplier(
    body: SupplierCreateIn,
    request: Request,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> Supplier:
    return service.register_supplier(db, p, body, _client(request))


@suppliers_router.get("/mine", response_model=list[SupplierMembershipOut])
def my_suppliers(
    p: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> list[SupplierMembershipOut]:
    return [
        SupplierMembershipOut(
            supplier_id=s.id, supplier_name_fa=s.name_fa, supplier_status=s.status, role_code=rc
        )
        for s, rc in service.list_memberships(db, p)
    ]


@suppliers_router.get("/adapters", response_model=list[ProviderAdapterOut])
def list_adapters(
    _: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
) -> list[ProviderAdapterOut]:
    """Provider adapters installed in this deployment (code you can connect to)."""
    return [
        ProviderAdapterOut(
            code=c.code,
            display_name=c.display_name,
            is_sandbox=c.is_sandbox,
            services=sorted(c.services),
            capabilities=sorted(c.capabilities),
            required_credentials=list(c.required_credentials),
        )
        for c in provider_classes().values()
    ]


@suppliers_router.get("/current", response_model=SupplierOut)
def current_supplier(ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ))) -> Supplier:
    return ctx.supplier


@suppliers_router.patch("/current", response_model=SupplierOut)
def update_current_supplier(
    body: SupplierUpdateIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_UPDATE)),
    db: Session = Depends(get_db),
) -> Supplier:
    return service.update_supplier(db, ctx, body, _client(request))


@suppliers_router.post("/current/resubmit", response_model=SupplierOut)
def resubmit_supplier(
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_UPDATE)),
    db: Session = Depends(get_db),
) -> Supplier:
    return service.resubmit(db, ctx, _client(request))


@suppliers_router.get("/current/capabilities", response_model=list[CapabilityOut])
def get_capabilities(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> list[object]:
    return list(service.list_capabilities(db, ctx.supplier_id))


@suppliers_router.put("/current/capabilities", response_model=list[CapabilityOut])
def put_capabilities(
    body: list[CapabilityIn],
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_UPDATE)),
    db: Session = Depends(get_db),
) -> list[object]:
    return list(service.set_capabilities(db, ctx, body, _client(request)))


@suppliers_router.get("/current/members", response_model=list[SupplierMemberOut])
def list_members(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> list[SupplierMemberOut]:
    return service.list_members(db, ctx)


@suppliers_router.post(
    "/current/members", response_model=SupplierMemberOut, status_code=status.HTTP_201_CREATED
)
def add_member(
    body: SupplierMemberAddIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> SupplierMemberOut:
    return service.add_member(db, ctx, body, _client(request))


@suppliers_router.patch("/current/members/{member_id}", response_model=SupplierMemberOut)
def update_member(
    member_id: uuid.UUID,
    body: SupplierMemberUpdateIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> SupplierMemberOut:
    return service.update_member(db, ctx, member_id, body, _client(request))


@suppliers_router.get("/current/contracts", response_model=list[ContractOut])
def list_my_contracts(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_READ)),
    db: Session = Depends(get_db),
) -> list[SupplierContract]:
    return list(
        db.execute(
            select(SupplierContract)
            .where(SupplierContract.supplier_id == ctx.supplier_id)
            .order_by(SupplierContract.created_at.desc())
        ).scalars()
    )


# ---------------------------------------------------------------- connections


@suppliers_router.get("/current/connections", response_model=list[ConnectionOut])
def list_connections(
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_CONNECTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> list[ConnectionOut]:
    rows = db.execute(
        select(ProviderConnection)
        .where(ProviderConnection.supplier_id == ctx.supplier_id)
        .order_by(ProviderConnection.created_at)
    ).scalars()
    return [service.connection_out(c) for c in rows]


@suppliers_router.post(
    "/current/connections", response_model=ConnectionOut, status_code=status.HTTP_201_CREATED
)
def create_connection(
    body: ConnectionIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_CONNECTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> ConnectionOut:
    return service.connection_out(service.create_connection(db, ctx, body, _client(request)))


@suppliers_router.patch("/current/connections/{conn_id}", response_model=ConnectionOut)
def update_connection(
    conn_id: uuid.UUID,
    body: ConnectionUpdateIn,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_CONNECTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> ConnectionOut:
    return service.connection_out(
        service.update_connection(db, ctx, conn_id, body, _client(request))
    )


@suppliers_router.post("/current/connections/{conn_id}/health-check", response_model=ConnectionOut)
def connection_health_check(
    conn_id: uuid.UUID,
    request: Request,
    ctx: SupplierContext = Depends(require_supplier(P.SUPPLIER_CONNECTIONS_MANAGE)),
    db: Session = Depends(get_db),
) -> ConnectionOut:
    return service.connection_out(service.health_check(db, ctx, conn_id, _client(request)))


# ---------------------------------------------------------------- /admin


@admin_suppliers_router.get("/suppliers", response_model=Page[SupplierOut])
def admin_list_suppliers(
    supplier_status: str | None = Query(
        default=None, alias="status", pattern="^(pending_verification|verified|rejected|suspended)$"
    ),
    kind: str | None = Query(default=None, max_length=32),
    q: str | None = Query(default=None, max_length=100),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> Page[SupplierOut]:
    stmt = select(Supplier)
    if supplier_status:
        stmt = stmt.where(Supplier.status == supplier_status)
    if kind:
        stmt = stmt.where(Supplier.kind == kind)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Supplier.name_fa.ilike(like),
                Supplier.legal_name.ilike(like),
                Supplier.slug.ilike(like),
                Supplier.national_id.ilike(like),
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Supplier.created_at.desc()).offset(pg.offset).limit(pg.page_size)
    ).scalars()
    return Page(
        items=[SupplierOut.model_validate(s) for s in rows],
        total=total,
        page=pg.page,
        page_size=pg.page_size,
    )


@admin_suppliers_router.get("/suppliers/{supplier_id}", response_model=SupplierOut)
def admin_get_supplier(
    supplier_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> Supplier:
    s = db.get(Supplier, supplier_id)
    if s is None:
        raise NotFound("Supplier not found")
    return s


@admin_suppliers_router.get(
    "/suppliers/{supplier_id}/connections", response_model=list[ConnectionOut]
)
def admin_supplier_connections(
    supplier_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_INTEGRATIONS_READ)),
    db: Session = Depends(get_db),
) -> list[ConnectionOut]:
    rows = db.execute(
        select(ProviderConnection).where(ProviderConnection.supplier_id == supplier_id)
    ).scalars()
    return [service.connection_out(c) for c in rows]


@admin_suppliers_router.get("/suppliers/{supplier_id}/contracts", response_model=list[ContractOut])
def admin_list_contracts(
    supplier_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_READ)),
    db: Session = Depends(get_db),
) -> list[SupplierContract]:
    return list(
        db.execute(
            select(SupplierContract)
            .where(SupplierContract.supplier_id == supplier_id)
            .order_by(SupplierContract.created_at.desc())
        ).scalars()
    )


@admin_suppliers_router.post(
    "/suppliers/{supplier_id}/contracts",
    response_model=ContractOut,
    status_code=status.HTTP_201_CREATED,
)
def admin_create_contract(
    supplier_id: uuid.UUID,
    body: ContractIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_CONTRACTS_MANAGE)),
    db: Session = Depends(get_db),
) -> SupplierContract:
    return service.create_contract(db, p, supplier_id, body, _client(request))


@admin_suppliers_router.post("/supplier-contracts/{contract_id}/status", response_model=ContractOut)
def admin_contract_status(
    contract_id: uuid.UUID,
    body: ContractStatusIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_CONTRACTS_MANAGE)),
    db: Session = Depends(get_db),
) -> SupplierContract:
    return service.transition_contract(
        db, p, contract_id, body.status, body.reason, _client(request)
    )


_ACTIONS = {
    "verify": "verified",
    "reject": "rejected",
    "suspend": "suspended",
    "reactivate": "verified",
}


@admin_suppliers_router.post("/suppliers/{supplier_id}/{action}", response_model=SupplierOut)
def admin_supplier_decision(
    supplier_id: uuid.UUID,
    action: str,
    body: SupplierDecisionIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_SUPPLIERS_VERIFY)),
    db: Session = Depends(get_db),
) -> Supplier:
    target = _ACTIONS.get(action)
    if target is None:
        raise NotFound("Unknown action")
    if action == "reactivate":
        current = db.get(Supplier, supplier_id)
        if current is not None and current.status != "suspended":
            raise InvalidState("Only a suspended supplier can be reactivated")
    return service.transition_supplier(db, p, supplier_id, target, body.reason, _client(request))
