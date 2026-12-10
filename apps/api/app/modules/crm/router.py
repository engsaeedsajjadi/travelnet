"""Agency CRM endpoints (agency.crm.manage)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.auth import TenantContext, require_agency
from app.core.db import get_db
from app.core.pagination import Page, PageParams, page_params
from app.modules.bookings import service as bookings
from app.modules.bookings.schemas import BookingSummaryOut
from app.modules.crm import service
from app.modules.crm.models import CrmCustomer
from app.modules.crm.schemas import (
    ActivityIn,
    ActivityOut,
    AssigneeOut,
    ContactIn,
    ContactOut,
    CustomerDetailOut,
    CustomerIn,
    CustomerOut,
    CustomerUpdateIn,
    NationalIdOut,
    TaskOut,
)
from app.modules.identity.rbac import P
from app.modules.identity.router import _client

crm_router = APIRouter(prefix="/agencies/current/crm", tags=["crm"])
CRM = require_agency(P.AGENCY_CRM_MANAGE)


def _out(db: Session, rows: list[CrmCustomer]) -> list[CustomerOut]:
    names = service.assignees(db, {c.assigned_to for c in rows if c.assigned_to})
    out = []
    for c in rows:
        o = CustomerOut.model_validate(c)
        if c.assigned_to:
            o.assignee = AssigneeOut(id=c.assigned_to, full_name=names.get(c.assigned_to))
        out.append(o)
    return out


def _detail(db: Session, t: TenantContext, customer_id: uuid.UUID) -> CustomerDetailOut:
    d = service.detail(db, t, customer_id)
    base = _out(db, [d["customer"]])[0]
    return CustomerDetailOut(
        **base.model_dump(),
        contacts=[ContactOut.model_validate(x) for x in d["contacts"]],
        activities=[ActivityOut.model_validate(x) for x in d["activities"]],
        bookings_count=d["bookings_count"],
    )


@crm_router.get("/customers", response_model=Page[CustomerOut])
def list_customers(
    q: str | None = Query(default=None, max_length=100),
    customer_status: str | None = Query(
        default=None, alias="status", pattern="^(lead|active|inactive)$"
    ),
    tag: str | None = Query(default=None, max_length=40),
    mine: bool = False,
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> Page[CustomerOut]:
    rows, total = service.list_customers(
        db,
        t,
        q=q,
        status=customer_status,
        tag=tag,
        mine=mine,
        offset=pg.offset,
        limit=pg.page_size,
    )
    return Page(items=_out(db, rows), total=total, page=pg.page, page_size=pg.page_size)


@crm_router.post("/customers", response_model=CustomerDetailOut, status_code=201)
def create_customer(
    body: CustomerIn,
    request: Request,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> CustomerDetailOut:
    c = service.create_customer(db, t, body.model_dump(), _client(request))
    return _detail(db, t, c.id)


@crm_router.get("/customers/{customer_id}", response_model=CustomerDetailOut)
def get_customer(
    customer_id: uuid.UUID, t: TenantContext = Depends(CRM), db: Session = Depends(get_db)
) -> CustomerDetailOut:
    return _detail(db, t, customer_id)


@crm_router.patch("/customers/{customer_id}", response_model=CustomerDetailOut)
def update_customer(
    customer_id: uuid.UUID,
    body: CustomerUpdateIn,
    request: Request,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> CustomerDetailOut:
    data = body.model_dump(exclude_unset=True)
    data["version"] = body.version
    service.update_customer(db, t, customer_id, data, _client(request))
    return _detail(db, t, customer_id)


@crm_router.post("/customers/{customer_id}/national-id", response_model=NationalIdOut)
def reveal_national_id(
    customer_id: uuid.UUID,
    request: Request,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> NationalIdOut:
    """Full national ID; every view is written to the audit log."""
    return NationalIdOut(
        national_id=service.reveal_national_id(db, t, customer_id, _client(request))
    )


@crm_router.get("/customers/{customer_id}/bookings", response_model=list[BookingSummaryOut])
def customer_bookings(
    customer_id: uuid.UUID, t: TenantContext = Depends(CRM), db: Session = Depends(get_db)
) -> list[BookingSummaryOut]:
    c = service.get_customer(db, t, customer_id)
    return bookings.booking_summaries(db, service.customer_bookings(db, t, c))


@crm_router.post("/customers/{customer_id}/contacts", response_model=ContactOut, status_code=201)
def add_contact(
    customer_id: uuid.UUID,
    body: ContactIn,
    request: Request,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> ContactOut:
    return ContactOut.model_validate(
        service.add_contact(db, t, customer_id, body.model_dump(), _client(request))
    )


@crm_router.delete(
    "/customers/{customer_id}/contacts/{contact_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_contact(
    customer_id: uuid.UUID,
    contact_id: uuid.UUID,
    request: Request,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> Response:
    service.delete_contact(db, t, customer_id, contact_id, _client(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@crm_router.post("/customers/{customer_id}/activities", response_model=ActivityOut, status_code=201)
def add_activity(
    customer_id: uuid.UUID,
    body: ActivityIn,
    request: Request,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> ActivityOut:
    return ActivityOut.model_validate(
        service.add_activity(db, t, customer_id, body.model_dump(), _client(request))
    )


@crm_router.post("/tasks/{activity_id}/done", response_model=ActivityOut)
def task_done(
    activity_id: uuid.UUID,
    done: bool = True,
    t: TenantContext = Depends(CRM),
    db: Session = Depends(get_db),
) -> ActivityOut:
    return ActivityOut.model_validate(service.complete_task(db, t, activity_id, done))


@crm_router.get("/tasks", response_model=list[TaskOut])
def open_tasks(
    mine: bool = False, t: TenantContext = Depends(CRM), db: Session = Depends(get_db)
) -> list[TaskOut]:
    return [
        TaskOut(**ActivityOut.model_validate(a).model_dump(), customer_name=name)
        for a, name in service.open_tasks(db, t, mine)
    ]
