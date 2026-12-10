from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.auth import Principal, client_ip, get_principal, require_platform
from app.core.db import get_db
from app.core.errors import Conflict, NotFound
from app.core.pagination import Page, PageParams, page_params
from app.integrations.sms.base import get_sms_provider
from app.modules.identity import service
from app.modules.identity.models import LoginEvent, User, UserSession
from app.modules.identity.rbac import P
from app.modules.identity.schemas import (
    GrantRoleIn,
    LoginEventOut,
    MfaSetupOut,
    OtpRequestIn,
    OtpRequestOut,
    OtpVerifyIn,
    PasswordLoginIn,
    PasswordSetIn,
    ReasonIn,
    RefreshIn,
    SessionOut,
    TokenPair,
    TotpIn,
    UserOut,
    UserUpdateIn,
)

auth_router = APIRouter(prefix="/auth", tags=["auth"])
users_router = APIRouter(prefix="/users", tags=["users"])
admin_users_router = APIRouter(prefix="/admin/users", tags=["admin"])


def _client(request: Request) -> service.ClientInfo:
    return service.ClientInfo(
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )


def _user_out(db: Session, user: User) -> UserOut:
    out = UserOut.model_validate(user)
    out.has_password = user.password_hash is not None
    out.platform_roles = service.platform_roles_of(db, user.id)
    return out


# ---------------------------------------------------------------- /auth


@auth_router.post(
    "/otp/request", response_model=OtpRequestOut, status_code=status.HTTP_202_ACCEPTED
)
def otp_request(
    body: OtpRequestIn, request: Request, db: Session = Depends(get_db)
) -> OtpRequestOut:
    ttl = service.request_otp(db, body.mobile, body.purpose, _client(request))
    return OtpRequestOut(expires_in=ttl, sms_provider_is_sandbox=get_sms_provider().is_sandbox)


@auth_router.post("/otp/verify", response_model=TokenPair)
def otp_verify(body: OtpVerifyIn, request: Request, db: Session = Depends(get_db)) -> TokenPair:
    return service.login_with_otp(db, body.mobile, body.code, body.full_name, _client(request))


@auth_router.post("/password/login", response_model=TokenPair)
def password_login(
    body: PasswordLoginIn, request: Request, db: Session = Depends(get_db)
) -> TokenPair:
    return service.login_with_password(db, body.mobile, body.password, _client(request))


@auth_router.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshIn, request: Request, db: Session = Depends(get_db)) -> TokenPair:
    return service.refresh(db, body.refresh_token, _client(request))


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> None:
    service.revoke_session(db, p.user_id, p.session.id, "logout", _client(request))


@auth_router.get("/sessions", response_model=list[SessionOut])
def list_sessions(
    p: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> list[SessionOut]:
    rows = db.execute(
        select(UserSession)
        .where(UserSession.user_id == p.user_id)
        .order_by(UserSession.created_at.desc())
        .limit(100)
    ).scalars()
    out = []
    for s in rows:
        item = SessionOut.model_validate(s)
        item.is_current = s.id == p.session.id
        out.append(item)
    return out


@auth_router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_session(
    session_id: uuid.UUID,
    request: Request,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> None:
    service.revoke_session(db, p.user_id, session_id, "user_revoked", _client(request))


@auth_router.post("/mfa/setup", response_model=MfaSetupOut)
def mfa_setup(p: Principal = Depends(get_principal)) -> MfaSetupOut:
    secret, uri = service.mfa_setup(p.user)
    return MfaSetupOut(secret=secret, otpauth_uri=uri)


@auth_router.post("/mfa/enable", status_code=status.HTTP_204_NO_CONTENT)
def mfa_enable(
    body: TotpIn,
    request: Request,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> None:
    service.mfa_enable(db, p.user, p.session, body.code, _client(request))


@auth_router.post("/mfa/verify", status_code=status.HTTP_204_NO_CONTENT)
def mfa_verify(
    body: TotpIn,
    request: Request,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> None:
    service.mfa_verify(db, p.user, p.session, body.code, _client(request))


# ---------------------------------------------------------------- /users


@users_router.get("/me", response_model=UserOut)
def me(p: Principal = Depends(get_principal), db: Session = Depends(get_db)) -> UserOut:
    return _user_out(db, p.user)


@users_router.patch("/me", response_model=UserOut)
def update_me(
    body: UserUpdateIn, p: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> UserOut:
    data = body.model_dump(exclude_unset=True)
    if "email" in data and data["email"] is not None:
        data["email"] = data["email"].lower()
        taken = db.execute(
            select(User.id).where(User.email == data["email"], User.id != p.user_id)
        ).first()
        if taken:
            raise Conflict("Email is already in use", code="email_taken")
    for k, v in data.items():
        setattr(p.user, k, v)
    db.flush()
    return _user_out(db, p.user)


@users_router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def set_password(
    body: PasswordSetIn,
    request: Request,
    p: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> None:
    service.set_password(
        db, p.user, body.current_password, body.new_password, p.session.id, _client(request)
    )


@users_router.get("/me/login-history", response_model=list[LoginEventOut])
def login_history(
    p: Principal = Depends(get_principal), db: Session = Depends(get_db)
) -> list[LoginEventOut]:
    rows = db.execute(
        select(LoginEvent)
        .where(LoginEvent.user_id == p.user_id)
        .order_by(LoginEvent.created_at.desc())
        .limit(50)
    ).scalars()
    return [LoginEventOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------- /admin/users


@admin_users_router.get("", response_model=Page[UserOut])
def admin_list_users(
    q: str | None = Query(default=None, max_length=100),
    user_status: str | None = Query(
        default=None, alias="status", pattern="^(active|suspended|deleted)$"
    ),
    pg: PageParams = Depends(page_params),
    _: Principal = Depends(require_platform(P.ADMIN_USERS_READ)),
    db: Session = Depends(get_db),
) -> Page[UserOut]:
    stmt = select(User)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(
            or_(User.mobile.ilike(like), User.full_name.ilike(like), User.email.ilike(like))
        )
    if user_status:
        stmt = stmt.where(User.status == user_status)
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    rows = db.execute(
        stmt.order_by(User.created_at.desc()).offset(pg.offset).limit(pg.page_size)
    ).scalars()
    return Page(
        items=[_user_out(db, u) for u in rows], total=total, page=pg.page, page_size=pg.page_size
    )


@admin_users_router.get("/{user_id}", response_model=UserOut)
def admin_get_user(
    user_id: uuid.UUID,
    _: Principal = Depends(require_platform(P.ADMIN_USERS_READ)),
    db: Session = Depends(get_db),
) -> UserOut:
    user = db.get(User, user_id)
    if user is None:
        raise NotFound("User not found")
    return _user_out(db, user)


@admin_users_router.post("/{user_id}/suspend", response_model=UserOut)
def admin_suspend(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserOut:
    user = service.set_user_status(
        db, p.user_id, user_id, "suspended", body.reason, _client(request)
    )
    return _user_out(db, user)


@admin_users_router.post("/{user_id}/reactivate", response_model=UserOut)
def admin_reactivate(
    user_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_USERS_MANAGE)),
    db: Session = Depends(get_db),
) -> UserOut:
    user = service.set_user_status(db, p.user_id, user_id, "active", body.reason, _client(request))
    return _user_out(db, user)


@admin_users_router.post("/{user_id}/platform-roles", status_code=status.HTTP_204_NO_CONTENT)
def admin_grant_role(
    user_id: uuid.UUID,
    body: GrantRoleIn,
    request: Request,
    p: Principal = Depends(require_platform(P.ADMIN_ROLES_MANAGE)),
    db: Session = Depends(get_db),
) -> None:
    service.grant_platform_role(db, p.user_id, user_id, body.role_code, _client(request))
