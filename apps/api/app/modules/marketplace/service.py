"""Marketplace workflows: partnerships, RFQs, offer negotiation, award and price locks.

Concurrency rules
-----------------
* The agency side locks ``rfqs`` then ``rfq_offers`` (``SELECT ... FOR UPDATE``), always in
  that order. The supplier side can only lock its own offer (it has no UPDATE right on RFQs),
  so there is no lock cycle.
* Awarding is always the agency's action. A supplier who agrees to an agency counter-offer
  sends the offer back to the agency at the agreed amount; the agency then accepts.
* The database backs this with partial unique indexes: one live offer per supplier per RFQ,
  one accepted offer per RFQ, one awarded offer per RFQ.

Expiry is applied lazily (``expire_stale``) at the start of every marketplace request; the
same conditions are re-checked inside each locked transaction.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Select, and_, func, insert, literal, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core import audit
from app.core.auth import SupplierContext, TenantContext
from app.core.errors import AppError, Conflict, InvalidState, NotFound
from app.locale.text import normalize_fa
from app.modules.agencies.models import Agency
from app.modules.catalog.models import TravelProduct
from app.modules.identity.service import ClientInfo
from app.modules.marketplace.models import (
    ACTIVE_OFFER_STATUSES,
    Notification,
    OfferRevision,
    Partnership,
    PriceLock,
    Rfq,
    RfqOffer,
)
from app.modules.marketplace.schemas import (
    AgencyDirectoryOut,
    AgencyPartnershipRequestIn,
    AgreeIn,
    CounterIn,
    OfferDecisionIn,
    OfferIn,
    OfferOut,
    PartnershipActionIn,
    PartnershipOut,
    PartnershipTermsIn,
    PartyBrief,
    RevisionOut,
    RfqDetailOut,
    RfqIn,
    RfqOut,
    SupplierDirectoryOut,
    SupplierPartnershipInviteIn,
    SupplierRfqOut,
)
from app.modules.reference.models import City
from app.modules.suppliers.models import Supplier, SupplierCapability

TEHRAN = ZoneInfo("Asia/Tehran")
MAX_ROUNDS = 20
MIN_RFQ_WINDOW = timedelta(minutes=30)
MAX_RFQ_WINDOW = timedelta(days=30)
MIN_VALIDITY = timedelta(minutes=10)
MAX_VALIDITY = timedelta(days=30)


def _now() -> datetime:
    return datetime.now(UTC)


def _today_tehran() -> date:
    return datetime.now(TEHRAN).date()


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID,
    client: ClientInfo,
    *,
    target_type: str,
    target_id: uuid.UUID,
    agency_id: uuid.UUID | None = None,
    data: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        agency_id=agency_id,
        target_type=target_type,
        target_id=target_id,
        data=data,
        reason=reason,
        request_id=client.request_id,
        ip=client.ip,
    )


def notify(
    db: Session,
    kind: str,
    title: str,
    *,
    agency_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    body: str | None = None,
    link: str | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    """Append an in-app notification for another tenant or a customer, and queue its SMS /
    e-mail copy (Phase 9). Core INSERT without RETURNING: the writer usually cannot read the
    recipient's notifications."""
    from app.modules.notifications.service import enqueue  # noqa: PLC0415

    nid = uuid.uuid4()
    db.execute(
        insert(Notification).values(
            id=nid,
            agency_id=agency_id,
            supplier_id=supplier_id,
            user_id=user_id,
            kind=kind,
            title=title,
            body=body,
            link=link,
            data={k: str(v) for k, v in (data or {}).items()},
        )
    )
    enqueue(db, nid, kind)


def _fmt_amount(amount: int, currency: str) -> str:
    if currency == "IRR":
        return f"{amount // 10:,} تومان"
    return f"{amount:,} {currency}"


# ---------------------------------------------------------------- party names


def _agency_brief(db: Session, agency_id: uuid.UUID) -> PartyBrief:
    row = db.execute(
        select(Agency.id, Agency.name_fa, Agency.name_en).where(Agency.id == agency_id)
    ).one_or_none()
    if row is None:  # not visible in this context (e.g. agency no longer verified)
        return PartyBrief(id=agency_id, name_fa="آژانس")
    return PartyBrief(id=row.id, name_fa=row.name_fa, name_en=row.name_en)


def _supplier_brief(db: Session, supplier_id: uuid.UUID) -> PartyBrief:
    row = db.execute(
        select(Supplier.id, Supplier.name_fa, Supplier.name_en).where(Supplier.id == supplier_id)
    ).one_or_none()
    if row is None:
        return PartyBrief(id=supplier_id, name_fa="تأمین‌کننده")
    return PartyBrief(id=row.id, name_fa=row.name_fa, name_en=row.name_en)


# ---------------------------------------------------------------- directory


def supplier_directory(
    db: Session,
    t: TenantContext,
    *,
    q: str | None,
    service_type: str | None,
    offset: int,
    limit: int,
) -> tuple[list[SupplierDirectoryOut], int]:
    stmt = select(Supplier).where(Supplier.status == "verified")
    if t.agency_id:
        # an agency's own supplier profile is not a marketplace counterparty
        stmt = stmt.where(or_(Supplier.agency_id.is_(None), Supplier.agency_id != t.agency_id))
    if q:
        needle = f"%{normalize_fa(q)}%"
        stmt = stmt.where(
            or_(
                func.lower(Supplier.name_fa).like(needle), func.lower(Supplier.name_en).like(needle)
            )
        )
    if service_type:
        stmt = stmt.where(
            Supplier.id.in_(
                select(SupplierCapability.supplier_id).where(
                    SupplierCapability.service_type == service_type
                )
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    suppliers = db.execute(stmt.order_by(Supplier.name_fa).offset(offset).limit(limit)).scalars()
    items = []
    for s in suppliers:
        caps = sorted(
            db.execute(
                select(SupplierCapability.service_type).where(
                    SupplierCapability.supplier_id == s.id
                )
            ).scalars()
        )
        pa = db.execute(
            select(Partnership).where(
                Partnership.supplier_id == s.id, Partnership.agency_id == t.agency_id
            )
        ).scalar_one_or_none()
        items.append(
            SupplierDirectoryOut(
                id=s.id,
                kind=s.kind,
                name_fa=s.name_fa,
                name_en=s.name_en,
                slug=s.slug,
                province_code=s.province_code,
                rating=s.rating,
                service_types=caps,
                partnership_id=pa.id if pa else None,
                partnership_status=pa.status if pa else None,
            )
        )
    return items, total


def agency_directory(
    db: Session, ctx: SupplierContext, *, q: str | None, offset: int, limit: int
) -> tuple[list[AgencyDirectoryOut], int]:
    stmt = select(
        Agency.id, Agency.name_fa, Agency.name_en, Agency.province_code, Agency.city
    ).where(Agency.status == "verified")
    if ctx.supplier.agency_id:
        stmt = stmt.where(Agency.id != ctx.supplier.agency_id)
    if q:
        needle = f"%{normalize_fa(q)}%"
        stmt = stmt.where(
            or_(func.lower(Agency.name_fa).like(needle), func.lower(Agency.name_en).like(needle))
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Agency.name_fa).offset(offset).limit(limit)).all()
    items = []
    for r in rows:
        pa = db.execute(
            select(Partnership).where(
                Partnership.agency_id == r.id, Partnership.supplier_id == ctx.supplier_id
            )
        ).scalar_one_or_none()
        items.append(
            AgencyDirectoryOut(
                id=r.id,
                name_fa=r.name_fa,
                name_en=r.name_en,
                province_code=r.province_code,
                city=r.city,
                partnership_id=pa.id if pa else None,
                partnership_status=pa.status if pa else None,
            )
        )
    return items, total


# ---------------------------------------------------------------- partnerships


def partnership_out(db: Session, p: Partnership) -> PartnershipOut:
    return PartnershipOut(
        id=p.id,
        agency=_agency_brief(db, p.agency_id),
        supplier=_supplier_brief(db, p.supplier_id),
        status=p.status,
        initiated_by=p.initiated_by,
        commission_bps=p.commission_bps,
        message=p.message,
        status_reason=p.status_reason,
        activated_at=p.activated_at,
        version=p.version,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _open_partnership(
    db: Session,
    *,
    agency_id: uuid.UUID,
    supplier_id: uuid.UUID,
    side: str,
    user_id: uuid.UUID,
    commission_bps: int,
    message: str | None,
) -> Partnership:
    existing = db.execute(
        select(Partnership)
        .where(Partnership.agency_id == agency_id, Partnership.supplier_id == supplier_id)
        .with_for_update()
    ).scalar_one_or_none()
    if existing is not None:
        if existing.status in ("pending", "active"):
            raise Conflict(
                "A partnership already exists",
                code="partnership_exists",
                details={"status": existing.status, "id": str(existing.id)},
            )
        existing.status = "pending"
        existing.initiated_by = side
        existing.commission_bps = commission_bps
        existing.message = message
        existing.status_reason = None
        existing.requested_by = user_id
        existing.responded_by = None
        existing.activated_at = None
        db.flush()
        return existing
    p = Partnership(
        agency_id=agency_id,
        supplier_id=supplier_id,
        status="pending",
        initiated_by=side,
        commission_bps=commission_bps,
        message=message,
        requested_by=user_id,
    )
    db.add(p)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        raise Conflict("A partnership already exists", code="partnership_exists") from exc
    return p


def agency_request_partnership(
    db: Session, t: TenantContext, body: AgencyPartnershipRequestIn, client: ClientInfo
) -> Partnership:
    supplier = db.get(Supplier, body.supplier_id)
    if supplier is None or supplier.status != "verified":
        raise NotFound("Supplier not found", code="supplier_not_found")
    if supplier.agency_id == t.agency_id:
        raise InvalidState("An agency cannot partner with itself", code="self_partnership")
    p = _open_partnership(
        db,
        agency_id=t.agency_id,
        supplier_id=supplier.id,
        side="agency",
        user_id=t.principal.user_id,
        commission_bps=0,
        message=body.message,
    )
    notify(
        db,
        "partnership.requested",
        f"درخواست همکاری از {t.agency.name_fa}",
        supplier_id=supplier.id,
        body=body.message,
        link="/supplier/partnerships",
        data={"partnership_id": p.id},
    )
    _audit(
        db,
        "marketplace.partnership.requested",
        t.principal.user_id,
        client,
        target_type="partnership",
        target_id=p.id,
        agency_id=t.agency_id,
        data={"supplier_id": str(supplier.id)},
    )
    return p


def supplier_invite_agency(
    db: Session, ctx: SupplierContext, body: SupplierPartnershipInviteIn, client: ClientInfo
) -> Partnership:
    # RLS only exposes verified agencies to a supplier context.
    agency = db.get(Agency, body.agency_id)
    if agency is None or agency.status != "verified":
        raise NotFound("Agency not found", code="agency_not_found")
    if ctx.supplier.agency_id == agency.id:
        raise InvalidState("An agency cannot partner with itself", code="self_partnership")
    p = _open_partnership(
        db,
        agency_id=agency.id,
        supplier_id=ctx.supplier_id,
        side="supplier",
        user_id=ctx.principal.user_id,
        commission_bps=body.commission_bps,
        message=body.message,
    )
    notify(
        db,
        "partnership.invited",
        f"دعوت به همکاری از {ctx.supplier.name_fa}",
        agency_id=agency.id,
        body=body.message,
        link="/marketplace/partnerships",
        data={"partnership_id": p.id, "commission_bps": body.commission_bps},
    )
    _audit(
        db,
        "marketplace.partnership.invited",
        ctx.principal.user_id,
        client,
        target_type="partnership",
        target_id=p.id,
        data={"agency_id": str(agency.id), "commission_bps": body.commission_bps},
    )
    return p


PARTNERSHIP_ACTIONS = ("accept", "reject", "cancel", "terminate")
_PARTNERSHIP_TITLES = {
    "accept": "درخواست همکاری پذیرفته شد",
    "reject": "درخواست همکاری رد شد",
    "cancel": "درخواست همکاری لغو شد",
    "terminate": "همکاری خاتمه یافت",
}


def _get_partnership(db: Session, partnership_id: uuid.UUID, **owner: uuid.UUID) -> Partnership:
    stmt = select(Partnership).where(Partnership.id == partnership_id)
    for col, value in owner.items():
        stmt = stmt.where(getattr(Partnership, col) == value)
    p = db.execute(stmt.with_for_update()).scalar_one_or_none()
    if p is None:
        raise NotFound("Partnership not found", code="partnership_not_found")
    return p


def partnership_action(
    db: Session,
    *,
    side: str,
    actor: uuid.UUID,
    owner: dict[str, uuid.UUID],
    partnership_id: uuid.UUID,
    action: str,
    body: PartnershipActionIn,
    client: ClientInfo,
) -> Partnership:
    if action not in PARTNERSHIP_ACTIONS:
        raise NotFound("Unknown action", code="unknown_action")
    p = _get_partnership(db, partnership_id, **owner)
    incoming = p.initiated_by != side
    allowed = {
        "accept": p.status == "pending" and incoming,
        "reject": p.status == "pending" and incoming,
        "cancel": p.status == "pending" and not incoming,
        "terminate": p.status == "active",
    }[action]
    if not allowed:
        raise InvalidState(
            "This action is not allowed now",
            details={"status": p.status, "initiated_by": p.initiated_by, "action": action},
        )
    if body.commission_bps is not None:
        if not (action == "accept" and side == "supplier"):
            raise AppError(
                "commission_bps can only be set by a supplier accepting a request",
                code="validation_error",
                status_code=422,
            )
        p.commission_bps = body.commission_bps
    p.status = {
        "accept": "active",
        "reject": "rejected",
        "cancel": "cancelled",
        "terminate": "terminated",
    }[action]
    p.status_reason = body.reason
    p.responded_by = actor
    if action == "accept":
        p.activated_at = _now()
    db.flush()
    other = (
        {"supplier_id": p.supplier_id, "link": "/supplier/partnerships"}
        if side == "agency"
        else {"agency_id": p.agency_id, "link": "/marketplace/partnerships"}
    )
    notify(
        db,
        f"partnership.{p.status}",
        _PARTNERSHIP_TITLES[action],
        body=body.reason,
        data={"partnership_id": p.id},
        **other,  # type: ignore[arg-type]
    )
    _audit(
        db,
        f"marketplace.partnership.{p.status}",
        actor,
        client,
        target_type="partnership",
        target_id=p.id,
        agency_id=p.agency_id if side == "agency" else None,
        data={"side": side, "commission_bps": p.commission_bps},
        reason=body.reason,
    )
    return p


def supplier_update_terms(
    db: Session,
    ctx: SupplierContext,
    partnership_id: uuid.UUID,
    body: PartnershipTermsIn,
    client: ClientInfo,
) -> Partnership:
    p = _get_partnership(db, partnership_id, supplier_id=ctx.supplier_id)
    if p.version != body.version:
        raise Conflict("Partnership was changed by someone else", code="stale_version")
    if not (p.status == "active" or (p.status == "pending" and p.initiated_by == "supplier")):
        raise InvalidState("Terms can not be changed now", details={"status": p.status})
    before = p.commission_bps
    p.commission_bps = body.commission_bps
    try:
        db.flush()
    except StaleDataError as exc:
        raise Conflict("Partnership was changed by someone else", code="stale_version") from exc
    notify(
        db,
        "partnership.terms_changed",
        f"کمیسیون همکاری با {ctx.supplier.name_fa} تغییر کرد",
        agency_id=p.agency_id,
        body=f"{before / 100:.2f}% → {body.commission_bps / 100:.2f}%",
        link="/marketplace/partnerships",
        data={"partnership_id": p.id, "from": before, "to": body.commission_bps},
    )
    _audit(
        db,
        "marketplace.partnership.terms_changed",
        ctx.principal.user_id,
        client,
        target_type="partnership",
        target_id=p.id,
        data={"from": before, "to": body.commission_bps},
    )
    return p


def list_partnerships(
    db: Session, owner: dict[str, uuid.UUID] | None, status: str | None, offset: int, limit: int
) -> tuple[list[Partnership], int]:
    stmt = select(Partnership)
    for col, value in (owner or {}).items():
        stmt = stmt.where(getattr(Partnership, col) == value)
    if status:
        stmt = stmt.where(Partnership.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Partnership.updated_at.desc()).offset(offset).limit(limit)
    ).scalars()
    return list(rows), total


# ---------------------------------------------------------------- expiry


def expire_stale(db: Session) -> None:
    """Close what time has closed, within the caller's RLS scope."""
    now = _now()
    db.execute(
        update(RfqOffer)
        .where(RfqOffer.status.in_(ACTIVE_OFFER_STATUSES), RfqOffer.valid_until <= now)
        .values(status="expired", closed_reason="validity_passed", updated_at=now)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        update(RfqOffer)
        .where(
            RfqOffer.status.in_(ACTIVE_OFFER_STATUSES),
            RfqOffer.rfq_id.in_(select(Rfq.id).where(Rfq.status != "open")),
        )
        .values(status="declined", closed_reason="rfq_closed", updated_at=now)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        update(PriceLock)
        .where(PriceLock.status == "active", PriceLock.expires_at <= now)
        .values(status="expired", updated_at=now)
        .execution_options(synchronize_session=False)
    )


# ---------------------------------------------------------------- RFQs


def _accepting(r: Rfq) -> bool:
    return r.status == "open" and r.expires_at > _now()


def _offer_count(db: Session, rfq_id: uuid.UUID) -> int:
    return db.execute(
        select(func.count()).select_from(RfqOffer).where(RfqOffer.rfq_id == rfq_id)
    ).scalar_one()


def rfq_out(db: Session, r: Rfq) -> RfqOut:
    return RfqOut(
        id=r.id,
        reference=r.reference,
        agency=_agency_brief(db, r.agency_id),
        service_type=r.service_type,
        title=r.title,
        details=r.details,
        origin_city_id=r.origin_city_id,
        destination_city_id=r.destination_city_id,
        start_date=r.start_date,
        end_date=r.end_date,
        adults=r.adults,
        children=r.children,
        infants=r.infants,
        units=r.units,
        budget_amount=r.budget_amount,
        currency=r.currency,
        audience=r.audience,
        target_supplier_id=r.target_supplier_id,
        expires_at=r.expires_at,
        status=r.status,
        accepting_offers=_accepting(r),
        awarded_offer_id=r.awarded_offer_id,
        offer_count=_offer_count(db, r.id),
        created_at=r.created_at,
    )


def offer_out(db: Session, o: RfqOffer, rfq_reference: str | None = None) -> OfferOut:
    if rfq_reference is None:
        rfq_reference = db.execute(select(Rfq.reference).where(Rfq.id == o.rfq_id)).scalar_one()
    revisions = db.execute(
        select(OfferRevision).where(OfferRevision.offer_id == o.id).order_by(OfferRevision.round)
    ).scalars()
    return OfferOut(
        id=o.id,
        rfq_id=o.rfq_id,
        rfq_reference=rfq_reference,
        supplier=_supplier_brief(db, o.supplier_id),
        product_id=o.product_id,
        status=o.status,
        current_amount=o.current_amount,
        currency=o.currency,
        valid_until=o.valid_until,
        rounds=o.rounds,
        accepted_at=o.accepted_at,
        closed_reason=o.closed_reason,
        created_at=o.created_at,
        revisions=[RevisionOut.model_validate(x) for x in revisions],
    )


def rfq_detail(db: Session, r: Rfq) -> RfqDetailOut:
    offers = db.execute(
        select(RfqOffer).where(RfqOffer.rfq_id == r.id).order_by(RfqOffer.created_at)
    ).scalars()
    return RfqDetailOut(
        **rfq_out(db, r).model_dump(), offers=[offer_out(db, o, r.reference) for o in offers]
    )


def _new_reference() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "RFQ-" + "".join(secrets.choice(alphabet) for _ in range(8))


def _check_window(value: datetime, lo: timedelta, hi: timedelta, field: str) -> None:
    now = _now()
    if not (now + lo <= value <= now + hi):
        raise AppError(
            f"{field} must be between {lo} and {hi} from now",
            code="validation_error",
            status_code=422,
            details=[{"loc": ["body", field], "msg": "out of range"}],
        )


def create_rfq(db: Session, t: TenantContext, body: RfqIn, client: ClientInfo) -> Rfq:
    _check_window(body.expires_at, MIN_RFQ_WINDOW, MAX_RFQ_WINDOW, "expires_at")
    if body.start_date < _today_tehran():
        raise AppError(
            "start_date is in the past",
            code="validation_error",
            status_code=422,
            details=[{"loc": ["body", "start_date"], "msg": "in the past"}],
        )
    for field in ("origin_city_id", "destination_city_id"):
        city_id = getattr(body, field)
        if city_id and db.get(City, city_id) is None:
            raise AppError(
                "Unknown city",
                code="validation_error",
                status_code=422,
                details=[{"loc": ["body", field], "msg": "unknown city"}],
            )
    if body.audience == "supplier":
        target = db.get(Supplier, body.target_supplier_id)
        if target is None or target.status != "verified":
            raise NotFound("Supplier not found", code="supplier_not_found")
        if target.agency_id == t.agency_id:
            raise InvalidState("An agency cannot send an RFQ to itself", code="self_partnership")
    if body.audience == "partners":
        has_partner = db.execute(
            select(func.count())
            .select_from(Partnership)
            .where(Partnership.agency_id == t.agency_id, Partnership.status == "active")
        ).scalar_one()
        if not has_partner:
            raise InvalidState("You have no active partners", code="no_active_partners")

    r = Rfq(
        agency_id=t.agency_id,
        reference=_new_reference(),
        created_by=t.principal.user_id,
        **body.model_dump(),
    )
    db.add(r)
    db.flush()
    _notify_matching_suppliers(db, t, r)
    _audit(
        db,
        "marketplace.rfq.created",
        t.principal.user_id,
        client,
        target_type="rfq",
        target_id=r.id,
        agency_id=t.agency_id,
        data={"reference": r.reference, "service_type": r.service_type, "audience": r.audience},
    )
    return r


def _notify_matching_suppliers(db: Session, t: TenantContext, r: Rfq) -> None:
    recipients: Select[Any] = select(Supplier.id).where(Supplier.status == "verified")
    recipients = recipients.where(
        or_(Supplier.agency_id.is_(None), Supplier.agency_id != t.agency_id)
    )
    if r.audience == "supplier":
        recipients = recipients.where(Supplier.id == r.target_supplier_id)
    else:
        recipients = recipients.where(
            Supplier.id.in_(
                select(SupplierCapability.supplier_id).where(
                    SupplierCapability.service_type == r.service_type
                )
            )
        )
        if r.audience == "partners":
            recipients = recipients.where(
                Supplier.id.in_(
                    select(Partnership.supplier_id).where(
                        Partnership.agency_id == t.agency_id, Partnership.status == "active"
                    )
                )
            )
    sub = recipients.subquery()
    db.execute(
        insert(Notification).from_select(
            ["id", "supplier_id", "kind", "title", "body", "link", "data"],
            select(
                func.gen_random_uuid(),
                sub.c.id,
                literal("rfq.created"),
                literal(f"درخواست استعلام جدید: {r.title}"[:200]),
                literal(f"{t.agency.name_fa} · {r.reference}"),
                literal(f"/supplier/rfqs/{r.id}"),
                func.jsonb_build_object("rfq_id", str(r.id)),
            ),
        )
    )


def list_agency_rfqs(
    db: Session, t: TenantContext, status: str | None, offset: int, limit: int
) -> tuple[list[Rfq], int]:
    expire_stale(db)
    stmt = select(Rfq).where(Rfq.agency_id == t.agency_id)
    if status:
        stmt = stmt.where(Rfq.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Rfq.created_at.desc()).offset(offset).limit(limit)).scalars()
    return list(rows), total


def get_agency_rfq(
    db: Session, t: TenantContext, rfq_id: uuid.UUID, *, for_update: bool = False
) -> Rfq:
    stmt = select(Rfq).where(Rfq.id == rfq_id, Rfq.agency_id == t.agency_id)
    if for_update:
        stmt = stmt.with_for_update()
    r = db.execute(stmt).scalar_one_or_none()
    if r is None:
        raise NotFound("RFQ not found", code="rfq_not_found")
    return r


def cancel_rfq(
    db: Session, t: TenantContext, rfq_id: uuid.UUID, reason: str | None, client: ClientInfo
) -> Rfq:
    expire_stale(db)
    r = get_agency_rfq(db, t, rfq_id, for_update=True)
    if r.status != "open":
        raise InvalidState("Only an open RFQ can be cancelled", details={"status": r.status})
    r.status = "cancelled"
    r.closed_at = _now()
    live = db.execute(
        select(RfqOffer)
        .where(RfqOffer.rfq_id == r.id, RfqOffer.status.in_(ACTIVE_OFFER_STATUSES))
        .with_for_update()
    ).scalars()
    for o in live:
        o.status = "declined"
        o.closed_reason = "rfq_cancelled"
        notify(
            db,
            "rfq.cancelled",
            f"استعلام {r.reference} لغو شد",
            supplier_id=o.supplier_id,
            body=reason,
            link=f"/supplier/rfqs/{r.id}",
            data={"rfq_id": r.id, "offer_id": o.id},
        )
    db.flush()
    _audit(
        db,
        "marketplace.rfq.cancelled",
        t.principal.user_id,
        client,
        target_type="rfq",
        target_id=r.id,
        agency_id=t.agency_id,
        reason=reason,
    )
    return r


def list_supplier_rfqs(
    db: Session, ctx: SupplierContext, scope: str, offset: int, limit: int
) -> tuple[list[SupplierRfqOut], int]:
    """``scope``: ``open`` (still accepting offers) or ``mine`` (RFQs I have offered on).
    RLS decides which RFQs a supplier can see at all."""
    expire_stale(db)
    mine = select(RfqOffer.rfq_id).where(RfqOffer.supplier_id == ctx.supplier_id)
    stmt = select(Rfq)
    if scope == "mine":
        stmt = stmt.where(Rfq.id.in_(mine))
    else:
        stmt = stmt.where(Rfq.status == "open", Rfq.expires_at > _now())
    if ctx.supplier.agency_id:
        stmt = stmt.where(Rfq.agency_id != ctx.supplier.agency_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Rfq.expires_at).offset(offset).limit(limit)).scalars()
    return [supplier_rfq_out(db, ctx, r) for r in rows], total


def supplier_rfq_out(db: Session, ctx: SupplierContext, r: Rfq) -> SupplierRfqOut:
    my = db.execute(
        select(RfqOffer)
        .where(RfqOffer.rfq_id == r.id, RfqOffer.supplier_id == ctx.supplier_id)
        .order_by(RfqOffer.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    base = rfq_out(db, r).model_dump()
    base["offer_count"] = 0  # suppliers do not see the competition
    return SupplierRfqOut(**base, my_offer=offer_out(db, my, r.reference) if my else None)


def get_supplier_rfq(db: Session, ctx: SupplierContext, rfq_id: uuid.UUID) -> Rfq:
    expire_stale(db)
    r = db.get(Rfq, rfq_id)  # RLS: only matching / previously offered RFQs are visible
    if r is None or r.agency_id == ctx.supplier.agency_id:
        raise NotFound("RFQ not found", code="rfq_not_found")
    return r


# ---------------------------------------------------------------- offers


def _add_revision(
    db: Session,
    o: RfqOffer,
    *,
    action: str,
    side: str,
    amount: int,
    valid_until: datetime,
    message: str | None,
    user_id: uuid.UUID,
) -> None:
    if o.rounds >= MAX_ROUNDS and action != "offer":
        raise InvalidState("Negotiation round limit reached", code="round_limit")
    round_no = 1 if action == "offer" else o.rounds + 1
    # Core INSERT: the append-only table has no UPDATE grant, nothing to refresh.
    db.execute(
        insert(OfferRevision).values(
            id=uuid.uuid4(),
            offer_id=o.id,
            agency_id=o.agency_id,
            supplier_id=o.supplier_id,
            round=round_no,
            action=action,
            author_side=side,
            amount=amount,
            valid_until=valid_until,
            message=message,
            created_by=user_id,
        )
    )
    o.rounds = round_no
    o.current_amount = amount
    o.valid_until = valid_until


def submit_offer(
    db: Session, ctx: SupplierContext, rfq_id: uuid.UUID, body: OfferIn, client: ClientInfo
) -> RfqOffer:
    r = get_supplier_rfq(db, ctx, rfq_id)
    if not _accepting(r):
        raise InvalidState("This RFQ no longer accepts offers", code="rfq_closed")
    _check_window(body.valid_until, MIN_VALIDITY, MAX_VALIDITY, "valid_until")
    if body.product_id is not None:
        p = db.execute(
            select(TravelProduct).where(
                TravelProduct.id == body.product_id, TravelProduct.supplier_id == ctx.supplier_id
            )
        ).scalar_one_or_none()
        if p is None:
            raise NotFound("Product not found")
        if p.status != "published" or p.service_type != r.service_type:
            raise InvalidState(
                "The product must be published and of the RFQ's service type",
                code="product_mismatch",
            )
        if p.currency != r.currency:
            raise InvalidState("Currency mismatch", code="currency_mismatch")
    o = RfqOffer(
        rfq_id=r.id,
        agency_id=r.agency_id,
        supplier_id=ctx.supplier_id,
        product_id=body.product_id,
        status="pending_agency",
        current_amount=body.amount,
        currency=r.currency,
        valid_until=body.valid_until,
        rounds=1,
        created_by=ctx.principal.user_id,
    )
    db.add(o)
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        raise Conflict("You already have a live offer on this RFQ", code="offer_exists") from exc
    _add_revision(
        db,
        o,
        action="offer",
        side="supplier",
        amount=body.amount,
        valid_until=body.valid_until,
        message=body.message,
        user_id=ctx.principal.user_id,
    )
    db.flush()
    notify(
        db,
        "offer.received",
        f"پیشنهاد جدید برای {r.reference}",
        agency_id=r.agency_id,
        body=f"{ctx.supplier.name_fa}: {_fmt_amount(body.amount, r.currency)}",
        link=f"/marketplace/rfqs/{r.id}",
        data={"rfq_id": r.id, "offer_id": o.id},
    )
    _audit(
        db,
        "marketplace.offer.submitted",
        ctx.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        data={"rfq_id": str(r.id), "amount": body.amount},
    )
    return o


def _lock_offer(db: Session, offer_id: uuid.UUID, **owner: uuid.UUID) -> RfqOffer:
    stmt = select(RfqOffer).where(RfqOffer.id == offer_id)
    for col, value in owner.items():
        stmt = stmt.where(getattr(RfqOffer, col) == value)
    o = db.execute(stmt.with_for_update()).scalar_one_or_none()
    if o is None:
        raise NotFound("Offer not found", code="offer_not_found")
    return o


def _require(o: RfqOffer, status: str, round_no: int) -> None:
    if o.status != status:
        raise InvalidState("The offer is not waiting for you", details={"status": o.status})
    if o.rounds != round_no:
        raise Conflict(
            "The offer changed since you loaded it",
            code="stale_round",
            details={"round": o.rounds},
        )
    if o.valid_until <= _now():
        raise InvalidState("The offer has expired", code="offer_expired")


def _agency_locked(db: Session, t: TenantContext, offer_id: uuid.UUID) -> tuple[Rfq, RfqOffer]:
    """Lock RFQ then offer (fixed order)."""
    expire_stale(db)
    rfq_id = db.execute(
        select(RfqOffer.rfq_id).where(RfqOffer.id == offer_id, RfqOffer.agency_id == t.agency_id)
    ).scalar_one_or_none()
    if rfq_id is None:
        raise NotFound("Offer not found", code="offer_not_found")
    r = get_agency_rfq(db, t, rfq_id, for_update=True)
    o = _lock_offer(db, offer_id, agency_id=t.agency_id)
    return r, o


def agency_counter(
    db: Session, t: TenantContext, offer_id: uuid.UUID, body: CounterIn, client: ClientInfo
) -> RfqOffer:
    r, o = _agency_locked(db, t, offer_id)
    if r.status != "open":
        raise InvalidState("The RFQ is closed", code="rfq_closed")
    _require(o, "pending_agency", body.round)
    _check_window(body.valid_until, MIN_VALIDITY, MAX_VALIDITY, "valid_until")
    _add_revision(
        db,
        o,
        action="counter",
        side="agency",
        amount=body.amount,
        valid_until=body.valid_until,
        message=body.message,
        user_id=t.principal.user_id,
    )
    o.status = "pending_supplier"
    db.flush()
    notify(
        db,
        "offer.countered",
        f"پیشنهاد متقابل برای {r.reference}",
        supplier_id=o.supplier_id,
        body=f"{t.agency.name_fa}: {_fmt_amount(body.amount, o.currency)}",
        link=f"/supplier/rfqs/{r.id}",
        data={"rfq_id": r.id, "offer_id": o.id},
    )
    _audit(
        db,
        "marketplace.offer.countered",
        t.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        agency_id=t.agency_id,
        data={"side": "agency", "amount": body.amount, "round": o.rounds},
    )
    return o


def agency_reject(
    db: Session, t: TenantContext, offer_id: uuid.UUID, body: OfferDecisionIn, client: ClientInfo
) -> RfqOffer:
    r, o = _agency_locked(db, t, offer_id)
    if o.status not in ACTIVE_OFFER_STATUSES:
        raise InvalidState("The offer is already closed", details={"status": o.status})
    if o.rounds != body.round:
        raise Conflict("The offer changed since you loaded it", code="stale_round")
    o.status = "rejected"
    o.closed_reason = body.reason
    db.flush()
    notify(
        db,
        "offer.rejected",
        f"پیشنهاد شما برای {r.reference} رد شد",
        supplier_id=o.supplier_id,
        body=body.reason,
        link=f"/supplier/rfqs/{r.id}",
        data={"rfq_id": r.id, "offer_id": o.id},
    )
    _audit(
        db,
        "marketplace.offer.rejected",
        t.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        agency_id=t.agency_id,
        reason=body.reason,
    )
    return o


def agency_accept(
    db: Session, t: TenantContext, offer_id: uuid.UUID, body: OfferDecisionIn, client: ClientInfo
) -> tuple[RfqOffer, PriceLock]:
    r, o = _agency_locked(db, t, offer_id)
    if r.status != "open":
        raise InvalidState("The RFQ is no longer open", code="rfq_not_open")
    _require(o, "pending_agency", body.round)
    now = _now()
    o.status = "accepted"
    o.accepted_at = now
    db.flush()
    r.status = "awarded"
    r.awarded_offer_id = o.id
    r.closed_at = now
    others = db.execute(
        select(RfqOffer)
        .where(
            RfqOffer.rfq_id == r.id,
            RfqOffer.id != o.id,
            RfqOffer.status.in_(ACTIVE_OFFER_STATUSES),
        )
        .with_for_update()
    ).scalars()
    for other in others:
        other.status = "declined"
        other.closed_reason = "awarded_elsewhere"
        notify(
            db,
            "offer.declined",
            f"استعلام {r.reference} به پیشنهاد دیگری واگذار شد",
            supplier_id=other.supplier_id,
            link=f"/supplier/rfqs/{r.id}",
            data={"rfq_id": r.id, "offer_id": other.id},
        )
    lock = PriceLock(
        agency_id=t.agency_id,
        supplier_id=o.supplier_id,
        rfq_id=r.id,
        offer_id=o.id,
        product_id=o.product_id,
        service_type=r.service_type,
        amount=o.current_amount,
        currency=o.currency,
        expires_at=o.valid_until,
        terms={
            "rfq_reference": r.reference,
            "title": r.title,
            "start_date": r.start_date.isoformat(),
            "end_date": r.end_date.isoformat() if r.end_date else None,
            "adults": r.adults,
            "children": r.children,
            "infants": r.infants,
            "units": r.units,
            "origin_city_id": str(r.origin_city_id) if r.origin_city_id else None,
            "destination_city_id": (str(r.destination_city_id) if r.destination_city_id else None),
            "round": o.rounds,
        },
        created_by=t.principal.user_id,
    )
    db.add(lock)
    db.flush()
    notify(
        db,
        "offer.accepted",
        f"پیشنهاد شما برای {r.reference} پذیرفته شد",
        supplier_id=o.supplier_id,
        body=f"{_fmt_amount(o.current_amount, o.currency)} · این پذیرش هنوز رزرو قطعی نیست",
        link=f"/supplier/rfqs/{r.id}",
        data={"rfq_id": r.id, "offer_id": o.id, "price_lock_id": lock.id},
    )
    _audit(
        db,
        "marketplace.offer.accepted",
        t.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        agency_id=t.agency_id,
        data={
            "rfq_id": str(r.id),
            "amount": o.current_amount,
            "currency": o.currency,
            "price_lock_id": str(lock.id),
        },
    )
    return o, lock


def _supplier_locked(db: Session, ctx: SupplierContext, offer_id: uuid.UUID) -> RfqOffer:
    expire_stale(db)
    return _lock_offer(db, offer_id, supplier_id=ctx.supplier_id)


def _rfq_open(db: Session, rfq_id: uuid.UUID) -> Rfq:
    r = db.get(Rfq, rfq_id)
    if r is None or r.status != "open":
        raise InvalidState("The RFQ is closed", code="rfq_closed")
    return r


def supplier_counter(
    db: Session, ctx: SupplierContext, offer_id: uuid.UUID, body: CounterIn, client: ClientInfo
) -> RfqOffer:
    o = _supplier_locked(db, ctx, offer_id)
    _require(o, "pending_supplier", body.round)
    r = _rfq_open(db, o.rfq_id)
    _check_window(body.valid_until, MIN_VALIDITY, MAX_VALIDITY, "valid_until")
    _add_revision(
        db,
        o,
        action="counter",
        side="supplier",
        amount=body.amount,
        valid_until=body.valid_until,
        message=body.message,
        user_id=ctx.principal.user_id,
    )
    o.status = "pending_agency"
    db.flush()
    notify(
        db,
        "offer.countered",
        f"پیشنهاد متقابل برای {r.reference}",
        agency_id=o.agency_id,
        body=f"{ctx.supplier.name_fa}: {_fmt_amount(body.amount, o.currency)}",
        link=f"/marketplace/rfqs/{r.id}",
        data={"rfq_id": r.id, "offer_id": o.id},
    )
    _audit(
        db,
        "marketplace.offer.countered",
        ctx.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        data={"side": "supplier", "amount": body.amount, "round": o.rounds},
    )
    return o


def supplier_agree(
    db: Session, ctx: SupplierContext, offer_id: uuid.UUID, body: AgreeIn, client: ClientInfo
) -> RfqOffer:
    """Agree to the agency's counter. The agency still has to accept (and award)."""
    o = _supplier_locked(db, ctx, offer_id)
    _require(o, "pending_supplier", body.round)
    r = _rfq_open(db, o.rfq_id)
    _check_window(body.valid_until, MIN_VALIDITY, MAX_VALIDITY, "valid_until")
    _add_revision(
        db,
        o,
        action="agree",
        side="supplier",
        amount=o.current_amount,
        valid_until=body.valid_until,
        message=body.message,
        user_id=ctx.principal.user_id,
    )
    o.status = "pending_agency"
    db.flush()
    notify(
        db,
        "offer.agreed",
        f"{ctx.supplier.name_fa} پیشنهاد شما را برای {r.reference} پذیرفت",
        agency_id=o.agency_id,
        body=f"{_fmt_amount(o.current_amount, o.currency)} · برای نهایی کردن، پیشنهاد را بپذیرید",
        link=f"/marketplace/rfqs/{r.id}",
        data={"rfq_id": r.id, "offer_id": o.id},
    )
    _audit(
        db,
        "marketplace.offer.agreed",
        ctx.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        data={"amount": o.current_amount, "round": o.rounds},
    )
    return o


def supplier_withdraw(
    db: Session,
    ctx: SupplierContext,
    offer_id: uuid.UUID,
    body: OfferDecisionIn,
    client: ClientInfo,
) -> RfqOffer:
    o = _supplier_locked(db, ctx, offer_id)
    if o.status not in ACTIVE_OFFER_STATUSES:
        raise InvalidState("The offer is already closed", details={"status": o.status})
    if o.rounds != body.round:
        raise Conflict("The offer changed since you loaded it", code="stale_round")
    o.status = "withdrawn"
    o.closed_reason = body.reason
    db.flush()
    ref = db.execute(select(Rfq.reference).where(Rfq.id == o.rfq_id)).scalar_one()
    notify(
        db,
        "offer.withdrawn",
        f"{ctx.supplier.name_fa} پیشنهاد خود را برای {ref} پس گرفت",
        agency_id=o.agency_id,
        body=body.reason,
        link=f"/marketplace/rfqs/{o.rfq_id}",
        data={"rfq_id": o.rfq_id, "offer_id": o.id},
    )
    _audit(
        db,
        "marketplace.offer.withdrawn",
        ctx.principal.user_id,
        client,
        target_type="rfq_offer",
        target_id=o.id,
        reason=body.reason,
    )
    return o


def list_supplier_offers(
    db: Session, ctx: SupplierContext, status: str | None, offset: int, limit: int
) -> tuple[list[OfferOut], int]:
    expire_stale(db)
    stmt = select(RfqOffer).where(RfqOffer.supplier_id == ctx.supplier_id)
    if status:
        stmt = stmt.where(RfqOffer.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(RfqOffer.updated_at.desc()).offset(offset).limit(limit)
    ).scalars()
    return [offer_out(db, o) for o in rows], total


# ---------------------------------------------------------------- price locks


def list_price_locks(
    db: Session, t: TenantContext, status: str | None, offset: int, limit: int
) -> tuple[list[PriceLock], int]:
    expire_stale(db)
    stmt = select(PriceLock).where(PriceLock.agency_id == t.agency_id)
    if status:
        stmt = stmt.where(PriceLock.status == status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(PriceLock.created_at.desc()).offset(offset).limit(limit)
    ).scalars()
    return list(rows), total


# ---------------------------------------------------------------- notifications


def list_notifications(
    db: Session,
    recipient: Any,
    *,
    unread_only: bool,
    offset: int,
    limit: int,
) -> tuple[list[Notification], int, int]:
    stmt = select(Notification).where(recipient)
    unread = db.execute(
        select(func.count()).select_from(stmt.where(Notification.read_at.is_(None)).subquery())
    ).scalar_one()
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Notification.created_at.desc()).offset(offset).limit(limit)
    ).scalars()
    return list(rows), total, unread


def mark_read(db: Session, recipient: Any, notification_id: uuid.UUID | None) -> int:
    cond = and_(recipient, Notification.read_at.is_(None))
    if notification_id is not None:
        cond = and_(cond, Notification.id == notification_id)
    res = db.execute(
        update(Notification)
        .where(cond)
        .values(read_at=_now())
        .execution_options(synchronize_session=False)
    )
    return int(res.rowcount or 0)  # type: ignore[attr-defined]
