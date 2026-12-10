"""Authentication + authorization dependencies.

Tenant context is resolved here and ONLY here: the optional ``X-Agency-ID`` header merely
*selects* one of the caller's memberships; it is verified against ``agency_users`` (active
membership, agency not suspended/rejected) before being placed in the RLS context.
"""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import DbContext, apply_context, get_db
from app.core.errors import Forbidden, Unauthorized
from app.core.security import decode_access_token
from app.modules.agencies.models import Agency, AgencyUser
from app.modules.identity.models import (
    Permission,
    Role,
    RolePermission,
    User,
    UserPlatformRole,
    UserSession,
)
from app.modules.suppliers.models import Supplier, SupplierUser

_bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    user: User
    session: UserSession
    platform_roles: set[str] = field(default_factory=set)
    platform_permissions: set[str] = field(default_factory=set)

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id

    @property
    def is_platform_staff(self) -> bool:
        return bool(self.platform_roles)


@dataclass
class TenantContext:
    principal: Principal
    agency: Agency
    membership: AgencyUser
    role_code: str
    permissions: set[str]

    @property
    def agency_id(self) -> uuid.UUID:
        return self.agency.id


def role_permissions(db: Session, role_ids: list[uuid.UUID]) -> set[str]:
    if not role_ids:
        return set()
    rows = db.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id.in_(role_ids))
    ).scalars()
    return set(rows)


def get_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise Unauthorized("Authentication required")
    claims = decode_access_token(creds.credentials)
    try:
        user_id = uuid.UUID(claims["sub"])
        session_id = uuid.UUID(claims["sid"])
    except (ValueError, KeyError) as exc:
        raise Unauthorized("Invalid token", code="invalid_token") from exc

    session = db.get(UserSession, session_id)
    now = datetime.now(UTC)
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.expires_at <= now
    ):
        raise Unauthorized("Session is no longer valid", code="session_revoked")
    user = db.get(User, user_id)
    if user is None or user.status != "active":
        raise Unauthorized("Account is not active", code="account_inactive")

    apply_context(db, DbContext(user_id=user.id))
    roles = db.execute(
        select(Role.id, Role.code)
        .join(UserPlatformRole, UserPlatformRole.role_id == Role.id)
        .where(UserPlatformRole.user_id == user.id, Role.scope == "platform")
    ).all()
    principal = Principal(
        user=user,
        session=session,
        platform_roles={r.code for r in roles},
        platform_permissions=role_permissions(db, [r.id for r in roles]),
    )
    request.state.principal = principal
    return principal


def require_platform(permission: str) -> Callable[..., Principal]:
    """Platform-operator access. Requires the permission AND an MFA-verified session."""

    def dep(
        principal: Principal = Depends(get_principal), db: Session = Depends(get_db)
    ) -> Principal:
        if permission not in principal.platform_permissions:
            raise Forbidden("Missing permission", details={"permission": permission})
        if not (principal.user.mfa_enabled and principal.session.mfa_verified):
            raise Forbidden(
                "Multi-factor authentication is required for this action", code="mfa_required"
            )
        apply_context(db, DbContext(user_id=principal.user_id, is_platform=True))
        return principal

    return dep


def get_tenant(
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    x_agency_id: str | None = Header(default=None, alias="X-Agency-ID"),
) -> TenantContext:
    # RLS context currently = user only, so this query can only see the caller's memberships.
    q = (
        select(AgencyUser, Role.code)
        .join(Role, Role.id == AgencyUser.role_id)
        .where(AgencyUser.user_id == principal.user_id, AgencyUser.status == "active")
    )
    if x_agency_id:
        try:
            requested = uuid.UUID(x_agency_id)
        except ValueError as exc:
            raise Forbidden("Not a member of this agency", code="not_a_member") from exc
        q = q.where(AgencyUser.agency_id == requested)
    rows = db.execute(q).all()
    if not rows:
        raise Forbidden("Not a member of this agency", code="not_a_member")
    if len(rows) > 1:
        raise Forbidden("Select an agency with the X-Agency-ID header", code="agency_required")
    membership, role_code = rows[0]

    apply_context(db, DbContext(user_id=principal.user_id, agency_id=membership.agency_id))
    agency = db.get(Agency, membership.agency_id)
    if agency is None:
        raise Forbidden("Not a member of this agency", code="not_a_member")
    if agency.status == "suspended":
        raise Forbidden(
            "Agency is not active", code="agency_inactive", details={"status": agency.status}
        )
    return TenantContext(
        principal=principal,
        agency=agency,
        membership=membership,
        role_code=role_code,
        permissions=role_permissions(db, [membership.role_id]),
    )


def require_agency(permission: str) -> Callable[..., TenantContext]:
    def dep(tenant: TenantContext = Depends(get_tenant)) -> TenantContext:
        if permission not in tenant.permissions:
            raise Forbidden("Missing permission", details={"permission": permission})
        return tenant

    return dep


@dataclass
class SupplierContext:
    principal: Principal
    supplier: Supplier
    membership: SupplierUser
    role_code: str
    permissions: set[str]

    @property
    def supplier_id(self) -> uuid.UUID:
        return self.supplier.id


def get_supplier_context(
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
    x_supplier_id: str | None = Header(default=None, alias="X-Supplier-ID"),
) -> SupplierContext:
    """Same model as agencies: header only selects; membership is verified server-side."""
    q = (
        select(SupplierUser, Role.code)
        .join(Role, Role.id == SupplierUser.role_id)
        .where(SupplierUser.user_id == principal.user_id, SupplierUser.status == "active")
    )
    if x_supplier_id:
        try:
            q = q.where(SupplierUser.supplier_id == uuid.UUID(x_supplier_id))
        except ValueError as exc:
            raise Forbidden("Not a member of this supplier", code="not_a_member") from exc
    rows = db.execute(q).all()
    if not rows:
        raise Forbidden("Not a member of this supplier", code="not_a_member")
    if len(rows) > 1:
        raise Forbidden("Select a supplier with the X-Supplier-ID header", code="supplier_required")
    membership, role_code = rows[0]
    apply_context(db, DbContext(user_id=principal.user_id, supplier_id=membership.supplier_id))
    supplier = db.get(Supplier, membership.supplier_id)
    if supplier is None:
        raise Forbidden("Not a member of this supplier", code="not_a_member")
    if supplier.status == "suspended":
        raise Forbidden("Supplier is suspended", code="supplier_inactive")
    return SupplierContext(
        principal, supplier, membership, role_code, role_permissions(db, [membership.role_id])
    )


def require_supplier(permission: str, *, verified: bool = False) -> Callable[..., SupplierContext]:
    def dep(ctx: SupplierContext = Depends(get_supplier_context)) -> SupplierContext:
        if permission not in ctx.permissions:
            raise Forbidden("Missing permission", details={"permission": permission})
        if verified and ctx.supplier.status != "verified":
            raise Forbidden("Supplier must be verified first", code="supplier_not_verified")
        return ctx

    return dep


def optional_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Principal | None:
    """For public endpoints that show more to signed-in users. Invalid tokens are ignored."""
    if creds is None:
        return None
    try:
        return get_principal(request, creds, db)
    except Unauthorized:
        return None


def require_verified_agency(permission: str) -> Callable[..., TenantContext]:
    """For marketplace/booking/finance operations: the agency must be verified."""

    def dep(tenant: TenantContext = Depends(require_agency(permission))) -> TenantContext:
        if tenant.agency.status != "verified":
            raise Forbidden("Agency must be verified first", code="agency_not_verified")
        return tenant

    return dep


def client_ip(request: Request) -> str | None:
    """Peer address as a valid IP or None (uvicorn --proxy-headers resolves X-Forwarded-For
    from trusted proxies only)."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None
