"""Agency tenancy: registration, profile, branches, membership with escalation guards,
and the platform verification workflow."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.auth import Principal, TenantContext, role_permissions
from app.core.db import DbContext, apply_context
from app.core.errors import Conflict, Forbidden, InvalidState, NotFound
from app.modules.agencies.models import Agency, AgencyBranch, AgencyUser
from app.modules.agencies.schemas import (
    LEGAL_FIELDS,
    AgencyCreateIn,
    AgencyUpdateIn,
    BranchIn,
    BranchUpdateIn,
    MemberAddIn,
    MemberOut,
    MemberUpdateIn,
)
from app.modules.identity.models import Role, User
from app.modules.identity.rbac import AGENCY_OWNER_ROLE
from app.modules.identity.service import ClientInfo
from app.modules.subscriptions import service as subscriptions

# Allowed verification transitions (platform-operated).
AGENCY_TRANSITIONS: dict[str, set[str]] = {
    "pending_verification": {"verified", "rejected"},
    "rejected": {"pending_verification"},
    "verified": {"suspended"},
    "suspended": {"verified"},
}


def _agency_role(db: Session, code: str) -> Role:
    role = db.execute(
        select(Role).where(Role.code == code, Role.scope == "agency")
    ).scalar_one_or_none()
    if role is None:
        raise NotFound("Role not found", code="role_not_found")
    return role


def register_agency(
    db: Session, principal: Principal, body: AgencyCreateIn, client: ClientInfo
) -> Agency:
    if db.execute(select(Agency.id).where(Agency.slug == body.slug)).first():
        raise Conflict("Slug already taken", code="slug_taken")
    agency_id = uuid.uuid4()
    # The new agency becomes the tenant context for this transaction so RLS allows the
    # owner membership + headquarters branch to be inserted.
    apply_context(db, DbContext(user_id=principal.user_id, agency_id=agency_id))
    agency = Agency(id=agency_id, created_by=principal.user_id, **body.model_dump())
    db.add(agency)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict(
            "An agency with this slug or national ID already exists", code="agency_exists"
        ) from exc
    hq = AgencyBranch(
        agency_id=agency_id,
        code="HQ",
        name="دفتر مرکزی",
        is_headquarters=True,
        province_code=body.province_code,
        city=body.city,
        address=body.address,
        phone=body.phone,
    )
    db.add(hq)
    db.flush()
    db.add(
        AgencyUser(
            agency_id=agency_id,
            user_id=principal.user_id,
            role_id=_agency_role(db, AGENCY_OWNER_ROLE).id,
            branch_id=hq.id,
        )
    )
    audit.record(
        db,
        "agency.registered",
        actor_user_id=principal.user_id,
        agency_id=agency_id,
        target_type="agency",
        target_id=agency_id,
        request_id=client.request_id,
        ip=client.ip,
    )
    db.flush()
    return agency


def list_memberships(db: Session, principal: Principal) -> list[tuple[AgencyUser, Agency, str]]:
    # RLS context is user-only: agency_users policy exposes the caller's own memberships.
    rows = db.execute(
        select(AgencyUser, Role.code)
        .join(Role, Role.id == AgencyUser.role_id)
        .where(AgencyUser.user_id == principal.user_id, AgencyUser.status == "active")
    ).all()
    out = []
    for m, role_code in rows:
        apply_context(db, DbContext(user_id=principal.user_id, agency_id=m.agency_id))
        agency = db.get(Agency, m.agency_id)
        if agency is not None:
            out.append((m, agency, role_code))
    apply_context(db, DbContext(user_id=principal.user_id))
    return out


def update_agency(
    db: Session, t: TenantContext, body: AgencyUpdateIn, client: ClientInfo
) -> Agency:
    data = body.model_dump(exclude_unset=True)
    legal_changes = LEGAL_FIELDS & data.keys()
    if legal_changes and t.agency.status == "verified":
        raise Forbidden(
            "Legal information of a verified agency can only be changed by platform support",
            code="legal_info_locked",
        )
    for k, v in data.items():
        setattr(t.agency, k, v)
    audit.record(
        db,
        "agency.updated",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="agency",
        target_id=t.agency_id,
        data={"fields": sorted(data)},
        request_id=client.request_id,
        ip=client.ip,
    )
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict("National ID already registered", code="agency_exists") from exc
    return t.agency


# ---------------------------------------------------------------- branches


def create_branch(
    db: Session, t: TenantContext, body: BranchIn, client: ClientInfo
) -> AgencyBranch:
    subscriptions.check_limit(
        db,
        "branches",
        lambda: subscriptions.count_agency_branches(db, t.agency_id),
        agency_id=t.agency_id,
    )
    branch = AgencyBranch(agency_id=t.agency_id, **body.model_dump())
    db.add(branch)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict("Branch code already exists", code="branch_exists") from exc
    audit.record(
        db,
        "branch.created",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="branch",
        target_id=branch.id,
        request_id=client.request_id,
        ip=client.ip,
    )
    return branch


def get_branch(db: Session, t: TenantContext, branch_id: uuid.UUID) -> AgencyBranch:
    branch = db.execute(
        select(AgencyBranch).where(
            AgencyBranch.id == branch_id, AgencyBranch.agency_id == t.agency_id
        )
    ).scalar_one_or_none()
    if branch is None:
        raise NotFound("Branch not found")
    return branch


def update_branch(
    db: Session, t: TenantContext, branch_id: uuid.UUID, body: BranchUpdateIn, client: ClientInfo
) -> AgencyBranch:
    branch = get_branch(db, t, branch_id)
    data = body.model_dump(exclude_unset=True)
    if data.get("is_active") is False and branch.is_headquarters:
        raise InvalidState("The headquarters branch cannot be deactivated")
    for k, v in data.items():
        setattr(branch, k, v)
    audit.record(
        db,
        "branch.updated",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="branch",
        target_id=branch.id,
        data={"fields": sorted(data)},
        request_id=client.request_id,
        ip=client.ip,
    )
    return branch


# ---------------------------------------------------------------- members


def _member_out(m: AgencyUser, user: User, role_code: str) -> MemberOut:
    return MemberOut(
        id=m.id,
        user_id=m.user_id,
        mobile=user.mobile,
        full_name=user.full_name,
        role_code=role_code,
        branch_id=m.branch_id,
        status=m.status,
        title=m.title,
        created_at=m.created_at,
    )


def list_members(db: Session, t: TenantContext) -> list[MemberOut]:
    rows = db.execute(
        select(AgencyUser, User, Role.code)
        .join(User, User.id == AgencyUser.user_id)
        .join(Role, Role.id == AgencyUser.role_id)
        .where(AgencyUser.agency_id == t.agency_id)
        .order_by(AgencyUser.created_at)
    ).all()
    return [_member_out(m, u, rc) for m, u, rc in rows]


def _guard_role_assignment(db: Session, t: TenantContext, role: Role) -> None:
    """Privilege-escalation guard: you can only grant a role whose permissions you hold,
    and only owners can grant the owner role."""
    if role.code == AGENCY_OWNER_ROLE and t.role_code != AGENCY_OWNER_ROLE:
        raise Forbidden("Only an owner can assign the owner role", code="privilege_escalation")
    granted = role_permissions(db, [role.id])
    if not granted <= t.permissions:
        raise Forbidden(
            "Cannot grant permissions you do not hold",
            code="privilege_escalation",
            details={"missing": sorted(granted - t.permissions)},
        )


def add_member(db: Session, t: TenantContext, body: MemberAddIn, client: ClientInfo) -> MemberOut:
    role = _agency_role(db, body.role_code)
    _guard_role_assignment(db, t, role)
    if body.branch_id:
        get_branch(db, t, body.branch_id)
    user = db.execute(select(User).where(User.mobile == body.mobile)).scalar_one_or_none()
    if user is None:
        # Placeholder account; the person proves ownership of the mobile on first OTP login.
        user = User(id=uuid.uuid4(), mobile=body.mobile)
        db.add(user)
        db.flush()
    existing = db.execute(
        select(AgencyUser).where(AgencyUser.agency_id == t.agency_id, AgencyUser.user_id == user.id)
    ).scalar_one_or_none()
    if existing is not None and existing.status != "removed":
        raise Conflict("User is already a member", code="already_member")
    subscriptions.check_limit(
        db,
        "members",
        lambda: subscriptions.count_agency_members(db, t.agency_id),
        agency_id=t.agency_id,
    )
    if existing is not None:
        existing.status, existing.role_id, existing.branch_id = "active", role.id, body.branch_id
        member = existing
    else:
        member = AgencyUser(
            agency_id=t.agency_id,
            user_id=user.id,
            role_id=role.id,
            branch_id=body.branch_id,
            title=body.title,
            invited_by=t.principal.user_id,
        )
        db.add(member)
    db.flush()
    audit.record(
        db,
        "member.added",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="agency_user",
        target_id=member.id,
        data={"role": role.code, "user_id": str(user.id)},
        request_id=client.request_id,
        ip=client.ip,
    )
    return _member_out(member, user, role.code)


def _active_owner_count(db: Session, agency_id: uuid.UUID) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(AgencyUser)
            .join(Role, Role.id == AgencyUser.role_id)
            .where(
                AgencyUser.agency_id == agency_id,
                AgencyUser.status == "active",
                Role.code == AGENCY_OWNER_ROLE,
            )
        ).scalar_one()
    )


def update_member(
    db: Session, t: TenantContext, member_id: uuid.UUID, body: MemberUpdateIn, client: ClientInfo
) -> MemberOut:
    row = db.execute(
        select(AgencyUser, User, Role.code)
        .join(User, User.id == AgencyUser.user_id)
        .join(Role, Role.id == AgencyUser.role_id)
        .where(AgencyUser.id == member_id, AgencyUser.agency_id == t.agency_id)
        .with_for_update(of=AgencyUser)
    ).first()
    if row is None:
        raise NotFound("Member not found")
    member, user, current_role = row
    if member.user_id == t.principal.user_id:
        raise Forbidden("You cannot change your own membership", code="self_action")
    if current_role == AGENCY_OWNER_ROLE and t.role_code != AGENCY_OWNER_ROLE:
        raise Forbidden("Only an owner can modify another owner", code="privilege_escalation")
    data = body.model_dump(exclude_unset=True)
    new_role_code = current_role
    if data.get("role_code"):
        role = _agency_role(db, data["role_code"])
        _guard_role_assignment(db, t, role)
        member.role_id = role.id
        new_role_code = role.code
    if "branch_id" in data:
        if data["branch_id"]:
            get_branch(db, t, data["branch_id"])
        member.branch_id = data["branch_id"]
    if data.get("status"):
        member.status = data["status"]
    if "title" in data:
        member.title = data["title"]
    db.flush()
    if current_role == AGENCY_OWNER_ROLE and _active_owner_count(db, t.agency_id) == 0:
        raise InvalidState("An agency must keep at least one active owner", code="last_owner")
    audit.record(
        db,
        "member.updated",
        actor_user_id=t.principal.user_id,
        agency_id=t.agency_id,
        target_type="agency_user",
        target_id=member.id,
        data={"fields": sorted(data), "from_role": current_role, "to_role": new_role_code},
        request_id=client.request_id,
        ip=client.ip,
    )
    return _member_out(member, user, new_role_code)


# ---------------------------------------------------------------- platform verification


def transition_agency(
    db: Session,
    actor: Principal,
    agency_id: uuid.UUID,
    target: str,
    reason: str,
    client: ClientInfo,
) -> Agency:
    agency = db.execute(
        select(Agency).where(Agency.id == agency_id).with_for_update()
    ).scalar_one_or_none()
    if agency is None:
        raise NotFound("Agency not found")
    if target not in AGENCY_TRANSITIONS.get(agency.status, set()):
        raise InvalidState(
            f"Cannot move agency from {agency.status} to {target}",
            details={"from": agency.status, "to": target},
        )
    previous = agency.status
    agency.status = target
    agency.status_reason = reason
    if target == "verified" and agency.verified_at is None:
        agency.verified_at = datetime.now(UTC)
        agency.verified_by = actor.user_id
    audit.record(
        db,
        f"admin.agency.{target}",
        actor_user_id=actor.user_id,
        agency_id=agency.id,
        category="security",
        target_type="agency",
        target_id=agency.id,
        data={"from": previous, "to": target},
        reason=reason,
        request_id=client.request_id,
        ip=client.ip,
    )
    return agency
