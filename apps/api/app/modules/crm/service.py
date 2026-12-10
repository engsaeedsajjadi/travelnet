"""Agency CRM. Every query runs in the agency's RLS context and also filters by agency_id."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.auth import TenantContext
from app.core.crypto import decrypt_json, encrypt_json
from app.core.errors import AppError, Conflict, NotFound
from app.modules.agencies.models import AgencyUser
from app.modules.bookings.models import Booking
from app.modules.crm.models import CrmActivity, CrmContact, CrmCustomer
from app.modules.identity.models import User
from app.modules.identity.service import ClientInfo


def _now() -> datetime:
    return datetime.now(UTC)


def _aad(c: CrmCustomer) -> str:
    return f"crm_customer:{c.agency_id}:{c.id}"


def _check_assignee(db: Session, agency_id: uuid.UUID, user_id: uuid.UUID | None) -> None:
    if user_id is None:
        return
    ok = db.execute(
        select(AgencyUser.id).where(
            AgencyUser.agency_id == agency_id,
            AgencyUser.user_id == user_id,
            AgencyUser.status == "active",
        )
    ).first()
    if not ok:
        raise AppError(
            "Assignee must be an active member of the agency",
            code="invalid_assignee",
            status_code=422,
        )


def _audit(
    db: Session, t: TenantContext, action: str, target: uuid.UUID, client: ClientInfo, **data: Any
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        category="crm",
        target_type="crm_customer",
        target_id=target,
        data=data,
        request_id=client.request_id,
        ip=client.ip,
    )


def _flush_unique(db: Session) -> None:
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        raise Conflict(
            "A customer with this mobile already exists", code="customer_exists"
        ) from exc


def create_customer(
    db: Session, t: TenantContext, data: dict[str, Any], client: ClientInfo
) -> CrmCustomer:
    _check_assignee(db, t.agency_id, data.get("assigned_to"))
    nid = data.pop("national_id", None)
    c = CrmCustomer(id=uuid.uuid4(), agency_id=t.agency_id, created_by=t.principal.user_id, **data)
    if nid:
        c.national_id_enc = encrypt_json({"n": nid}, aad=_aad(c))
        c.national_id_last4 = nid[-4:]
    db.add(c)
    _flush_unique(db)
    _audit(db, t, "crm.customer.created", c.id, client)
    return c


def get_customer(db: Session, t: TenantContext, customer_id: uuid.UUID) -> CrmCustomer:
    c = db.execute(
        select(CrmCustomer).where(
            CrmCustomer.id == customer_id, CrmCustomer.agency_id == t.agency_id
        )
    ).scalar_one_or_none()
    if c is None:
        raise NotFound("Customer not found", code="customer_not_found")
    return c


def update_customer(
    db: Session, t: TenantContext, customer_id: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> CrmCustomer:
    c = get_customer(db, t, customer_id)
    if data.pop("version") != c.version:
        raise Conflict("Customer changed meanwhile", code="stale_version")
    if "assigned_to" in data:
        _check_assignee(db, t.agency_id, data["assigned_to"])
    changed = {}
    for k, v in data.items():
        if getattr(c, k) != v:
            changed[k] = str(v)
            setattr(c, k, v)
    if changed:
        c.version += 1
        _flush_unique(db)
        _audit(db, t, "crm.customer.updated", c.id, client, fields=sorted(changed))
    return c


def reveal_national_id(
    db: Session, t: TenantContext, customer_id: uuid.UUID, client: ClientInfo
) -> str:
    c = get_customer(db, t, customer_id)
    if not c.national_id_enc:
        raise NotFound("No national ID on file", code="not_found")
    _audit(db, t, "crm.customer.national_id_viewed", c.id, client)
    return str(decrypt_json(c.national_id_enc, aad=_aad(c))["n"])


def list_customers(
    db: Session,
    t: TenantContext,
    *,
    q: str | None,
    status: str | None,
    tag: str | None,
    mine: bool,
    offset: int,
    limit: int,
) -> tuple[list[CrmCustomer], int]:
    stmt = select(CrmCustomer).where(CrmCustomer.agency_id == t.agency_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                CrmCustomer.name.ilike(like),
                CrmCustomer.mobile.ilike(like),
                CrmCustomer.email.ilike(like),
            )
        )
    if status:
        stmt = stmt.where(CrmCustomer.status == status)
    if tag:
        stmt = stmt.where(CrmCustomer.tags.contains([tag]))
    if mine:
        stmt = stmt.where(CrmCustomer.assigned_to == t.principal.user_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(CrmCustomer.updated_at.desc()).offset(offset).limit(limit)
    ).scalars()
    return list(rows), int(total)


def assignees(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str | None]:
    if not ids:
        return {}
    return dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).all())


def add_contact(
    db: Session, t: TenantContext, customer_id: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> CrmContact:
    c = get_customer(db, t, customer_id)
    contact = CrmContact(id=uuid.uuid4(), agency_id=t.agency_id, customer_id=c.id, **data)
    db.add(contact)
    db.flush()
    _audit(db, t, "crm.contact.added", c.id, client)
    return contact


def delete_contact(
    db: Session, t: TenantContext, customer_id: uuid.UUID, contact_id: uuid.UUID, client: ClientInfo
) -> None:
    c = get_customer(db, t, customer_id)
    contact = db.execute(
        select(CrmContact).where(CrmContact.id == contact_id, CrmContact.customer_id == c.id)
    ).scalar_one_or_none()
    if contact is None:
        raise NotFound("Contact not found", code="not_found")
    db.delete(contact)
    db.flush()
    _audit(db, t, "crm.contact.removed", c.id, client)


def add_activity(
    db: Session, t: TenantContext, customer_id: uuid.UUID, data: dict[str, Any], client: ClientInfo
) -> CrmActivity:
    c = get_customer(db, t, customer_id)
    if data["kind"] != "task":
        data["due_at"] = None
    a = CrmActivity(
        id=uuid.uuid4(),
        agency_id=t.agency_id,
        customer_id=c.id,
        author_id=t.principal.user_id,
        **data,
    )
    db.add(a)
    c.updated_at = _now()
    db.flush()
    return a


def complete_task(db: Session, t: TenantContext, activity_id: uuid.UUID, done: bool) -> CrmActivity:
    a = db.execute(
        select(CrmActivity).where(
            CrmActivity.id == activity_id, CrmActivity.agency_id == t.agency_id
        )
    ).scalar_one_or_none()
    if a is None or a.kind != "task":
        raise NotFound("Task not found", code="not_found")
    a.done_at = _now() if done else None
    db.flush()
    return a


def detail(db: Session, t: TenantContext, customer_id: uuid.UUID) -> dict[str, Any]:
    c = get_customer(db, t, customer_id)
    contacts = db.execute(
        select(CrmContact).where(CrmContact.customer_id == c.id).order_by(CrmContact.created_at)
    ).scalars()
    activities = db.execute(
        select(CrmActivity)
        .where(CrmActivity.customer_id == c.id)
        .order_by(CrmActivity.created_at.desc())
        .limit(200)
    ).scalars()
    return {
        "customer": c,
        "contacts": list(contacts),
        "activities": list(activities),
        "bookings_count": len(customer_bookings(db, t, c)),
    }


def customer_bookings(db: Session, t: TenantContext, c: CrmCustomer) -> list[Booking]:
    """The agency's bookings whose contact mobile is the customer's (no stored link)."""
    if not c.mobile:
        return []
    return list(
        db.execute(
            select(Booking)
            .where(Booking.agency_id == t.agency_id, Booking.contact_mobile == c.mobile)
            .order_by(Booking.created_at.desc())
            .limit(100)
        ).scalars()
    )


def open_tasks(db: Session, t: TenantContext, mine: bool) -> list[tuple[CrmActivity, str]]:
    stmt = (
        select(CrmActivity, CrmCustomer.name)
        .join(CrmCustomer, CrmCustomer.id == CrmActivity.customer_id)
        .where(
            CrmActivity.agency_id == t.agency_id,
            CrmActivity.kind == "task",
            CrmActivity.done_at.is_(None),
        )
        .order_by(CrmActivity.due_at.asc().nulls_last())
        .limit(200)
    )
    if mine:
        stmt = stmt.where(
            or_(
                CrmCustomer.assigned_to == t.principal.user_id,
                CrmActivity.author_id == t.principal.user_id,
            )
        )
    return [(a, n) for a, n in db.execute(stmt).all()]
