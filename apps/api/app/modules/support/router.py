"""Support tickets and booking disputes for agencies, suppliers, customers and the platform."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.auth import (
    Principal,
    SupplierContext,
    TenantContext,
    get_principal,
    require_agency,
    require_platform,
    require_supplier,
)
from app.core.config import get_settings
from app.core.db import get_db
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import StoredFile, store_upload
from app.modules.bookings.models import Booking
from app.modules.documents.router import _download
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.support import service
from app.modules.support.models import Dispute, SupportTicket
from app.modules.support.schemas import (
    Category,
    DecisionIn,
    DisputeDetailOut,
    DisputeIn,
    DisputeOut,
    EvidenceOut,
    MessageOut,
    Priority,
    SupplierResponseIn,
    TicketDetailOut,
    TicketOut,
    TicketUpdateIn,
)
from app.modules.support.service import Requester

TICKET_STATUS = "^(active|open|awaiting_requester|resolved|closed)$"
DISPUTE_STATUS = "^(active|open|under_review|resolved|rejected|withdrawn)$"


# ---------------------------------------------------------------- requester dependencies


def _agency_requester(perm: str) -> Callable[..., Requester]:
    def dep(t: TenantContext = Depends(require_agency(perm))) -> Requester:
        return Requester("agency", t.principal.user_id, agency_id=t.agency_id)

    return dep


def _supplier_requester(perm: str) -> Callable[..., Requester]:
    def dep(ctx: SupplierContext = Depends(require_supplier(perm))) -> Requester:
        return Requester("supplier", ctx.principal.user_id, supplier_id=ctx.supplier_id)

    return dep


def _customer_requester(principal: Principal = Depends(get_principal)) -> Requester:
    return Requester("customer", principal.user_id)


def _upload(prefix: str, file: UploadFile | None) -> StoredFile | None:
    if file is None or not file.filename:
        return None
    data = file.file.read(get_settings().max_upload_bytes + 1)
    return store_upload(prefix, data, file.filename)


def _page[T](items: list[T], total: int, pg: PageParams) -> Page[T]:
    return Page(items=items, total=total, page=pg.page, page_size=pg.page_size)


def _ticket_out(t: SupportTicket) -> TicketOut:
    out = TicketOut.model_validate(t)
    out.sla_state = service.sla_state(t)
    return out


def _ticket_detail(db: Session, t: SupportTicket, platform: bool) -> TicketDetailOut:
    msgs = service.messages(db, t, include_internal=platform)
    names = service.users_brief(db, {m.author_id for m in msgs} | {t.created_by})
    out = []
    for m in msgs:
        mo = MessageOut.model_validate(m)
        # Staff names are shown to staff only; requesters see «پشتیبانی تراول‌نت».
        mo.author_name = (
            names.get(m.author_id) if platform or m.author_side == "requester" else None
        )
        out.append(mo)
    return TicketDetailOut(
        **_ticket_out(t).model_dump(),
        messages=out,
        requester_name=names.get(t.created_by),
    )


def _dispute_detail(db: Session, d: Dispute) -> DisputeDetailOut:
    from app.core.db import platform_scope  # noqa: PLC0415

    with platform_scope(db):
        b = db.get(Booking, d.booking_id)
    return DisputeDetailOut(
        **DisputeOut.model_validate(d).model_dump(),
        evidence=[EvidenceOut.model_validate(e) for e in service.evidence(db, d)],
        booking_reference=b.reference if b else None,
        refundable=(b.paid_amount - b.refunded_amount) if b else None,
    )


def requester_ticket_routes(
    router: APIRouter, prefix: str, dep: Callable[..., Requester], storage_prefix: str
) -> None:
    """Ticket endpoints for one kind of requester (agency, supplier or customer)."""

    @router.get(f"{prefix}/support/tickets", response_model=Page[TicketOut])
    def list_tickets(
        ticket_status: str | None = Query(default=None, alias="status", pattern=TICKET_STATUS),
        pg: PageParams = Depends(page_params),
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> Page[TicketOut]:
        rows, total = service.list_tickets(
            db, r, status=ticket_status, offset=pg.offset, limit=pg.page_size
        )
        return _page([_ticket_out(t) for t in rows], total, pg)

    @router.post(
        f"{prefix}/support/tickets",
        response_model=TicketDetailOut,
        status_code=status.HTTP_201_CREATED,
    )
    def open_ticket(
        request: Request,
        subject: str = Form(min_length=3, max_length=200),
        category: Category = Form(...),
        body: str = Form(min_length=1, max_length=8000),
        priority: Priority = Form("normal"),
        booking_id: uuid.UUID | None = Form(None),
        file: UploadFile | None = File(None),
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> TicketDetailOut:
        stored = _upload(f"support/{storage_prefix}", file)
        t = service.create_ticket(
            db,
            r,
            {
                "subject": subject,
                "category": category,
                "priority": priority,
                "body": body,
                "booking_id": booking_id,
            },
            stored,
            _client(request),
        )
        return _ticket_detail(db, t, platform=False)

    @router.get(f"{prefix}/support/tickets/{{ticket_id}}", response_model=TicketDetailOut)
    def get_ticket(
        ticket_id: uuid.UUID, r: Requester = Depends(dep), db: Session = Depends(get_db)
    ) -> TicketDetailOut:
        return _ticket_detail(db, service.requester_ticket(db, r, ticket_id), platform=False)

    @router.post(f"{prefix}/support/tickets/{{ticket_id}}/messages", response_model=TicketDetailOut)
    def reply(
        ticket_id: uuid.UUID,
        request: Request,
        body: str = Form(min_length=1, max_length=8000),
        file: UploadFile | None = File(None),
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> TicketDetailOut:
        service.requester_ticket(db, r, ticket_id)
        stored = _upload(f"support/{storage_prefix}", file)
        t = service.requester_reply(db, r, ticket_id, body, stored, _client(request))
        return _ticket_detail(db, t, platform=False)

    @router.post(f"{prefix}/support/tickets/{{ticket_id}}/close", response_model=TicketOut)
    def close(
        ticket_id: uuid.UUID, r: Requester = Depends(dep), db: Session = Depends(get_db)
    ) -> TicketOut:
        return _ticket_out(service.requester_close(db, r, ticket_id))

    @router.get(f"{prefix}/support/tickets/{{ticket_id}}/messages/{{message_id}}/attachment")
    def download(
        ticket_id: uuid.UUID,
        message_id: uuid.UUID,
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> Response:
        t = service.requester_ticket(db, r, ticket_id)
        return _download(service.attachment(db, message_id, t, platform=False))


def requester_dispute_routes(
    router: APIRouter,
    prefix: str,
    dep: Callable[..., Requester],
    storage_prefix: str,
    *,
    buyer: bool,
) -> None:
    @router.get(f"{prefix}/disputes", response_model=Page[DisputeOut])
    def list_disputes(
        dispute_status: str | None = Query(default=None, alias="status", pattern=DISPUTE_STATUS),
        pg: PageParams = Depends(page_params),
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> Page[DisputeOut]:
        rows, total = service.list_disputes(db, r, dispute_status, pg.offset, pg.page_size)
        return _page([DisputeOut.model_validate(d) for d in rows], total, pg)

    @router.get(f"{prefix}/disputes/{{dispute_id}}", response_model=DisputeDetailOut)
    def get_dispute(
        dispute_id: uuid.UUID, r: Requester = Depends(dep), db: Session = Depends(get_db)
    ) -> DisputeDetailOut:
        return _dispute_detail(db, service.requester_dispute(db, r, dispute_id))

    @router.post(
        f"{prefix}/disputes/{{dispute_id}}/evidence",
        response_model=EvidenceOut,
        status_code=status.HTTP_201_CREATED,
    )
    def add_evidence(
        dispute_id: uuid.UUID,
        note: str | None = Form(None, max_length=4000),
        file: UploadFile | None = File(None),
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> EvidenceOut:
        d = service.requester_dispute(db, r, dispute_id)
        stored = _upload(f"disputes/{storage_prefix}", file)
        return EvidenceOut.model_validate(
            service.add_evidence(db, d, r.side, r.user_id, note, stored)
        )

    @router.get(f"{prefix}/disputes/{{dispute_id}}/evidence/{{evidence_id}}")
    def download_evidence(
        dispute_id: uuid.UUID,
        evidence_id: uuid.UUID,
        r: Requester = Depends(dep),
        db: Session = Depends(get_db),
    ) -> Response:
        d = service.requester_dispute(db, r, dispute_id)
        return _evidence_file(db, d, evidence_id)

    if buyer:

        @router.post(
            f"{prefix}/bookings/{{booking_id}}/disputes",
            response_model=DisputeDetailOut,
            status_code=status.HTTP_201_CREATED,
        )
        def open_dispute(
            booking_id: uuid.UUID,
            body: DisputeIn,
            request: Request,
            r: Requester = Depends(dep),
            db: Session = Depends(get_db),
        ) -> DisputeDetailOut:
            d = service.open_dispute(db, r, booking_id, body.model_dump(), _client(request))
            return _dispute_detail(db, d)

        @router.post(f"{prefix}/disputes/{{dispute_id}}/withdraw", response_model=DisputeOut)
        def withdraw(
            dispute_id: uuid.UUID,
            request: Request,
            r: Requester = Depends(dep),
            db: Session = Depends(get_db),
        ) -> DisputeOut:
            return DisputeOut.model_validate(service.withdraw(db, r, dispute_id, _client(request)))

    else:

        @router.post(f"{prefix}/disputes/{{dispute_id}}/response", response_model=DisputeOut)
        def respond(
            dispute_id: uuid.UUID,
            body: SupplierResponseIn,
            request: Request,
            r: Requester = Depends(dep),
            db: Session = Depends(get_db),
        ) -> DisputeOut:
            return DisputeOut.model_validate(
                service.supplier_respond(db, r, dispute_id, body.response, _client(request))
            )


def _evidence_file(db: Session, d: Dispute, evidence_id: uuid.UUID) -> Response:
    e = next((x for x in service.evidence(db, d) if x.id == evidence_id), None)
    if e is None or e.storage_key is None:
        from app.core.errors import NotFound  # noqa: PLC0415

        raise NotFound("File not found", code="not_found")
    return _download(e)


# ---------------------------------------------------------------- routers

support_router = APIRouter(tags=["support"])

_AGENCY_SUPPORT = _agency_requester(P.AGENCY_SUPPORT_MANAGE)
_AGENCY_DISPUTES = _agency_requester(P.AGENCY_BOOKINGS_MANAGE)
_SUPPLIER_SUPPORT = _supplier_requester(P.SUPPLIER_SUPPORT_MANAGE)
_SUPPLIER_DISPUTES = _supplier_requester(P.SUPPLIER_BOOKINGS_MANAGE)

requester_ticket_routes(support_router, "/agencies/current", _AGENCY_SUPPORT, "agency")
requester_ticket_routes(support_router, "/suppliers/current", _SUPPLIER_SUPPORT, "supplier")
requester_ticket_routes(support_router, "/me", _customer_requester, "customer")
requester_dispute_routes(
    support_router, "/agencies/current", _AGENCY_DISPUTES, "agency", buyer=True
)
requester_dispute_routes(support_router, "/me", _customer_requester, "customer", buyer=True)
requester_dispute_routes(
    support_router, "/suppliers/current", _SUPPLIER_DISPUTES, "supplier", buyer=False
)


# ---------------------------------------------------------------- platform

admin_support_router = APIRouter(prefix="/admin", tags=["admin"])
SUPPORT = require_platform(P.ADMIN_SUPPORT_MANAGE)
DISPUTES = require_platform(P.ADMIN_DISPUTES_MANAGE)


@admin_support_router.get("/support/tickets", response_model=Page[TicketOut])
def admin_tickets(
    ticket_status: str | None = Query(default=None, alias="status", pattern=TICKET_STATUS),
    priority: str | None = Query(default=None, pattern="^(low|normal|high|urgent)$"),
    mine: bool = False,
    q: str | None = Query(default=None, max_length=100),
    pg: PageParams = Depends(page_params),
    principal: Principal = Depends(SUPPORT),
    db: Session = Depends(get_db),
) -> Page[TicketOut]:
    rows, total = service.list_tickets(
        db,
        None,
        status=ticket_status,
        priority=priority,
        assigned_to=principal.user_id if mine else None,
        q=q,
        offset=pg.offset,
        limit=pg.page_size,
    )
    return _page([_ticket_out(t) for t in rows], total, pg)


@admin_support_router.get("/support/tickets/{ticket_id}", response_model=TicketDetailOut)
def admin_ticket(
    ticket_id: uuid.UUID, _: Principal = Depends(SUPPORT), db: Session = Depends(get_db)
) -> TicketDetailOut:
    return _ticket_detail(db, service.platform_ticket(db, ticket_id), platform=True)


@admin_support_router.post("/support/tickets/{ticket_id}/messages", response_model=TicketDetailOut)
def admin_reply(
    ticket_id: uuid.UUID,
    request: Request,
    body: str = Form(min_length=1, max_length=8000),
    internal: bool = Form(False),
    file: UploadFile | None = File(None),
    principal: Principal = Depends(SUPPORT),
    db: Session = Depends(get_db),
) -> TicketDetailOut:
    service.platform_ticket(db, ticket_id)
    stored = _upload("support/platform", file)
    t = service.platform_reply(
        db, principal.user_id, ticket_id, body, internal, stored, _client(request)
    )
    return _ticket_detail(db, t, platform=True)


@admin_support_router.patch("/support/tickets/{ticket_id}", response_model=TicketDetailOut)
def admin_update_ticket(
    ticket_id: uuid.UUID,
    body: TicketUpdateIn,
    request: Request,
    principal: Principal = Depends(SUPPORT),
    db: Session = Depends(get_db),
) -> TicketDetailOut:
    data: dict[str, Any] = body.model_dump(exclude_unset=True)
    data["version"] = body.version
    t = service.platform_update(db, principal.user_id, ticket_id, data, _client(request))
    return _ticket_detail(db, t, platform=True)


@admin_support_router.get("/support/tickets/{ticket_id}/messages/{message_id}/attachment")
def admin_download(
    ticket_id: uuid.UUID,
    message_id: uuid.UUID,
    _: Principal = Depends(SUPPORT),
    db: Session = Depends(get_db),
) -> Response:
    t = service.platform_ticket(db, ticket_id)
    return _download(service.attachment(db, message_id, t, platform=True))


@admin_support_router.get("/disputes", response_model=Page[DisputeOut])
def admin_disputes(
    dispute_status: str | None = Query(default=None, alias="status", pattern=DISPUTE_STATUS),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(DISPUTES),
    db: Session = Depends(get_db),
) -> Page[DisputeOut]:
    rows, total = service.list_disputes(db, None, dispute_status, pg.offset, pg.page_size)
    return _page([DisputeOut.model_validate(d) for d in rows], total, pg)


@admin_support_router.get("/disputes/{dispute_id}", response_model=DisputeDetailOut)
def admin_dispute(
    dispute_id: uuid.UUID, _: Principal = Depends(DISPUTES), db: Session = Depends(get_db)
) -> DisputeDetailOut:
    return _dispute_detail(db, service.platform_dispute(db, dispute_id))


@admin_support_router.post("/disputes/{dispute_id}/review", response_model=DisputeOut)
def admin_review(
    dispute_id: uuid.UUID,
    principal: Principal = Depends(DISPUTES),
    db: Session = Depends(get_db),
) -> DisputeOut:
    return DisputeOut.model_validate(service.start_review(db, principal.user_id, dispute_id))


@admin_support_router.post("/disputes/{dispute_id}/decision", response_model=DisputeDetailOut)
def admin_decide(
    dispute_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    principal: Principal = Depends(DISPUTES),
    db: Session = Depends(get_db),
) -> DisputeDetailOut:
    """Final. A refund is borne by the supplier and posted to the ledger immediately."""
    d = service.decide(
        db,
        principal.user_id,
        dispute_id,
        version=body.version,
        outcome=body.outcome,
        amount=body.amount,
        note=body.note,
        client=_client(request),
    )
    return _dispute_detail(db, d)


@admin_support_router.post(
    "/disputes/{dispute_id}/evidence",
    response_model=EvidenceOut,
    status_code=status.HTTP_201_CREATED,
)
def admin_evidence(
    dispute_id: uuid.UUID,
    note: str | None = Form(None, max_length=4000),
    file: UploadFile | None = File(None),
    principal: Principal = Depends(DISPUTES),
    db: Session = Depends(get_db),
) -> EvidenceOut:
    d = service.platform_dispute(db, dispute_id)
    stored = _upload("disputes/platform", file)
    return EvidenceOut.model_validate(
        service.add_evidence(db, d, "platform", principal.user_id, note, stored)
    )


@admin_support_router.get("/disputes/{dispute_id}/evidence/{evidence_id}")
def admin_download_evidence(
    dispute_id: uuid.UUID,
    evidence_id: uuid.UUID,
    _: Principal = Depends(DISPUTES),
    db: Session = Depends(get_db),
) -> Response:
    return _evidence_file(db, service.platform_dispute(db, dispute_id), evidence_id)
