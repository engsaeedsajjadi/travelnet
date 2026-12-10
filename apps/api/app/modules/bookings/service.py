"""Booking engine.

* Booking creation is idempotent per (user, Idempotency-Key); the key is claimed by inserting
  the booking row first (inside a savepoint), before any inventory is touched.
* Inventory belongs to the supplier tenant. A booking moves it through
  ``inventory_scope`` (a narrowly used platform RLS context, ADR-015) using only the atomic
  conditional UPDATEs of the catalogue module, so concurrent bookings can never oversell.
* States: pending_supplier → confirmed | rejected | cancelled | expired;
  confirmed → cancelled. Every change is written to the append-only ``booking_events``.
* Nothing here moves money. ``payment_status`` stays ``unpaid`` until Phase 6, and a payment
  will never confirm a booking.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.crypto import decrypt_json, encrypt_json
from app.core.db import platform_scope
from app.core.errors import AppError, Conflict, InvalidState, NotFound
from app.locale.mobile import InvalidMobile, normalize_ir_mobile
from app.modules.agencies.models import Agency
from app.modules.bookings.models import Booking, BookingEvent, BookingItem, BookingPassenger
from app.modules.bookings.schemas import (
    AvailabilityOut,
    BookingCreateIn,
    BookingEventOut,
    BookingItemOut,
    BookingOut,
    BookingSummaryOut,
    CancellationQuoteOut,
    PassengerOut,
)
from app.modules.catalog import service as catalog
from app.modules.catalog.models import Inventory, TravelProduct
from app.modules.finance import service as finance
from app.modules.identity.models import User
from app.modules.identity.service import ClientInfo
from app.modules.marketplace.models import PriceLock
from app.modules.marketplace.schemas import PartyBrief
from app.modules.marketplace.service import notify
from app.modules.subscriptions import service as subscriptions
from app.modules.suppliers.models import Supplier

TEHRAN = ZoneInfo("Asia/Tehran")
MIN_HOLD = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


def _service_start(d: date) -> datetime:
    return datetime.combine(d, time(0, 0), tzinfo=TEHRAN)


def _validation(msg: str, field: str | None = None) -> AppError:
    details = [{"loc": ["body", field], "msg": msg}] if field else None
    return AppError(msg, code="validation_error", status_code=422, details=details)


def inventory_scope(db: Session) -> AbstractContextManager[None]:
    """Platform context around the catalogue's atomic inventory updates (ADR-015)."""
    return platform_scope(db)


# ---------------------------------------------------------------- output


def _agency_brief(db: Session, agency_id: uuid.UUID | None) -> PartyBrief | None:
    if agency_id is None:
        return None
    row = db.execute(
        select(Agency.id, Agency.name_fa, Agency.name_en).where(Agency.id == agency_id)
    ).one_or_none()
    return PartyBrief(
        id=agency_id, name_fa=row.name_fa if row else "آژانس", name_en=row.name_en if row else None
    )


def _supplier_brief(db: Session, supplier_id: uuid.UUID) -> PartyBrief:
    row = db.execute(
        select(Supplier.id, Supplier.name_fa, Supplier.name_en).where(Supplier.id == supplier_id)
    ).one_or_none()
    return PartyBrief(
        id=supplier_id,
        name_fa=row.name_fa if row else "تأمین‌کننده",
        name_en=row.name_en if row else None,
    )


def booking_out(db: Session, b: Booking) -> BookingOut:
    items = db.execute(
        select(BookingItem).where(BookingItem.booking_id == b.id).order_by(BookingItem.service_date)
    ).scalars()
    pax = db.execute(
        select(BookingPassenger)
        .where(BookingPassenger.booking_id == b.id)
        .order_by(BookingPassenger.pax_type, BookingPassenger.last_name)
    ).scalars()
    events = db.execute(
        select(BookingEvent)
        .where(BookingEvent.booking_id == b.id)
        .order_by(BookingEvent.created_at)
    ).scalars()
    return BookingOut(
        id=b.id,
        reference=b.reference,
        channel=b.channel,
        agency=_agency_brief(db, b.agency_id),
        supplier=_supplier_brief(db, b.supplier_id),
        price_lock_id=b.price_lock_id,
        status=b.status,
        confirmation_source=b.confirmation_source,
        payment_status=b.payment_status,
        payment_method=b.payment_method,
        paid_amount=b.paid_amount,
        refunded_amount=b.refunded_amount,
        agency_commission=b.agency_commission,
        currency=b.currency,
        total_amount=b.total_amount,
        adults=b.adults,
        children=b.children,
        infants=b.infants,
        contact_name=b.contact_name,
        contact_mobile=b.contact_mobile,
        notes=b.notes,
        hold_expires_at=b.hold_expires_at,
        confirmed_at=b.confirmed_at,
        closed_at=b.closed_at,
        supplier_reference=b.supplier_reference,
        status_reason=b.status_reason,
        cancellation_penalty=b.cancellation_penalty,
        refund_due=(b.total_amount - b.cancellation_penalty)
        if b.cancellation_penalty is not None
        else None,
        version=b.version,
        created_at=b.created_at,
        items=[BookingItemOut.model_validate(i) for i in items],
        passengers=[PassengerOut.model_validate(p) for p in pax],
        events=[BookingEventOut.model_validate(e) for e in events],
    )


def booking_summaries(db: Session, rows: list[Booking]) -> list[BookingSummaryOut]:
    if not rows:
        return []
    ids = [b.id for b in rows]
    first = {
        r.booking_id: (r.first_day, r.title)
        for r in db.execute(
            select(
                BookingItem.booking_id,
                func.min(BookingItem.service_date).label("first_day"),
                func.min(BookingItem.title).label("title"),
            )
            .where(BookingItem.booking_id.in_(ids))
            .group_by(BookingItem.booking_id)
        )
    }
    agencies = {
        r.id: PartyBrief(id=r.id, name_fa=r.name_fa, name_en=r.name_en)
        for r in db.execute(
            select(Agency.id, Agency.name_fa, Agency.name_en).where(
                Agency.id.in_({b.agency_id for b in rows if b.agency_id})
            )
        )
    }
    suppliers = {
        r.id: PartyBrief(id=r.id, name_fa=r.name_fa, name_en=r.name_en)
        for r in db.execute(
            select(Supplier.id, Supplier.name_fa, Supplier.name_en).where(
                Supplier.id.in_({b.supplier_id for b in rows})
            )
        )
    }
    out = []
    for b in rows:
        day, title = first.get(b.id, (None, None))
        out.append(
            BookingSummaryOut(
                id=b.id,
                reference=b.reference,
                channel=b.channel,
                agency=(agencies.get(b.agency_id) or _agency_brief(db, b.agency_id))
                if b.agency_id
                else None,
                supplier=suppliers.get(b.supplier_id) or _supplier_brief(db, b.supplier_id),
                status=b.status,
                payment_status=b.payment_status,
                currency=b.currency,
                total_amount=b.total_amount,
                passengers=b.adults + b.children + b.infants,
                first_service_date=day,
                title=title,
                contact_name=b.contact_name,
                hold_expires_at=b.hold_expires_at,
                created_at=b.created_at,
            )
        )
    return out


# ---------------------------------------------------------------- helpers


def _event(
    db: Session,
    b: Booking,
    to_status: str,
    *,
    side: str,
    actor: uuid.UUID | None,
    from_status: str | None = None,
    note: str | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    db.execute(
        insert(BookingEvent).values(
            id=uuid.uuid4(),
            booking_id=b.id,
            from_status=from_status,
            to_status=to_status,
            actor_side=side,
            actor_user_id=actor,
            note=note,
            data=data or {},
        )
    )


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID | None,
    b: Booking,
    client: ClientInfo | None,
    **data: Any,
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        agency_id=b.agency_id,
        target_type="booking",
        target_id=b.id,
        data={"reference": b.reference, "supplier_id": str(b.supplier_id), **data},
        request_id=client.request_id if client else None,
        ip=client.ip if client else None,
    )


def _owner_link(b: Booking) -> str:
    return f"/bookings/{b.id}" if b.channel == "b2b" else f"/account/bookings/{b.id}"


def _notify_owner(db: Session, b: Booking, kind: str, title: str, body: str | None = None) -> None:
    if b.agency_id is not None:
        notify(
            db,
            kind,
            title,
            agency_id=b.agency_id,
            body=body,
            link=_owner_link(b),
            data={"booking_id": b.id},
        )
    elif b.customer_user_id is not None:
        notify(
            db,
            kind,
            title,
            user_id=b.customer_user_id,
            body=body,
            link=_owner_link(b),
            data={"booking_id": b.id},
        )


def _new_reference() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "TN-" + "".join(secrets.choice(alphabet) for _ in range(8))


def request_hash(body: BookingCreateIn) -> str:
    raw = json.dumps(body.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _hold_qty(units: int, adults: int, children: int) -> int:
    return units if units > 0 else adults + children


def _find_inventory(
    db: Session, product: TravelProduct, unit_code: str | None, on: date
) -> Inventory | None:
    """``None`` means the product does not use TravelNet inventory (supplier checks
    availability on confirmation). Raises if it does but nothing matches."""
    rows = db.execute(select(Inventory).where(Inventory.product_id == product.id)).scalars().all()
    if not rows:
        return None
    if unit_code is None:
        codes = {r.unit_code for r in rows}
        if len(codes) != 1:
            raise _validation("Choose a unit (unit_code) for this product", "unit_code")
        unit_code = codes.pop()
    dated = [r for r in rows if r.unit_code == unit_code and r.service_date == on]
    undated = [r for r in rows if r.unit_code == unit_code and r.service_date is None]
    candidates = dated or undated
    if not candidates:
        raise InvalidState("No capacity for this unit and date", code="not_available")
    return candidates[0]


def availability(db: Session, product: TravelProduct, on: date) -> list[AvailabilityOut]:
    """Bookable units on a date: date-specific capacity wins over undated capacity."""
    rows = db.execute(select(Inventory).where(Inventory.product_id == product.id)).scalars().all()
    best: dict[str, Inventory] = {}
    for r in rows:
        if r.service_date == on or (r.service_date is None and r.unit_code not in best):
            best[r.unit_code] = r
    return [
        AvailabilityOut(
            unit_code=r.unit_code,
            unit_name=r.unit_name,
            available_units=max(r.total_units - r.held_units - r.sold_units, 0),
        )
        for r in sorted(best.values(), key=lambda r: r.unit_code)
    ]


# ---------------------------------------------------------------- create


class Owner:
    """Who a booking is created for: an agency (b2b) or a signed-in customer (b2c)."""

    def __init__(self, *, user: User, agency: Agency | None) -> None:
        self.user = user
        self.agency = agency

    @property
    def channel(self) -> str:
        return "b2b" if self.agency else "b2c"

    @property
    def side(self) -> str:
        return "agency" if self.agency else "customer"


def _existing_for_key(db: Session, owner: Owner, key: str) -> Booking | None:
    return db.execute(
        select(Booking).where(Booking.created_by == owner.user.id, Booking.idempotency_key == key)
    ).scalar_one_or_none()


def create_booking(  # noqa: PLR0912, PLR0915
    db: Session, owner: Owner, body: BookingCreateIn, idem_key: str, client: ClientInfo
) -> tuple[Booking, bool]:
    """Returns (booking, created). A replay with the same key and body returns the original."""
    digest = request_hash(body)
    existing = _existing_for_key(db, owner, idem_key)
    if existing is not None:
        return _replay(existing, digest), False

    if owner.agency is not None:
        aid = owner.agency.id
        subscriptions.check_limit(
            db,
            "monthly_bookings",
            lambda: subscriptions.count_agency_monthly_bookings(db, aid),
            agency_id=aid,
        )
    contact_name = body.contact_name or owner.user.full_name
    if not contact_name:
        raise _validation("contact_name is required", "contact_name")
    try:
        contact_mobile = normalize_ir_mobile(body.contact_mobile or owner.user.mobile)
    except InvalidMobile as exc:
        raise _validation("Invalid mobile number", "contact_mobile") from exc

    if body.price_lock_id is not None:
        plan = _plan_from_lock(db, owner, body)
    else:
        plan = _plan_from_catalog(db, owner, body)

    now = _now()
    first_day = min(i["service_date"] for i in plan["items"])
    if plan["confirm"]:
        status, hold_until = "confirmed", None
    else:
        status = "pending_supplier"
        hold_until = min(
            now + timedelta(minutes=get_settings().booking_hold_minutes),
            _service_start(first_day),
        )
        if hold_until < now + MIN_HOLD:
            raise InvalidState(
                "Too late to request this service; contact the supplier directly",
                code="too_late",
            )

    platform_bps, agency_bps, settlement_days = finance.commission_terms(
        db, plan["supplier_id"], owner.agency.id if owner.agency else None
    )
    b = Booking(
        id=uuid.uuid4(),
        reference=_new_reference(),
        platform_commission_bps=platform_bps,
        agency_commission_bps=agency_bps,
        settlement_days=settlement_days,
        channel=owner.channel,
        agency_id=owner.agency.id if owner.agency else None,
        customer_user_id=None if owner.agency else owner.user.id,
        supplier_id=plan["supplier_id"],
        price_lock_id=body.price_lock_id,
        status=status,
        confirmation_source="allotment" if status == "confirmed" else None,
        confirmed_at=now if status == "confirmed" else None,
        currency=plan["currency"],
        total_amount=plan["total"],
        adults=body.adults,
        children=body.children,
        infants=body.infants,
        contact_name=contact_name,
        contact_mobile=contact_mobile,
        notes=body.notes,
        hold_expires_at=hold_until,
        idempotency_key=idem_key,
        request_hash=digest,
        created_by=owner.user.id,
    )
    try:
        # Claim the idempotency key before inventory is touched. The row is added inside the
        # savepoint (begin_nested autoflushes pending objects outside it).
        with db.begin_nested():
            db.add(b)
            db.flush()
    except IntegrityError as exc:
        if b in db:
            db.expunge(b)
        again = _existing_for_key(db, owner, idem_key)
        if again is None:
            raise Conflict("Booking could not be created, retry", code="booking_conflict") from exc
        return _replay(again, digest), False

    for it in plan["items"]:
        held = 0
        inv: Inventory | None = it.pop("inventory")
        qty = _hold_qty(it["units"], body.adults, body.children)
        if inv is not None:
            with inventory_scope(db):
                if status == "confirmed":
                    catalog.sell_units(
                        db,
                        inv.id,
                        qty,
                        from_hold=False,
                        supplier_id=b.supplier_id,
                        actor=owner.user.id,
                        reason=f"booking {b.reference}",
                    )
                else:
                    catalog.hold_units(
                        db,
                        inv.id,
                        qty,
                        supplier_id=b.supplier_id,
                        actor=owner.user.id,
                        reason=f"booking {b.reference}",
                    )
            held = qty
        db.execute(
            insert(BookingItem).values(
                id=uuid.uuid4(),
                booking_id=b.id,
                inventory_id=inv.id if inv else None,
                held_units=held,
                **it,
            )
        )
    for p in body.passengers:
        pid = uuid.uuid4()
        db.execute(
            insert(BookingPassenger).values(
                id=pid,
                booking_id=b.id,
                pax_type=p.pax_type,
                first_name=p.first_name,
                last_name=p.last_name,
                first_name_en=p.first_name_en,
                last_name_en=p.last_name_en,
                gender=p.gender,
                birth_date=p.birth_date,
                nationality=p.nationality,
                document_type=p.document_type,
                document_encrypted=encrypt_json(
                    {"number": p.document_number}, aad=f"passenger:{b.id}:{pid}"
                ),
                document_last4=p.document_number[-4:],
                document_expiry=p.document_expiry,
            )
        )
    if plan.get("lock") is not None:
        lock: PriceLock = plan["lock"]
        lock.status = "consumed"
        lock.consumed_at = now
    _event(
        db,
        b,
        status,
        side=owner.side,
        actor=owner.user.id,
        data={"source": "price_lock" if body.price_lock_id else "catalog"},
    )
    title = (
        f"رزرو جدید {b.reference} (تأیید شده از ظرفیت شما)"
        if status == "confirmed"
        else f"درخواست رزرو {b.reference} منتظر تأیید شماست"
    )
    notify(
        db,
        f"booking.{status}",
        title,
        supplier_id=b.supplier_id,
        link=f"/supplier/bookings/{b.id}",
        data={"booking_id": b.id},
    )
    _audit(
        db,
        "booking.created",
        owner.user.id,
        b,
        client,
        status=status,
        total=b.total_amount,
        channel=b.channel,
    )
    db.flush()
    return b, True


def _replay(b: Booking, digest: str) -> Booking:
    if b.request_hash != digest:
        raise Conflict(
            "This Idempotency-Key was already used with a different request",
            code="idempotency_conflict",
        )
    return b


def _plan_from_catalog(db: Session, owner: Owner, body: BookingCreateIn) -> dict[str, Any]:
    supplier_id: uuid.UUID | None = None
    currency: str | None = None
    items: list[dict[str, Any]] = []
    confirm = True
    channel = owner.channel
    for it in body.items:
        stmt = select(TravelProduct).where(
            TravelProduct.id == it.product_id, TravelProduct.status == "published"
        )
        if channel == "b2c":
            stmt = stmt.where(TravelProduct.visibility == "public")
        product = db.execute(stmt).scalar_one_or_none()  # RLS: only products this caller may sell
        if product is None:
            raise NotFound("Product not found", code="product_not_found")
        if supplier_id not in (None, product.supplier_id):
            raise _validation("All items of one booking must come from the same supplier", "items")
        if currency not in (None, product.currency):
            raise _validation("All items must use the same currency", "items")
        supplier_id, currency = product.supplier_id, product.currency
        if it.service_date < datetime.now(TEHRAN).date():
            raise _validation("service_date is in the past", "service_date")
        inv = _find_inventory(db, product, it.unit_code, it.service_date)
        unit_code = it.unit_code or (inv.unit_code if inv else None)
        # Unit-priced services (rooms, vehicles) are priced per unit; otherwise per passenger.
        priced = (
            {"unit": it.units}
            if it.units > 0
            else {"adult": body.adults, "child": body.children, "infant": body.infants}
        )
        q = catalog.quote(
            db,
            product,
            service_date=it.service_date,
            unit_code=unit_code,
            channel=channel,
            pax=priced,
        )
        if product.booking_mode != "instant" or inv is None:
            confirm = False
        items.append(
            {
                "product_id": product.id,
                "service_type": product.service_type,
                "title": product.title_fa,
                "service_date": it.service_date,
                "unit_code": unit_code,
                "units": it.units,
                "price_lines": [ln.model_dump(mode="json") for ln in q.lines],
                "cancellation_rules": product.cancellation_rules,
                "refundable": product.refundable,
                "amount": q.total,
                "inventory": inv,
            }
        )
    assert supplier_id is not None and currency is not None
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or supplier.status != "verified":
        raise InvalidState("Supplier is not accepting bookings", code="supplier_unavailable")
    if owner.agency and supplier.agency_id == owner.agency.id:
        raise InvalidState(
            "An agency cannot book its own supplier products", code="self_partnership"
        )
    return {
        "supplier_id": supplier_id,
        "currency": currency,
        "items": items,
        "total": sum(i["amount"] for i in items),
        "confirm": confirm,
    }


def _plan_from_lock(db: Session, owner: Owner, body: BookingCreateIn) -> dict[str, Any]:
    if owner.agency is None:
        raise _validation("Price locks are for agencies only", "price_lock_id")
    lock = db.execute(
        select(PriceLock)
        .where(PriceLock.id == body.price_lock_id, PriceLock.agency_id == owner.agency.id)
        .with_for_update()
    ).scalar_one_or_none()
    if lock is None:
        raise NotFound("Price lock not found", code="price_lock_not_found")
    if lock.status != "active" or lock.expires_at <= _now():
        raise InvalidState(
            "This price lock is no longer usable",
            code="price_lock_inactive",
            details={"status": lock.status},
        )
    t = lock.terms
    if (t.get("adults", 0), t.get("children", 0), t.get("infants", 0)) != (
        body.adults,
        body.children,
        body.infants,
    ):
        raise _validation("Passengers must match the negotiated request", "passengers")
    return {
        "supplier_id": lock.supplier_id,
        "currency": lock.currency,
        "total": lock.amount,
        "confirm": False,  # a negotiated price is not a reservation: the supplier confirms
        "lock": lock,
        "items": [
            {
                "product_id": lock.product_id,
                "service_type": lock.service_type,
                "title": str(t.get("title") or t.get("rfq_reference") or "استعلام"),
                "service_date": date.fromisoformat(str(t["start_date"])),
                "unit_code": None,
                "units": int(t.get("units", 0)),
                "price_lines": [
                    {
                        "source": "price_lock",
                        "price_lock_id": str(lock.id),
                        "rfq_reference": t.get("rfq_reference"),
                        "amount": lock.amount,
                    }
                ],
                "cancellation_rules": [],
                "refundable": False,
                "amount": lock.amount,
                "inventory": None,
            }
        ],
    }


# ---------------------------------------------------------------- reads


def get_booking(
    db: Session, booking_id: uuid.UUID, *, for_update: bool = False, **owner: uuid.UUID
) -> Booking:
    stmt = select(Booking).where(Booking.id == booking_id)
    for col, value in owner.items():
        stmt = stmt.where(getattr(Booking, col) == value)
    if for_update:
        stmt = stmt.with_for_update()
    b = db.execute(stmt).scalar_one_or_none()
    if b is None:
        raise NotFound("Booking not found", code="booking_not_found")
    return b


def list_bookings(
    db: Session,
    owner: dict[str, uuid.UUID] | None,
    status: str | None,
    q: str | None,
    offset: int,
    limit: int,
) -> tuple[list[Booking], int]:
    expire_holds(db)
    stmt = select(Booking)
    for col, value in (owner or {}).items():
        stmt = stmt.where(getattr(Booking, col) == value)
    if status:
        stmt = stmt.where(Booking.status == status)
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(or_(Booking.reference.ilike(needle), Booking.contact_name.ilike(needle)))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Booking.created_at.desc()).offset(offset).limit(limit))
    return list(rows.scalars()), total


def passenger_document(
    db: Session, b: Booking, passenger_id: uuid.UUID, actor: uuid.UUID, client: ClientInfo
) -> tuple[str, str]:
    p = db.execute(
        select(BookingPassenger).where(
            BookingPassenger.id == passenger_id, BookingPassenger.booking_id == b.id
        )
    ).scalar_one_or_none()
    if p is None:
        raise NotFound("Passenger not found")
    number = str(decrypt_json(p.document_encrypted, aad=f"passenger:{b.id}:{p.id}")["number"])
    audit.record(
        db,
        "booking.passenger_document.viewed",
        actor_user_id=actor,
        agency_id=b.agency_id,
        category="security",
        target_type="booking_passenger",
        target_id=p.id,
        data={"booking_id": str(b.id)},
        request_id=client.request_id,
        ip=client.ip,
    )
    return p.document_type, number


# ---------------------------------------------------------------- transitions


def _items(db: Session, b: Booking) -> list[BookingItem]:
    return list(db.execute(select(BookingItem).where(BookingItem.booking_id == b.id)).scalars())


def _release(db: Session, b: Booking, actor: uuid.UUID | None, reason: str) -> None:
    with inventory_scope(db):
        for it in _items(db, b):
            if it.inventory_id and it.held_units:
                if b.status == "confirmed":
                    catalog.unsell_units(
                        db,
                        it.inventory_id,
                        it.held_units,
                        supplier_id=b.supplier_id,
                        actor=actor,
                        reason=reason,
                    )
                else:
                    catalog.release_units(
                        db,
                        it.inventory_id,
                        it.held_units,
                        supplier_id=b.supplier_id,
                        actor=actor,
                        reason=reason,
                    )


def _transition(
    db: Session,
    b: Booking,
    to: str,
    *,
    side: str,
    actor: uuid.UUID | None,
    note: str | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    prev = b.status
    b.status = to
    if to in ("rejected", "cancelled", "expired"):
        b.closed_at = _now()
    _event(db, b, to, side=side, actor=actor, from_status=prev, note=note, data=data)
    db.flush()


def expire_holds(db: Session, *, limit: int = 200) -> int:
    """Expire pending bookings whose hold has passed (within the caller's RLS scope)."""
    rows = (
        db.execute(
            select(Booking)
            .where(Booking.status == "pending_supplier", Booking.hold_expires_at <= _now())
            .order_by(Booking.hold_expires_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    for b in rows:
        _release(db, b, None, f"hold expired {b.reference}")
        b.status_reason = "supplier did not confirm in time"
        _transition(db, b, "expired", side="system", actor=None, note=b.status_reason)
        finance.on_booking_closed(db, b, None, "system")
        _notify_owner(db, b, "booking.expired", f"مهلت تأیید رزرو {b.reference} تمام شد")
        notify(
            db,
            "booking.expired",
            f"مهلت تأیید رزرو {b.reference} تمام شد",
            supplier_id=b.supplier_id,
            link=f"/supplier/bookings/{b.id}",
            data={"booking_id": b.id},
        )
        _audit(db, "booking.expired", None, b, None)
    return len(rows)


def _pending_or_raise(b: Booking) -> None:
    if b.status != "pending_supplier":
        raise InvalidState(
            "The booking is not waiting for confirmation", details={"status": b.status}
        )
    if b.hold_expires_at is not None and b.hold_expires_at <= _now():
        raise InvalidState("The confirmation window has passed", code="hold_expired")


def supplier_confirm(
    db: Session,
    supplier_id: uuid.UUID,
    actor: uuid.UUID,
    booking_id: uuid.UUID,
    supplier_reference: str | None,
    note: str | None,
    client: ClientInfo,
) -> Booking:
    b = get_booking(db, booking_id, for_update=True, supplier_id=supplier_id)
    _pending_or_raise(b)
    with inventory_scope(db):
        for it in _items(db, b):
            if it.inventory_id and it.held_units:
                catalog.sell_units(
                    db,
                    it.inventory_id,
                    it.held_units,
                    from_hold=True,
                    supplier_id=b.supplier_id,
                    actor=actor,
                    reason=f"confirmed {b.reference}",
                )
    b.confirmed_at = _now()
    b.confirmation_source = "supplier"
    b.supplier_reference = supplier_reference
    b.hold_expires_at = None
    _transition(
        db,
        b,
        "confirmed",
        side="supplier",
        actor=actor,
        note=note,
        data={"supplier_reference": supplier_reference},
    )
    finance.on_booking_confirmed(db, b, actor)
    _notify_owner(
        db,
        b,
        "booking.confirmed",
        f"رزرو {b.reference} توسط تأمین‌کننده تأیید شد",
        supplier_reference,
    )
    _audit(db, "booking.confirmed", actor, b, client, supplier_reference=supplier_reference)
    return b


def supplier_reject(
    db: Session,
    supplier_id: uuid.UUID,
    actor: uuid.UUID,
    booking_id: uuid.UUID,
    reason: str,
    client: ClientInfo,
) -> Booking:
    b = get_booking(db, booking_id, for_update=True, supplier_id=supplier_id)
    _pending_or_raise(b)
    _release(db, b, actor, f"rejected {b.reference}")
    b.status_reason = reason
    _transition(db, b, "rejected", side="supplier", actor=actor, note=reason)
    finance.on_booking_closed(db, b, actor, "supplier")
    _notify_owner(db, b, "booking.rejected", f"رزرو {b.reference} توسط تأمین‌کننده رد شد", reason)
    _audit(db, "booking.rejected", actor, b, client, reason=reason)
    return b


def penalty_for(db: Session, b: Booking, at: datetime | None = None) -> int:
    """Cancellation penalty in integer minor units, from each item's snapshot of the
    product's cancellation rules. Not final: settlement happens in the finance phase."""
    if b.status == "pending_supplier":
        return 0
    at = at or _now()
    total = 0
    for it in _items(db, b):
        hours_left = (_service_start(it.service_date) - at).total_seconds() / 3600
        if not it.refundable or hours_left <= 0:
            bps = 10_000
        else:
            bps = max(
                (
                    int(r["penalty_bps"])
                    for r in it.cancellation_rules
                    if hours_left <= float(r["hours_before"])
                ),
                default=0,
            )
        total += it.amount * bps // 10_000
    return min(total, b.total_amount)


def cancellation_quote(db: Session, b: Booking) -> CancellationQuoteOut:
    if b.status not in ("pending_supplier", "confirmed"):
        raise InvalidState("This booking can not be cancelled", details={"status": b.status})
    pen = penalty_for(db, b)
    return CancellationQuoteOut(
        booking_id=b.id,
        status=b.status,
        penalty=pen,
        refund_due=b.total_amount - pen,
        currency=b.currency,
    )


def owner_cancel(
    db: Session,
    owner_filter: dict[str, uuid.UUID],
    side: str,
    actor: uuid.UUID,
    booking_id: uuid.UUID,
    reason: str | None,
    version: int | None,
    client: ClientInfo,
) -> Booking:
    b = get_booking(db, booking_id, for_update=True, **owner_filter)
    if version is not None and b.version != version:
        raise Conflict("The booking changed since you loaded it", code="stale_version")
    if b.status not in ("pending_supplier", "confirmed"):
        raise InvalidState("This booking can not be cancelled", details={"status": b.status})
    penalty = penalty_for(db, b)
    _release(db, b, actor, f"cancelled {b.reference}")
    b.cancellation_penalty = penalty
    b.status_reason = reason
    _transition(
        db,
        b,
        "cancelled",
        side=side,
        actor=actor,
        note=reason,
        data={"penalty": penalty, "refund_due": b.total_amount - penalty},
    )
    finance.on_booking_closed(db, b, actor, side)
    notify(
        db,
        "booking.cancelled",
        f"رزرو {b.reference} لغو شد",
        supplier_id=b.supplier_id,
        body=reason,
        link=f"/supplier/bookings/{b.id}",
        data={"booking_id": b.id},
    )
    _audit(db, "booking.cancelled", actor, b, client, penalty=penalty, reason=reason)
    return b
