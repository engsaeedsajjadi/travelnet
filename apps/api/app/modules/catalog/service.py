"""Catalog: products with service-specific details, moderation workflow, inventory with an
append-only history and oversell guard, and pricing-rule based quotes."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import and_, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core import audit
from app.core.auth import Principal, SupplierContext
from app.core.errors import AppError, Conflict, Forbidden, InvalidState, NotFound
from app.locale.text import normalize_fa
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
    InventoryIn,
    InventoryOut,
    InventoryUpdateIn,
    PricingRuleIn,
    ProductCreateIn,
    ProductOut,
    ProductUpdateIn,
    QuoteLine,
    QuoteOut,
    SupplierBrief,
)
from app.modules.identity.service import ClientInfo
from app.modules.subscriptions import service as subscriptions
from app.modules.suppliers.models import Supplier, SupplierContract
from app.modules.suppliers.service import capability_for

DETAIL_MODELS: dict[str, type[Any]] = {
    "flight": FlightDetails,
    "train": TrainDetails,
    "bus": BusDetails,
    "hotel": HotelDetails,
    "tour": TourDetails,
    "transfer": TransferDetails,
}
EDITABLE_STATUSES = {"draft", "rejected", "published"}

# Supplier-driven transitions and platform moderation transitions.
SUPPLIER_ACTIONS: dict[str, tuple[set[str], str]] = {
    "submit": ({"draft", "rejected"}, "pending_review"),
    "withdraw": ({"pending_review"}, "draft"),
    "archive": ({"draft", "rejected", "published", "suspended", "pending_review"}, "archived"),
}
ADMIN_ACTIONS: dict[str, tuple[set[str], str]] = {
    "publish": ({"pending_review"}, "published"),
    "reject": ({"pending_review"}, "rejected"),
    "suspend": ({"published"}, "suspended"),
    "reinstate": ({"suspended"}, "published"),
}


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID,
    product: TravelProduct,
    client: ClientInfo,
    *,
    data: dict[str, Any] | None = None,
    reason: str | None = None,
    category: str = "business",
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        target_type="travel_product",
        target_id=product.id,
        category=category,
        reason=reason,
        data={"supplier_id": str(product.supplier_id), **(data or {})},
        request_id=client.request_id,
        ip=client.ip,
    )


def _search_text(p: TravelProduct, details: dict[str, Any] | None) -> str:
    parts = [p.title_fa, p.title_en or ""]
    if details:
        parts += [
            str(details.get(k) or "")
            for k in (
                "airline_code",
                "flight_number",
                "origin_iata",
                "destination_iata",
                "operator_name",
                "train_number",
                "vehicle_type",
            )
        ]
    return normalize_fa(" ".join(x for x in parts if x))


def load_details(db: Session, p: TravelProduct) -> dict[str, Any] | None:
    model = DETAIL_MODELS[p.service_type]
    row = db.get(model, p.id)
    if row is None:
        return None
    return {
        c.name: getattr(row, c.name)
        for c in model.__table__.columns
        if c.name not in {"product_id"}
    }


def preload(db: Session, products: list[TravelProduct]) -> list[Any]:
    """Load the suppliers and service details of a page of products in one query per table,
    so ``product_out`` finds them in the session instead of querying per row (N+1). The
    session's identity map holds objects weakly: keep the returned list alive while
    serialising."""
    keep: list[Any] = []
    by_type: dict[str, list[Any]] = {}
    for p in products:
        by_type.setdefault(p.service_type, []).append(p.id)
    for service_type, ids in by_type.items():
        model = DETAIL_MODELS[service_type]
        keep += db.execute(select(model).where(model.product_id.in_(ids))).scalars().all()
    supplier_ids = {p.supplier_id for p in products}
    if supplier_ids:
        keep += db.execute(select(Supplier).where(Supplier.id.in_(supplier_ids))).scalars().all()
    return keep


def product_out(db: Session, p: TravelProduct) -> ProductOut:
    s = db.get(Supplier, p.supplier_id)
    brief = SupplierBrief(
        id=p.supplier_id,
        name_fa=s.name_fa if s else "",
        slug=s.slug if s else "",
        rating=s.rating if s else None,
    )
    return ProductOut(
        id=p.id,
        supplier=brief,
        service_type=p.service_type,
        title_fa=p.title_fa,
        title_en=p.title_en,
        description=p.description,
        status=p.status,
        visibility=p.visibility,
        booking_mode=p.booking_mode,
        currency=p.currency,
        valid_from=p.valid_from,
        valid_to=p.valid_to,
        refundable=p.refundable,
        cancellation_rules=p.cancellation_rules,
        moderation_note=p.moderation_note,
        published_at=p.published_at,
        version=p.version,
        details=load_details(db, p),
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _fk_error(exc: IntegrityError) -> AppError:
    msg = str(exc.orig) if exc.orig else str(exc)
    if "foreign key" in msg.lower():
        return AppError(
            "A referenced city does not exist", code="invalid_reference", status_code=422
        )
    return AppError(
        "Product data violates a constraint",
        code="constraint_violation",
        status_code=422,
        details={"constraint": getattr(getattr(exc.orig, "diag", None), "constraint_name", None)},
    )


def create_product(
    db: Session, ctx: SupplierContext, body: ProductCreateIn, client: ClientInfo
) -> TravelProduct:
    service_type = body.details.service_type
    subscriptions.check_limit(
        db,
        "products",
        lambda: subscriptions.count_supplier_products(db, ctx.supplier_id),
        supplier_id=ctx.supplier_id,
    )
    cap = capability_for(db, ctx.supplier_id, service_type)
    if cap is None:
        raise Forbidden(f"Supplier has no '{service_type}' capability", code="capability_missing")
    if body.booking_mode == "instant" and cap.booking_mode != "instant":
        raise Forbidden(
            "Supplier is not approved for instant booking of this service",
            code="instant_not_allowed",
        )
    data = body.model_dump(exclude={"details", "cancellation_rules"})
    data["booking_mode"] = body.booking_mode or cap.booking_mode
    p = TravelProduct(
        id=uuid.uuid4(),
        supplier_id=ctx.supplier_id,
        service_type=service_type,
        created_by=ctx.principal.user_id,
        cancellation_rules=[r.model_dump() for r in body.cancellation_rules],
        **data,
    )
    details = body.details.model_dump(exclude={"service_type"})
    p.search_text = _search_text(p, details)
    db.add(p)
    try:
        db.flush()
        db.add(DETAIL_MODELS[service_type](product_id=p.id, service_type=service_type, **details))
        db.flush()
    except IntegrityError as exc:
        raise _fk_error(exc) from exc
    _audit(
        db,
        "catalog.product.created",
        ctx.principal.user_id,
        p,
        client,
        data={"service_type": service_type},
    )
    return p


def get_own_product(
    db: Session, ctx: SupplierContext, product_id: uuid.UUID, *, for_update: bool = False
) -> TravelProduct:
    stmt = select(TravelProduct).where(
        TravelProduct.id == product_id, TravelProduct.supplier_id == ctx.supplier_id
    )
    if for_update:
        stmt = stmt.with_for_update()
    p = db.execute(stmt).scalar_one_or_none()
    if p is None:
        raise NotFound("Product not found")
    return p


def update_product(  # noqa: PLR0912
    db: Session,
    ctx: SupplierContext,
    product_id: uuid.UUID,
    body: ProductUpdateIn,
    client: ClientInfo,
) -> TravelProduct:
    p = get_own_product(db, ctx, product_id, for_update=True)
    if p.version != body.version:
        raise Conflict(
            "Product was changed by someone else; reload and retry",
            code="version_conflict",
            details={"current_version": p.version},
        )
    if p.status not in EDITABLE_STATUSES:
        raise InvalidState(f"A product in status {p.status} cannot be edited")
    data = body.model_dump(exclude_unset=True, exclude={"version", "details"})
    if data.get("booking_mode") == "instant":
        cap = capability_for(db, ctx.supplier_id, p.service_type)
        if cap is None or cap.booking_mode != "instant":
            raise Forbidden(
                "Supplier is not approved for instant booking of this service",
                code="instant_not_allowed",
            )
    if "cancellation_rules" in data:
        data["cancellation_rules"] = [r.model_dump() for r in body.cancellation_rules or []]
    vf = data.get("valid_from", p.valid_from)
    vt = data.get("valid_to", p.valid_to)
    if vt and vt < vf:
        raise AppError(
            "valid_to must not be before valid_from", code="validation_error", status_code=422
        )
    for k, v in data.items():
        setattr(p, k, v)
    details = None
    if body.details is not None:
        if body.details.service_type != p.service_type:
            raise AppError(
                "Service type of a product cannot change", code="validation_error", status_code=422
            )
        details = body.details.model_dump(exclude={"service_type"})
        row = db.get(DETAIL_MODELS[p.service_type], p.id)
        for k, v in details.items():
            setattr(row, k, v)
    p.search_text = _search_text(p, details or load_details(db, p))
    was_published = p.status == "published"
    if was_published:
        # Material changes to a live product go back through moderation.
        p.status, p.published_at = "pending_review", None
    try:
        db.flush()
    except IntegrityError as exc:
        raise _fk_error(exc) from exc
    except StaleDataError as exc:
        raise Conflict("Product was changed concurrently", code="version_conflict") from exc
    _audit(
        db,
        "catalog.product.updated",
        ctx.principal.user_id,
        p,
        client,
        data={"fields": sorted(body.model_dump(exclude_unset=True)), "re_review": was_published},
    )
    return p


def supplier_transition(
    db: Session, ctx: SupplierContext, product_id: uuid.UUID, action: str, client: ClientInfo
) -> TravelProduct:
    spec = SUPPLIER_ACTIONS.get(action)
    if spec is None:
        raise NotFound("Unknown action")
    p = get_own_product(db, ctx, product_id, for_update=True)
    allowed, target = spec
    if p.status not in allowed:
        raise InvalidState(
            f"Cannot {action} a product in status {p.status}",
            details={"from": p.status, "action": action},
        )
    if action == "submit":
        if ctx.supplier.status != "verified":
            raise Forbidden(
                "Supplier must be verified before submitting products", code="supplier_not_verified"
            )
        if load_details(db, p) is None:
            raise InvalidState("Product details are missing", code="details_missing")
    previous, p.status = p.status, target
    db.flush()
    _audit(
        db,
        f"catalog.product.{action}",
        ctx.principal.user_id,
        p,
        client,
        data={"from": previous, "to": target},
    )
    return p


def _has_active_contract(db: Session, supplier_id: uuid.UUID, on: date) -> bool:
    return (
        db.execute(
            select(SupplierContract.id).where(
                SupplierContract.supplier_id == supplier_id,
                SupplierContract.status == "active",
                SupplierContract.valid_from <= on,
                or_(SupplierContract.valid_to.is_(None), SupplierContract.valid_to >= on),
            )
        ).first()
        is not None
    )


def admin_transition(
    db: Session,
    actor: Principal,
    product_id: uuid.UUID,
    action: str,
    note: str | None,
    client: ClientInfo,
) -> TravelProduct:
    spec = ADMIN_ACTIONS.get(action)
    if spec is None:
        raise NotFound("Unknown action")
    p = db.execute(
        select(TravelProduct).where(TravelProduct.id == product_id).with_for_update()
    ).scalar_one_or_none()
    if p is None:
        raise NotFound("Product not found")
    allowed, target = spec
    if p.status not in allowed:
        raise InvalidState(
            f"Cannot {action} a product in status {p.status}",
            details={"from": p.status, "action": action},
        )
    if action in {"reject", "suspend"} and not note:
        raise AppError("A note is required", code="note_required", status_code=422)
    if target == "published":
        supplier = db.get(Supplier, p.supplier_id)
        if supplier is None or supplier.status != "verified":
            raise InvalidState("Supplier is not verified", code="supplier_not_verified")
        if not _has_active_contract(db, p.supplier_id, datetime.now(UTC).date()):
            raise InvalidState("Supplier has no active contract", code="no_active_contract")
        p.published_at = datetime.now(UTC)
    previous, p.status, p.moderation_note = p.status, target, note
    db.flush()
    _audit(
        db,
        f"admin.catalog.{action}",
        actor.user_id,
        p,
        client,
        category="security",
        data={"from": previous, "to": target},
        reason=note,
    )
    return p


# ---------------------------------------------------------------- inventory


def inventory_out(inv: Inventory) -> InventoryOut:
    return InventoryOut(
        id=inv.id,
        product_id=inv.product_id,
        unit_code=inv.unit_code,
        unit_name=inv.unit_name,
        service_date=inv.service_date,
        total_units=inv.total_units,
        held_units=inv.held_units,
        sold_units=inv.sold_units,
        available_units=inv.total_units - inv.held_units - inv.sold_units,
        version=inv.version,
    )


def _history(
    db: Session,
    inv: Inventory,
    supplier_id: uuid.UUID,
    change: str,
    *,
    actor: uuid.UUID | None,
    d_total: int = 0,
    d_held: int = 0,
    d_sold: int = 0,
    reason: str | None = None,
) -> None:
    # Core insert without RETURNING (append-only table; no UPDATE/DELETE grant).
    db.execute(
        insert(InventoryHistory).values(
            id=uuid.uuid4(),
            inventory_id=inv.id,
            product_id=inv.product_id,
            supplier_id=supplier_id,
            change_type=change,
            delta_total=d_total,
            delta_held=d_held,
            delta_sold=d_sold,
            total_after=inv.total_units,
            actor_user_id=actor,
            reason=reason,
        )
    )


def create_inventory(
    db: Session, ctx: SupplierContext, product_id: uuid.UUID, body: InventoryIn, client: ClientInfo
) -> Inventory:
    p = get_own_product(db, ctx, product_id)
    if p.status == "archived":
        raise InvalidState("Archived products cannot receive inventory")
    inv = Inventory(product_id=p.id, **body.model_dump())
    db.add(inv)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict(
            "Inventory for this unit and date already exists", code="inventory_exists"
        ) from exc
    _history(
        db, inv, ctx.supplier_id, "create", actor=ctx.principal.user_id, d_total=body.total_units
    )
    return inv


def get_own_inventory(db: Session, ctx: SupplierContext, inv_id: uuid.UUID) -> Inventory:
    row = db.execute(
        select(Inventory)
        .join(TravelProduct, TravelProduct.id == Inventory.product_id)
        .where(Inventory.id == inv_id, TravelProduct.supplier_id == ctx.supplier_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("Inventory not found")
    return row


def set_total(
    db: Session,
    ctx: SupplierContext,
    inv_id: uuid.UUID,
    body: InventoryUpdateIn,
    client: ClientInfo,
) -> Inventory:
    inv = get_own_inventory(db, ctx, inv_id)
    if inv.version != body.version:
        raise Conflict(
            "Inventory was changed by someone else; reload and retry",
            code="version_conflict",
            details={"current_version": inv.version},
        )
    committed = inv.held_units + inv.sold_units
    if body.total_units < committed:
        raise InvalidState(
            "Total cannot be lower than held + sold units",
            code="below_committed",
            details={"committed": committed},
        )
    delta = body.total_units - inv.total_units
    inv.total_units = body.total_units
    try:
        db.flush()
    except StaleDataError as exc:
        raise Conflict("Inventory was changed concurrently", code="version_conflict") from exc
    _history(
        db,
        inv,
        ctx.supplier_id,
        "set_total",
        actor=ctx.principal.user_id,
        d_total=delta,
        reason=body.reason,
    )
    return inv


def hold_units(
    db: Session,
    inv_id: uuid.UUID,
    qty: int,
    *,
    supplier_id: uuid.UUID,
    actor: uuid.UUID | None,
    reason: str | None = None,
) -> Inventory:
    """Atomically hold `qty` units. A single conditional UPDATE means two concurrent holds
    can never oversell; the CHECK constraint is the final backstop."""
    if qty <= 0:
        raise AppError("Quantity must be positive", code="validation_error", status_code=422)
    res = db.execute(
        update(Inventory)
        .where(
            Inventory.id == inv_id,
            Inventory.held_units + Inventory.sold_units + qty <= Inventory.total_units,
        )
        .values(held_units=Inventory.held_units + qty, version=Inventory.version + 1)
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:  # type: ignore[attr-defined]
        raise InvalidState("Not enough units available", code="sold_out")
    inv = db.execute(
        select(Inventory).where(Inventory.id == inv_id).execution_options(populate_existing=True)
    ).scalar_one()
    _history(db, inv, supplier_id, "hold", actor=actor, d_held=qty, reason=reason)
    return inv


def release_units(
    db: Session,
    inv_id: uuid.UUID,
    qty: int,
    *,
    supplier_id: uuid.UUID,
    actor: uuid.UUID | None,
    reason: str | None = None,
) -> Inventory:
    res = db.execute(
        update(Inventory)
        .where(Inventory.id == inv_id, Inventory.held_units >= qty)
        .values(held_units=Inventory.held_units - qty, version=Inventory.version + 1)
        .execution_options(synchronize_session=False)
    )
    if qty <= 0 or res.rowcount != 1:  # type: ignore[attr-defined]
        raise InvalidState("Cannot release more units than are held", code="release_invalid")
    inv = db.execute(
        select(Inventory).where(Inventory.id == inv_id).execution_options(populate_existing=True)
    ).scalar_one()
    _history(db, inv, supplier_id, "release", actor=actor, d_held=-qty, reason=reason)
    return inv


def _move_units(
    db: Session,
    inv_id: uuid.UUID,
    qty: int,
    *,
    change: str,
    d_held: int,
    d_sold: int,
    guard: Any,
    supplier_id: uuid.UUID,
    actor: uuid.UUID | None,
    reason: str | None,
) -> Inventory:
    if qty <= 0:
        raise AppError("Quantity must be positive", code="validation_error", status_code=422)
    res = db.execute(
        update(Inventory)
        .where(Inventory.id == inv_id, guard)
        .values(
            held_units=Inventory.held_units + d_held,
            sold_units=Inventory.sold_units + d_sold,
            version=Inventory.version + 1,
        )
        .execution_options(synchronize_session=False)
    )
    if res.rowcount != 1:  # type: ignore[attr-defined]
        code = "sold_out" if change == "sell" and d_held == 0 else "inventory_mismatch"
        raise InvalidState("Inventory does not allow this change", code=code)
    inv = db.execute(
        select(Inventory).where(Inventory.id == inv_id).execution_options(populate_existing=True)
    ).scalar_one()
    _history(db, inv, supplier_id, change, actor=actor, d_held=d_held, d_sold=d_sold, reason=reason)
    return inv


def sell_units(
    db: Session,
    inv_id: uuid.UUID,
    qty: int,
    *,
    from_hold: bool,
    supplier_id: uuid.UUID,
    actor: uuid.UUID | None,
    reason: str | None = None,
) -> Inventory:
    """Mark units sold: either converting an existing hold, or directly against free units
    (instant/allotment bookings). Both are single conditional UPDATEs."""
    if from_hold:
        guard = Inventory.held_units >= qty
        return _move_units(
            db,
            inv_id,
            qty,
            change="sell",
            d_held=-qty,
            d_sold=qty,
            guard=guard,
            supplier_id=supplier_id,
            actor=actor,
            reason=reason,
        )
    guard = Inventory.held_units + Inventory.sold_units + qty <= Inventory.total_units
    return _move_units(
        db,
        inv_id,
        qty,
        change="sell",
        d_held=0,
        d_sold=qty,
        guard=guard,
        supplier_id=supplier_id,
        actor=actor,
        reason=reason,
    )


def unsell_units(
    db: Session,
    inv_id: uuid.UUID,
    qty: int,
    *,
    supplier_id: uuid.UUID,
    actor: uuid.UUID | None,
    reason: str | None = None,
) -> Inventory:
    """Return sold units to the pool (booking cancelled after confirmation)."""
    return _move_units(
        db,
        inv_id,
        qty,
        change="cancel",
        d_held=0,
        d_sold=-qty,
        guard=Inventory.sold_units >= qty,
        supplier_id=supplier_id,
        actor=actor,
        reason=reason,
    )


# ---------------------------------------------------------------- pricing


def create_rule(
    db: Session,
    ctx: SupplierContext,
    product_id: uuid.UUID,
    body: PricingRuleIn,
    client: ClientInfo,
) -> PricingRule:
    p = get_own_product(db, ctx, product_id)
    rule = PricingRule(product_id=p.id, **body.model_dump())
    db.add(rule)
    db.flush()
    _audit(
        db,
        "catalog.pricing.created",
        ctx.principal.user_id,
        p,
        client,
        data={
            "rule_id": str(rule.id),
            "amount": body.amount,
            "passenger_type": body.passenger_type,
        },
    )
    return rule


def get_own_rule(db: Session, ctx: SupplierContext, rule_id: uuid.UUID) -> PricingRule:
    row = db.execute(
        select(PricingRule)
        .join(TravelProduct, TravelProduct.id == PricingRule.product_id)
        .where(PricingRule.id == rule_id, TravelProduct.supplier_id == ctx.supplier_id)
    ).scalar_one_or_none()
    if row is None:
        raise NotFound("Pricing rule not found")
    return row


def update_rule(
    db: Session, ctx: SupplierContext, rule_id: uuid.UUID, body: PricingRuleIn, client: ClientInfo
) -> PricingRule:
    rule = get_own_rule(db, ctx, rule_id)
    before = rule.amount
    for k, v in body.model_dump().items():
        setattr(rule, k, v)
    db.flush()
    p = db.get(TravelProduct, rule.product_id)
    assert p is not None
    _audit(
        db,
        "catalog.pricing.updated",
        ctx.principal.user_id,
        p,
        client,
        data={"rule_id": str(rule.id), "amount_from": before, "amount_to": body.amount},
    )
    return rule


def quote(
    db: Session,
    product: TravelProduct,
    *,
    service_date: date,
    unit_code: str | None,
    channel: str,
    pax: dict[str, int],
) -> QuoteOut:
    """Pick, per passenger type, the matching active rule with the highest priority
    (a unit-specific rule beats a generic one at equal priority)."""
    if product.valid_from > service_date or (product.valid_to and product.valid_to < service_date):
        raise InvalidState("Product is not offered on this date", code="date_out_of_range")
    rules = (
        db.execute(
            select(PricingRule).where(
                PricingRule.product_id == product.id,
                PricingRule.is_active.is_(True),
                PricingRule.valid_from <= service_date,
                PricingRule.valid_to >= service_date,
                PricingRule.currency == product.currency,
                PricingRule.channel.in_(["all", channel]),
                or_(
                    PricingRule.unit_code.is_(None),
                    and_(PricingRule.unit_code.is_not(None), PricingRule.unit_code == unit_code),
                ),
            )
        )
        .scalars()
        .all()
    )
    lines: list[QuoteLine] = []
    for ptype, qty in pax.items():
        if qty <= 0:
            continue
        candidates = [r for r in rules if r.passenger_type == ptype]
        if not candidates:
            raise InvalidState(
                f"No price available for {ptype}",
                code="price_unavailable",
                details={"passenger_type": ptype},
            )
        best = max(
            candidates,
            key=lambda r: (r.priority, r.unit_code is not None, r.channel != "all", r.created_at),
        )
        lines.append(
            QuoteLine(
                passenger_type=ptype,
                quantity=qty,
                unit_amount=best.amount,
                amount=best.amount * qty,
                rule_id=best.id,
            )
        )
    if not lines:
        raise AppError(
            "At least one passenger or unit is required", code="validation_error", status_code=422
        )
    return QuoteOut(
        product_id=product.id,
        service_date=service_date,
        unit_code=unit_code,
        channel=channel,
        currency=product.currency,
        lines=lines,
        total=sum(line.amount for line in lines),
    )
