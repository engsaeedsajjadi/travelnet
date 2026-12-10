"""Supplier tenancy: registration, profile, members, capabilities, contracts, API connections
and the platform verification workflow. Mirrors the agency module's guarantees."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import audit
from app.core.auth import Principal, SupplierContext, role_permissions
from app.core.crypto import decrypt_json, encrypt_json
from app.core.db import DbContext, apply_context
from app.core.errors import AppError, Conflict, Forbidden, InvalidState, NotFound
from app.integrations.travel.base import (
    CircuitBreaker,
    ConnectionConfig,
    Operation,
    ProviderError,
    call_provider,
    get_provider_class,
)
from app.modules.agencies.models import AgencyUser
from app.modules.identity.models import Role, User
from app.modules.identity.rbac import AGENCY_OWNER_ROLE, SUPPLIER_OWNER_ROLE
from app.modules.identity.service import ClientInfo
from app.modules.subscriptions import service as subscriptions
from app.modules.suppliers.models import (
    ProviderConnection,
    Supplier,
    SupplierCapability,
    SupplierContract,
    SupplierUser,
)
from app.modules.suppliers.schemas import (
    SUPPLIER_LEGAL_FIELDS,
    CapabilityIn,
    ConnectionIn,
    ConnectionOut,
    ConnectionUpdateIn,
    ContractIn,
    SupplierCreateIn,
    SupplierMemberAddIn,
    SupplierMemberOut,
    SupplierMemberUpdateIn,
    SupplierUpdateIn,
)

SUPPLIER_TRANSITIONS: dict[str, set[str]] = {
    "pending_verification": {"verified", "rejected"},
    "rejected": {"pending_verification"},
    "verified": {"suspended"},
    "suspended": {"verified"},
}
CONTRACT_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"active", "terminated"},
    "active": {"terminated", "expired"},
}


def _audit(
    db: Session,
    action: str,
    actor: uuid.UUID,
    supplier_id: uuid.UUID,
    client: ClientInfo,
    *,
    target_type: str = "supplier",
    target_id: uuid.UUID | None = None,
    data: dict[str, Any] | None = None,
    reason: str | None = None,
    category: str = "business",
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        target_type=target_type,
        target_id=target_id or supplier_id,
        data={"supplier_id": str(supplier_id), **(data or {})},
        reason=reason,
        category=category,
        request_id=client.request_id,
        ip=client.ip,
    )


def _supplier_role(db: Session, code: str) -> Role:
    role = db.execute(
        select(Role).where(Role.code == code, Role.scope == "supplier")
    ).scalar_one_or_none()
    if role is None:
        raise NotFound("Role not found", code="role_not_found")
    return role


# ---------------------------------------------------------------- registration / profile


def register_supplier(
    db: Session, principal: Principal, body: SupplierCreateIn, client: ClientInfo
) -> Supplier:
    if body.agency_id is not None:
        # Only an active owner of that agency may register it as a supplier.
        apply_context(db, DbContext(user_id=principal.user_id))
        owner = db.execute(
            select(AgencyUser.id)
            .join(Role, Role.id == AgencyUser.role_id)
            .where(
                AgencyUser.agency_id == body.agency_id,
                AgencyUser.user_id == principal.user_id,
                AgencyUser.status == "active",
                Role.code == AGENCY_OWNER_ROLE,
            )
        ).first()
        if owner is None:
            raise Forbidden(
                "Only the agency owner can register it as a supplier", code="not_agency_owner"
            )
    supplier_id = uuid.uuid4()
    apply_context(db, DbContext(user_id=principal.user_id, supplier_id=supplier_id))
    data = body.model_dump(exclude={"capabilities"})
    supplier = Supplier(id=supplier_id, created_by=principal.user_id, **data)
    db.add(supplier)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict(
            "A supplier with this slug, national ID or agency already exists",
            code="supplier_exists",
        ) from exc
    for cap in body.capabilities:
        db.add(SupplierCapability(supplier_id=supplier_id, **cap.model_dump()))
    db.add(
        SupplierUser(
            supplier_id=supplier_id,
            user_id=principal.user_id,
            role_id=_supplier_role(db, SUPPLIER_OWNER_ROLE).id,
        )
    )
    db.flush()
    _audit(
        db, "supplier.registered", principal.user_id, supplier_id, client, data={"kind": body.kind}
    )
    return supplier


def list_memberships(db: Session, principal: Principal) -> list[tuple[Supplier, str]]:
    rows = db.execute(
        select(SupplierUser, Role.code)
        .join(Role, Role.id == SupplierUser.role_id)
        .where(SupplierUser.user_id == principal.user_id, SupplierUser.status == "active")
    ).all()
    out = []
    for m, role_code in rows:
        apply_context(db, DbContext(user_id=principal.user_id, supplier_id=m.supplier_id))
        s = db.get(Supplier, m.supplier_id)
        if s is not None:
            out.append((s, role_code))
    apply_context(db, DbContext(user_id=principal.user_id))
    return out


def update_supplier(
    db: Session, ctx: SupplierContext, body: SupplierUpdateIn, client: ClientInfo
) -> Supplier:
    data = body.model_dump(exclude_unset=True)
    if SUPPLIER_LEGAL_FIELDS & data.keys() and ctx.supplier.status == "verified":
        raise Forbidden(
            "Legal information of a verified supplier can only be changed by platform support",
            code="legal_info_locked",
        )
    for k, v in data.items():
        setattr(ctx.supplier, k, v)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict("National ID already registered", code="supplier_exists") from exc
    _audit(
        db,
        "supplier.updated",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        data={"fields": sorted(data)},
    )
    return ctx.supplier


def resubmit(db: Session, ctx: SupplierContext, client: ClientInfo) -> Supplier:
    if ctx.supplier.status != "rejected":
        raise InvalidState("Only a rejected supplier can be resubmitted")
    ctx.supplier.status = "pending_verification"
    _audit(db, "supplier.resubmitted", ctx.principal.user_id, ctx.supplier_id, client)
    return ctx.supplier


def list_capabilities(db: Session, supplier_id: uuid.UUID) -> list[SupplierCapability]:
    return list(
        db.execute(
            select(SupplierCapability)
            .where(SupplierCapability.supplier_id == supplier_id)
            .order_by(SupplierCapability.service_type)
        ).scalars()
    )


def set_capabilities(
    db: Session, ctx: SupplierContext, caps: list[CapabilityIn], client: ClientInfo
) -> list[SupplierCapability]:
    types = [c.service_type for c in caps]
    if len(types) != len(set(types)):
        raise AppError("Duplicate service_type", code="validation_error", status_code=422)
    db.execute(delete(SupplierCapability).where(SupplierCapability.supplier_id == ctx.supplier_id))
    for c in caps:
        db.add(SupplierCapability(supplier_id=ctx.supplier_id, **c.model_dump()))
    db.flush()
    _audit(
        db,
        "supplier.capabilities.set",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        data={"services": sorted(types)},
    )
    return list_capabilities(db, ctx.supplier_id)


def capability_for(
    db: Session, supplier_id: uuid.UUID, service_type: str
) -> SupplierCapability | None:
    return db.execute(
        select(SupplierCapability).where(
            SupplierCapability.supplier_id == supplier_id,
            SupplierCapability.service_type == service_type,
        )
    ).scalar_one_or_none()


# ---------------------------------------------------------------- members


def _member_out(m: SupplierUser, u: User, role_code: str) -> SupplierMemberOut:
    return SupplierMemberOut(
        id=m.id,
        user_id=m.user_id,
        mobile=u.mobile,
        full_name=u.full_name,
        role_code=role_code,
        status=m.status,
        created_at=m.created_at,
    )


def list_members(db: Session, ctx: SupplierContext) -> list[SupplierMemberOut]:
    rows = db.execute(
        select(SupplierUser, User, Role.code)
        .join(User, User.id == SupplierUser.user_id)
        .join(Role, Role.id == SupplierUser.role_id)
        .where(SupplierUser.supplier_id == ctx.supplier_id)
        .order_by(SupplierUser.created_at)
    ).all()
    return [_member_out(m, u, rc) for m, u, rc in rows]


def _guard_role(db: Session, ctx: SupplierContext, role: Role) -> None:
    if role.code == SUPPLIER_OWNER_ROLE and ctx.role_code != SUPPLIER_OWNER_ROLE:
        raise Forbidden("Only an owner can assign the owner role", code="privilege_escalation")
    granted = role_permissions(db, [role.id])
    if not granted <= ctx.permissions:
        raise Forbidden(
            "Cannot grant permissions you do not hold",
            code="privilege_escalation",
            details={"missing": sorted(granted - ctx.permissions)},
        )


def add_member(
    db: Session, ctx: SupplierContext, body: SupplierMemberAddIn, client: ClientInfo
) -> SupplierMemberOut:
    role = _supplier_role(db, body.role_code)
    _guard_role(db, ctx, role)
    user = db.execute(select(User).where(User.mobile == body.mobile)).scalar_one_or_none()
    if user is None:
        user = User(id=uuid.uuid4(), mobile=body.mobile)
        db.add(user)
        db.flush()
    existing = db.execute(
        select(SupplierUser).where(
            SupplierUser.supplier_id == ctx.supplier_id, SupplierUser.user_id == user.id
        )
    ).scalar_one_or_none()
    if existing is not None and existing.status != "removed":
        raise Conflict("User is already a member", code="already_member")
    subscriptions.check_limit(
        db,
        "members",
        lambda: subscriptions.count_supplier_members(db, ctx.supplier_id),
        supplier_id=ctx.supplier_id,
    )
    if existing is not None:
        existing.status, existing.role_id = "active", role.id
        member = existing
    else:
        member = SupplierUser(supplier_id=ctx.supplier_id, user_id=user.id, role_id=role.id)
        db.add(member)
    db.flush()
    _audit(
        db,
        "supplier.member.added",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        target_type="supplier_user",
        target_id=member.id,
        data={"role": role.code, "user_id": str(user.id)},
    )
    return _member_out(member, user, role.code)


def update_member(
    db: Session,
    ctx: SupplierContext,
    member_id: uuid.UUID,
    body: SupplierMemberUpdateIn,
    client: ClientInfo,
) -> SupplierMemberOut:
    row = db.execute(
        select(SupplierUser, User, Role.code)
        .join(User, User.id == SupplierUser.user_id)
        .join(Role, Role.id == SupplierUser.role_id)
        .where(SupplierUser.id == member_id, SupplierUser.supplier_id == ctx.supplier_id)
        .with_for_update(of=SupplierUser)
    ).first()
    if row is None:
        raise NotFound("Member not found")
    member, user, current = row
    if member.user_id == ctx.principal.user_id:
        raise Forbidden("You cannot change your own membership", code="self_action")
    if current == SUPPLIER_OWNER_ROLE and ctx.role_code != SUPPLIER_OWNER_ROLE:
        raise Forbidden("Only an owner can modify another owner", code="privilege_escalation")
    new_role = current
    if body.role_code:
        role = _supplier_role(db, body.role_code)
        _guard_role(db, ctx, role)
        member.role_id, new_role = role.id, role.code
    if body.status:
        member.status = body.status
    db.flush()
    owners = db.execute(
        select(func.count())
        .select_from(SupplierUser)
        .join(Role, Role.id == SupplierUser.role_id)
        .where(
            SupplierUser.supplier_id == ctx.supplier_id,
            SupplierUser.status == "active",
            Role.code == SUPPLIER_OWNER_ROLE,
        )
    ).scalar_one()
    if owners == 0:
        raise InvalidState("A supplier must keep at least one active owner", code="last_owner")
    _audit(
        db,
        "supplier.member.updated",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        target_type="supplier_user",
        target_id=member.id,
        data={"from_role": current, "to_role": new_role, "status": member.status},
    )
    return _member_out(member, user, new_role)


# ---------------------------------------------------------------- platform verification


def transition_supplier(
    db: Session,
    actor: Principal,
    supplier_id: uuid.UUID,
    target: str,
    reason: str,
    client: ClientInfo,
) -> Supplier:
    s = db.execute(
        select(Supplier).where(Supplier.id == supplier_id).with_for_update()
    ).scalar_one_or_none()
    if s is None:
        raise NotFound("Supplier not found")
    if target not in SUPPLIER_TRANSITIONS.get(s.status, set()):
        raise InvalidState(
            f"Cannot move supplier from {s.status} to {target}",
            details={"from": s.status, "to": target},
        )
    previous, s.status, s.status_reason = s.status, target, reason
    if target == "verified" and s.verified_at is None:
        s.verified_at, s.verified_by = datetime.now(UTC), actor.user_id
    _audit(
        db,
        f"admin.supplier.{target}",
        actor.user_id,
        s.id,
        client,
        category="security",
        data={"from": previous, "to": target},
        reason=reason,
    )
    return s


# ---------------------------------------------------------------- contracts (platform-managed)


def create_contract(
    db: Session, actor: Principal, supplier_id: uuid.UUID, body: ContractIn, client: ClientInfo
) -> SupplierContract:
    if db.get(Supplier, supplier_id) is None:
        raise NotFound("Supplier not found")
    c = SupplierContract(supplier_id=supplier_id, created_by=actor.user_id, **body.model_dump())
    db.add(c)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict("Contract reference already exists", code="contract_exists") from exc
    _audit(
        db,
        "admin.contract.created",
        actor.user_id,
        supplier_id,
        client,
        target_type="supplier_contract",
        target_id=c.id,
        data={"commission_bps": body.commission_bps},
    )
    return c


def transition_contract(
    db: Session,
    actor: Principal,
    contract_id: uuid.UUID,
    target: str,
    reason: str,
    client: ClientInfo,
) -> SupplierContract:
    c = db.execute(
        select(SupplierContract).where(SupplierContract.id == contract_id).with_for_update()
    ).scalar_one_or_none()
    if c is None:
        raise NotFound("Contract not found")
    if target not in CONTRACT_TRANSITIONS.get(c.status, set()):
        raise InvalidState(f"Cannot move contract from {c.status} to {target}")
    if target == "active":
        clash = db.execute(
            select(SupplierContract.id).where(
                SupplierContract.supplier_id == c.supplier_id,
                SupplierContract.status == "active",
                SupplierContract.id != c.id,
            )
        ).first()
        if clash:
            raise InvalidState(
                "Supplier already has an active contract; terminate it first",
                code="active_contract_exists",
            )
        c.signed_at = c.signed_at or datetime.now(UTC)
    previous, c.status = c.status, target
    _audit(
        db,
        f"admin.contract.{target}",
        actor.user_id,
        c.supplier_id,
        client,
        target_type="supplier_contract",
        target_id=c.id,
        category="security",
        data={"from": previous, "to": target},
        reason=reason,
    )
    return c


# ---------------------------------------------------------------- provider connections


def _aad(conn_id: uuid.UUID, supplier_id: uuid.UUID) -> str:
    # Binds ciphertext to its row: copying it to another supplier's connection fails to decrypt.
    return f"provider_connection:{conn_id}:{supplier_id}"


def connection_out(c: ProviderConnection) -> ConnectionOut:
    keys: list[str] = []
    if c.encrypted_credentials:
        try:
            keys = sorted(decrypt_json(c.encrypted_credentials, aad=_aad(c.id, c.supplier_id)))
        except Exception:
            keys = []
    return ConnectionOut(
        id=c.id,
        provider_code=c.provider_code,
        base_url=c.base_url,
        credential_keys=keys,
        settings=c.settings,
        is_sandbox=c.is_sandbox,
        enabled=c.enabled,
        status=c.status,
        last_health_at=c.last_health_at,
        last_error=c.last_error,
        created_at=c.created_at,
    )


def _adapter_cls(code: str) -> Any:
    try:
        return get_provider_class(code)
    except ProviderError as exc:
        raise NotFound(str(exc), code="unknown_provider") from exc


def get_connection(db: Session, ctx: SupplierContext, conn_id: uuid.UUID) -> ProviderConnection:
    c = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.id == conn_id, ProviderConnection.supplier_id == ctx.supplier_id
        )
    ).scalar_one_or_none()
    if c is None:
        raise NotFound("Connection not found")
    return c


def create_connection(
    db: Session, ctx: SupplierContext, body: ConnectionIn, client: ClientInfo
) -> ProviderConnection:
    cls = _adapter_cls(body.provider_code)
    if cls.is_sandbox and not body.is_sandbox:
        raise AppError(
            "A sandbox adapter can only be used for a sandbox connection",
            code="sandbox_mismatch",
            status_code=422,
        )
    conn_id = uuid.uuid4()
    c = ProviderConnection(
        id=conn_id,
        supplier_id=ctx.supplier_id,
        provider_code=body.provider_code,
        base_url=body.base_url,
        settings=body.settings,
        is_sandbox=body.is_sandbox,
        enabled=False,
        encrypted_credentials=encrypt_json(body.credentials, aad=_aad(conn_id, ctx.supplier_id))
        if body.credentials
        else None,
    )
    db.add(c)
    try:
        db.flush()
    except IntegrityError as exc:
        raise Conflict(
            "A connection for this provider already exists", code="connection_exists"
        ) from exc
    _audit(
        db,
        "supplier.connection.created",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        target_type="provider_connection",
        target_id=c.id,
        category="security",
        data={
            "provider": body.provider_code,
            "sandbox": body.is_sandbox,
            "credential_keys": sorted(body.credentials),
        },
    )
    return c


def update_connection(
    db: Session,
    ctx: SupplierContext,
    conn_id: uuid.UUID,
    body: ConnectionUpdateIn,
    client: ClientInfo,
) -> ProviderConnection:
    c = get_connection(db, ctx, conn_id)
    data = body.model_dump(exclude_unset=True)
    if "credentials" in data:
        creds = data.pop("credentials") or {}
        c.encrypted_credentials = (
            encrypt_json(creds, aad=_aad(c.id, c.supplier_id)) if creds else None
        )
        c.status = "unverified"
    if data.get("enabled") and c.status != "healthy":
        raise InvalidState(
            "Run a successful health check before enabling this connection",
            code="connection_unverified",
        )
    for k, v in data.items():
        setattr(c, k, v)
    _audit(
        db,
        "supplier.connection.updated",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        target_type="provider_connection",
        target_id=c.id,
        category="security",
        data={"fields": sorted(body.model_dump(exclude_unset=True))},
    )
    return c


def resolve_config(c: ProviderConnection) -> ConnectionConfig:
    creds = (
        decrypt_json(c.encrypted_credentials, aad=_aad(c.id, c.supplier_id))
        if c.encrypted_credentials
        else {}
    )
    return ConnectionConfig(
        connection_id=str(c.id),
        provider_code=c.provider_code,
        base_url=c.base_url,
        credentials=creds,
        is_sandbox=c.is_sandbox,
        settings=c.settings,
    )


def health_check(
    db: Session, ctx: SupplierContext, conn_id: uuid.UUID, client: ClientInfo
) -> ProviderConnection:
    c = get_connection(db, ctx, conn_id)
    cls = _adapter_cls(c.provider_code)
    ok, error = False, None
    try:
        adapter = cls(resolve_config(c))
        ok = call_provider(
            CircuitBreaker(f"provider:{c.id}"),
            Operation.HEALTH_CHECK,
            adapter.health_check,
            retries=0,
        )
    except ProviderError as exc:
        error = str(exc)[:500]
    c.status = "healthy" if ok else "failing"
    c.last_error = None if ok else (error or "Health check returned false")
    c.last_health_at = datetime.now(UTC)
    if not ok:
        c.enabled = False
    _audit(
        db,
        "supplier.connection.health_check",
        ctx.principal.user_id,
        ctx.supplier_id,
        client,
        target_type="provider_connection",
        target_id=c.id,
        data={"ok": ok},
    )
    return c
