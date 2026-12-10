from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core import audit
from app.core.auth import (
    Principal,
    TenantContext,
    get_principal,
    require_agency,
    require_platform,
)
from app.core.db import get_db
from app.core.errors import InvalidState, NotFound
from app.core.pagination import Page, PageParams, page_params
from app.modules.agencies import service
from app.modules.agencies.models import Agency, AgencyBranch
from app.modules.agencies.schemas import (
    AgencyCreateIn,
    AgencyDecisionIn,
    AgencyOut,
    AgencyUpdateIn,
    AuditLogOut,
    BranchIn,
    BranchOut,
    BranchUpdateIn,
    MemberAddIn,
    MemberOut,
    MembershipOut,
    MemberUpdateIn,
)
from app.modules.identity.rbac import P
from app.modules.identity.router import _client
from app.modules.system.models import AuditLog

agencies_router = APIRouter(prefix="/agencies", tags=["agencies"])
branches_router = APIRouter(prefix="/branches", tags=["branches"])
admin_agencies_router = APIRouter(prefix="/admin", tags=["admin"])


@agencies_router.post("", response_model=AgencyOut, status_code=status.HTTP_201_CREATED)
def register_agency(
    body: AgencyCreateIn,
    request: Request,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> Agency:
    return service.register_agency(db, p, body, _client(request))


@agencies_router.get("/mine", response_model=list[MembershipOut])
def my_agencies(
    p: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> list[MembershipOut]:
    return [
        MembershipOut(
            agency_id=a.id,
            agency_name_fa=a.name_fa,
            agency_status=a.status,
            role_code=rc,
            membership_status=m.status,
        )
        for m, a, rc in service.list_memberships(db, p)
    ]


@agencies_router.get("/current", response_model=AgencyOut)
def current_agency(t: TenantContext = Depends(require_agency(P.AGENCY_READ))) -> Agency:
    return t.agency


@agencies_router.patch("/current", response_model=AgencyOut)
def update_current_agency(
    body: AgencyUpdateIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_UPDATE)),
    db: Session = Depends(get_db),
) -> Agency:
    return service.update_agency(db, t, body, _client(request))


@agencies_router.post("/current/resubmit", response_model=AgencyOut)
def resubmit_for_verification(
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_UPDATE)),
    db: Session = Depends(get_db),
) -> Agency:
    if t.agency.status != "rejected":
        raise InvalidState("Only a rejected agency can be resubmitted")
    t.agency.status = "pending_verification"
    audit.record(
        db,
        "agency.resubmitted",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="agency",
        target_id=t.agency_id,
        request_id=_client(request).request_id,
    )
    return t.agency


@agencies_router.get("/current/members", response_model=list[MemberOut])
def list_members(
    t: TenantContext = Depends(require_agency(P.AGENCY_MEMBERS_READ)), db: Session = Depends(get_db)
) -> list[MemberOut]:
    return service.list_members(db, t)


@agencies_router.post(
    "/current/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED
)
def add_member(
    body: MemberAddIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> MemberOut:
    return service.add_member(db, t, body, _client(request))


@agencies_router.patch("/current/members/{member_id}", response_model=MemberOut)
def update_member(
    member_id: uuid.UUID,
    body: MemberUpdateIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_MEMBERS_MANAGE)),
    db: Session = Depends(get_db),
) -> MemberOut:
    return service.update_member(db, t, member_id, body, _client(request))


@agencies_router.get("/current/audit-logs", response_model=Page[AuditLogOut])
def agency_audit_logs(
    pg: PageParams = Depends(page_params),
    t: TenantContext = Depends(require_agency(P.AGENCY_AUDIT_READ)),
    db: Session = Depends(get_db),
) -> Page[AuditLogOut]:
    stmt = select(AuditLog).where(AuditLog.agency_id == t.agency_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(AuditLog.created_at.desc()).offset(pg.offset).limit(pg.page_size)
    ).scalars()
    return Page(
        items=[AuditLogOut.model_validate(r) for r in rows],
        total=total,
        page=pg.page,
        page_size=pg.page_size,
    )


# ---------------------------------------------------------------- /branches


@branches_router.get("", response_model=list[BranchOut])
def list_branches(
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)), db: Session = Depends(get_db)
) -> list[AgencyBranch]:
    return list(
        db.execute(
            select(AgencyBranch)
            .where(AgencyBranch.agency_id == t.agency_id)
            .order_by(AgencyBranch.is_headquarters.desc(), AgencyBranch.code)
        ).scalars()
    )


@branches_router.post("", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(
    body: BranchIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_BRANCHES_MANAGE)),
    db: Session = Depends(get_db),
) -> AgencyBranch:
    return service.create_branch(db, t, body, _client(request))


@branches_router.get("/{branch_id}", response_model=BranchOut)
def get_branch(
    branch_id: uuid.UUID,
    t: TenantContext = Depends(require_agency(P.AGENCY_READ)),
    db: Session = Depends(get_db),
) -> AgencyBranch:
    return service.get_branch(db, t, branch_id)


@branches_router.patch("/{branch_id}", response_model=BranchOut)
def update_branch(
    branch_id: uuid.UUID,
    body: BranchUpdateIn,
    request: Request,
    t: TenantContext = Depends(require_agency(P.AGENCY_BRANCHES_MANAGE)),
    db: Session = Depends(get_db),
) -> AgencyBranch:
    return service.update_branch(db, t, branch_id, body, _client(request))


# ---------------------------------------------------------------- /admin (agencies, audit)


@admin_agencies_router.get("/agencies", response_model=Page[AgencyOut])
def admin_list_agencies(
    agency_status: str | None = Query(
        default=None, alias="status", pattern="^(pending_verification|verified|rejected|suspended)$"
    ),
    q: str | None = Query(default=None, max_length=100),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_AGENCIES_READ)),
    db: Session = Depends(get_db),
) -> Page[AgencyOut]:
    stmt = select(Agency)
    if agency_status:
        stmt = stmt.where(Agency.status == agency_status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(
                Agency.name_fa.ilike(like),
                Agency.legal_name.ilike(like),
                Agency.slug.ilike(like),
                Agency.national_id.ilike(like),
            )
        )
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(Agency.created_at.desc()).offset(pg.offset).limit(pg.page_size)
    ).scalars()
    return Page(
        items=[AgencyOut.model_validate(a) for a in rows],
        total=total,
        page=pg.page,
        page_size=pg.page_size,
    )


@admin_agencies_router.get("/agencies/{agency_id}", response_model=AgencyOut)
def admin_get_agency(
    agency_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_AGENCIES_READ)),
    db: Session = Depends(get_db),
) -> Agency:
    agency = db.get(Agency, agency_id)
    if agency is None:
        raise NotFound("Agency not found")
    return agency


_ACTIONS = {
    "verify": "verified",
    "reject": "rejected",
    "suspend": "suspended",
    "reactivate": "verified",
}


@admin_agencies_router.post("/agencies/{agency_id}/{action}", response_model=AgencyOut)
def admin_agency_decision(
    agency_id: uuid.UUID,
    action: str,
    body: AgencyDecisionIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_AGENCIES_VERIFY)),
    db: Session = Depends(get_db),
) -> Agency:
    target = _ACTIONS.get(action)
    if target is None:
        raise NotFound("Unknown action")
    if action == "reactivate":
        current = db.get(Agency, agency_id)
        if current is not None and current.status != "suspended":
            raise InvalidState("Only a suspended agency can be reactivated")
    return service.transition_agency(db, p, agency_id, target, body.reason, _client(request))


@admin_agencies_router.get("/audit-logs", response_model=Page[AuditLogOut])
def admin_audit_logs(
    action: str | None = Query(default=None, max_length=100),
    agency_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_AUDIT_READ)),
    db: Session = Depends(get_db),
) -> Page[AuditLogOut]:
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if agency_id:
        stmt = stmt.where(AuditLog.agency_id == agency_id)
    if actor_user_id:
        stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(AuditLog.created_at.desc()).offset(pg.offset).limit(pg.page_size)
    ).scalars()
    return Page(
        items=[AuditLogOut.model_validate(r) for r in rows],
        total=total,
        page=pg.page,
        page_size=pg.page_size,
    )
