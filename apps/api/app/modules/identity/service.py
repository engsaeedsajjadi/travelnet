"""Identity business logic: OTP, password login, sessions, refresh rotation, MFA, suspension."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pyotp
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Forbidden, NotFound, Unauthorized
from app.core.ratelimit import hit
from app.core.security import (
    constant_time_equals,
    create_access_token,
    generate_otp_code,
    hash_otp,
    hash_password,
    new_refresh_secret,
    sha256_hex,
    verify_password,
)
from app.integrations.sms.base import SmsDeliveryError, get_sms_provider
from app.modules.identity.models import (
    LoginEvent,
    OtpRequest,
    Role,
    User,
    UserIdentity,
    UserPlatformRole,
    UserSession,
)
from app.modules.identity.schemas import TokenPair


@dataclass
class ClientInfo:
    ip: str | None
    user_agent: str | None
    request_id: str | None = None


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- OTP


def request_otp(db: Session, mobile: str, purpose: str, client: ClientInfo) -> int:
    s = get_settings()
    hit(f"otp:req:mobile:{mobile}", s.otp_requests_per_window, s.otp_request_window_seconds)
    if client.ip:
        hit(f"otp:req:ip:{client.ip}", s.otp_requests_per_window * 10, s.otp_request_window_seconds)
    # Invalidate any outstanding codes for this mobile/purpose.
    db.execute(
        update(OtpRequest)
        .where(
            OtpRequest.mobile == mobile,
            OtpRequest.purpose == purpose,
            OtpRequest.consumed_at.is_(None),
        )
        .values(consumed_at=_now())
    )
    code = generate_otp_code()
    db.add(
        OtpRequest(
            mobile=mobile,
            purpose=purpose,
            code_hash=hash_otp(mobile, code),
            expires_at=_now() + timedelta(seconds=s.otp_ttl_seconds),
            ip_address=client.ip,
        )
    )
    db.flush()
    try:
        get_sms_provider().send_otp(mobile, code)
    except SmsDeliveryError as exc:
        raise AppError(
            "Could not send the verification code, try again shortly",
            code="sms_unavailable",
            status_code=503,
        ) from exc
    return s.otp_ttl_seconds


def _consume_otp(db: Session, mobile: str, purpose: str, code: str) -> None:
    s = get_settings()
    hit(f"otp:verify:{mobile}", s.otp_max_attempts * 3, s.otp_request_window_seconds)
    otp = db.execute(
        select(OtpRequest)
        .where(
            OtpRequest.mobile == mobile,
            OtpRequest.purpose == purpose,
            OtpRequest.consumed_at.is_(None),
            OtpRequest.expires_at > _now(),
        )
        .order_by(OtpRequest.created_at.desc())
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()
    if otp is None or otp.attempts >= s.otp_max_attempts:
        raise Unauthorized("Code is invalid or expired", code="otp_invalid")
    if not constant_time_equals(otp.code_hash, hash_otp(mobile, code)):
        otp.attempts += 1
        db.commit()  # persist the failed attempt before rejecting
        raise Unauthorized("Code is invalid or expired", code="otp_invalid")
    otp.consumed_at = _now()


# ---------------------------------------------------------------- sessions


def _login_event(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    mobile: str | None,
    method: str,
    success: bool,
    client: ClientInfo,
    reason: str | None = None,
) -> None:
    db.add(
        LoginEvent(
            user_id=user_id,
            mobile=mobile,
            method=method,
            success=success,
            failure_reason=reason,
            ip_address=client.ip,
            user_agent=(client.user_agent or "")[:512] or None,
        )
    )


def create_session(
    db: Session, user: User, method: str, client: ClientInfo, *, is_new_user: bool = False
) -> TokenPair:
    s = get_settings()
    secret = new_refresh_secret()
    session = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        refresh_token_hash=sha256_hex(secret),
        auth_method=method,
        mfa_verified=False,
        ip_address=client.ip,
        user_agent=(client.user_agent or "")[:512] or None,
        last_used_at=_now(),
        expires_at=_now() + timedelta(seconds=s.refresh_token_ttl_seconds),
    )
    db.add(session)
    db.flush()
    _login_event(
        db, user_id=user.id, mobile=user.mobile, method=method, success=True, client=client
    )
    audit.record(
        db,
        "auth.login",
        actor_user_id=user.id,
        category="security",
        target_type="session",
        target_id=session.id,
        data={"method": method},
        request_id=client.request_id,
        ip=client.ip,
    )
    return _token_pair(user, session, secret, is_new_user=is_new_user)


def _token_pair(
    user: User, session: UserSession, secret: str, *, is_new_user: bool = False
) -> TokenPair:
    access, ttl = create_access_token(user.id, session.id, session.mfa_verified)
    return TokenPair(
        access_token=access,
        refresh_token=f"{session.id}.{secret}",
        expires_in=ttl,
        session_id=session.id,
        mfa_verified=session.mfa_verified,
        is_new_user=is_new_user,
    )


def login_with_otp(
    db: Session, mobile: str, code: str, full_name: str | None, client: ClientInfo
) -> TokenPair:
    _consume_otp(db, mobile, "login", code)
    user = db.execute(select(User).where(User.mobile == mobile)).scalar_one_or_none()
    is_new = user is None
    if user is None:
        user = User(id=uuid.uuid4(), mobile=mobile, full_name=full_name)
        db.add(user)
        db.flush()
        audit.record(
            db,
            "user.registered",
            actor_user_id=user.id,
            target_type="user",
            target_id=user.id,
            request_id=client.request_id,
            ip=client.ip,
        )
    if user.status != "active":
        _login_event(
            db,
            user_id=user.id,
            mobile=mobile,
            method="otp",
            success=False,
            client=client,
            reason="account_inactive",
        )
        db.commit()
        raise Forbidden("Account is suspended", code="account_suspended")
    if user.mobile_verified_at is None:
        user.mobile_verified_at = _now()
        db.add(UserIdentity(user_id=user.id, kind="mobile", value=mobile, verified_at=_now()))
    return create_session(db, user, "otp", client, is_new_user=is_new)


def login_with_password(db: Session, mobile: str, password: str, client: ClientInfo) -> TokenPair:
    s = get_settings()
    hit(f"login:pw:{mobile}", s.login_attempts_per_window, s.login_window_seconds)
    user = db.execute(select(User).where(User.mobile == mobile)).scalar_one_or_none()
    ok = verify_password(password, user.password_hash if user else None)
    if not ok or user is None:
        _login_event(
            db,
            user_id=user.id if user else None,
            mobile=mobile,
            method="password",
            success=False,
            client=client,
            reason="bad_credentials",
        )
        db.commit()
        raise Unauthorized("Invalid mobile or password", code="bad_credentials")
    if user.status != "active":
        _login_event(
            db,
            user_id=user.id,
            mobile=mobile,
            method="password",
            success=False,
            client=client,
            reason="account_inactive",
        )
        db.commit()
        raise Forbidden("Account is suspended", code="account_suspended")
    return create_session(db, user, "password", client)


def refresh(db: Session, token: str, client: ClientInfo) -> TokenPair:
    sid, _, secret = token.partition(".")
    try:
        session_id = uuid.UUID(sid)
    except ValueError as exc:
        raise Unauthorized("Invalid refresh token", code="invalid_token") from exc
    session = db.execute(
        select(UserSession).where(UserSession.id == session_id).with_for_update()
    ).scalar_one_or_none()
    if session is None or not secret:
        raise Unauthorized("Invalid refresh token", code="invalid_token")
    if session.revoked_at is not None or session.expires_at <= _now():
        raise Unauthorized("Session is no longer valid", code="session_revoked")
    if not constant_time_equals(session.refresh_token_hash, sha256_hex(secret)):
        # A previously rotated token was replayed: assume theft, kill the session.
        session.revoked_at = _now()
        session.revoked_reason = "refresh_reuse_detected"
        audit.record(
            db,
            "auth.refresh_reuse_detected",
            actor_user_id=session.user_id,
            category="security",
            target_type="session",
            target_id=session.id,
            request_id=client.request_id,
            ip=client.ip,
        )
        db.commit()
        raise Unauthorized(
            "Refresh token reuse detected; session revoked", code="refresh_reuse_detected"
        )
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        raise Unauthorized("Account is not active", code="account_inactive")
    new_secret = new_refresh_secret()
    session.refresh_token_hash = sha256_hex(new_secret)
    session.rotation_count += 1
    session.last_used_at = _now()
    return _token_pair(user, session, new_secret)


def revoke_session(
    db: Session, user_id: uuid.UUID, session_id: uuid.UUID, reason: str, client: ClientInfo
) -> None:
    session = db.get(UserSession, session_id)
    if session is None or session.user_id != user_id:  # never reveal other users' sessions
        raise NotFound("Session not found")
    if session.revoked_at is None:
        session.revoked_at = _now()
        session.revoked_reason = reason
        audit.record(
            db,
            "auth.session_revoked",
            actor_user_id=user_id,
            category="security",
            target_type="session",
            target_id=session_id,
            data={"reason": reason},
            request_id=client.request_id,
            ip=client.ip,
        )


def revoke_all_sessions(db: Session, user_id: uuid.UUID, reason: str) -> int:
    result = db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
    )
    return int(getattr(result, "rowcount", 0) or 0)


# ---------------------------------------------------------------- password / MFA


def set_password(
    db: Session,
    user: User,
    current: str | None,
    new: str,
    session_id: uuid.UUID,
    client: ClientInfo,
) -> None:
    if user.password_hash and not verify_password(current or "", user.password_hash):
        raise Unauthorized("Current password is incorrect", code="bad_credentials")
    if new.isdigit() or new.lower() == new or new == user.mobile:
        raise AppError(
            "Password must mix letters (incl. upper case) and digits",
            code="weak_password",
            status_code=422,
        )
    user.password_hash = hash_password(new)
    # Other sessions are revoked after a password change.
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != session_id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=_now(), revoked_reason="password_changed")
    )
    audit.record(
        db,
        "auth.password_changed",
        actor_user_id=user.id,
        category="security",
        target_type="user",
        target_id=user.id,
        request_id=client.request_id,
        ip=client.ip,
    )


def mfa_setup(user: User) -> tuple[str, str]:
    if user.mfa_enabled:
        raise Conflict("MFA is already enabled", code="mfa_already_enabled")
    secret = pyotp.random_base32()
    user.mfa_totp_secret = secret
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.mobile, issuer_name="TravelNet")
    return secret, uri


def _check_totp(user: User, code: str) -> bool:
    return bool(user.mfa_totp_secret) and pyotp.TOTP(user.mfa_totp_secret or "").verify(
        code, valid_window=1
    )


def mfa_enable(
    db: Session, user: User, session: UserSession, code: str, client: ClientInfo
) -> None:
    hit(f"mfa:{user.id}", 10, 300)
    if user.mfa_enabled:
        raise Conflict("MFA is already enabled", code="mfa_already_enabled")
    if not _check_totp(user, code):
        raise Unauthorized("Invalid authentication code", code="mfa_invalid")
    user.mfa_enabled = True
    session.mfa_verified = True
    audit.record(
        db,
        "auth.mfa_enabled",
        actor_user_id=user.id,
        category="security",
        target_type="user",
        target_id=user.id,
        request_id=client.request_id,
        ip=client.ip,
    )


def mfa_verify(
    db: Session, user: User, session: UserSession, code: str, client: ClientInfo
) -> None:
    hit(f"mfa:{user.id}", 10, 300)
    if not user.mfa_enabled:
        raise Conflict("MFA is not enabled", code="mfa_not_enabled")
    if not _check_totp(user, code):
        audit.record(
            db,
            "auth.mfa_failed",
            actor_user_id=user.id,
            category="security",
            target_type="session",
            target_id=session.id,
            request_id=client.request_id,
            ip=client.ip,
        )
        db.commit()
        raise Unauthorized("Invalid authentication code", code="mfa_invalid")
    session.mfa_verified = True


# ---------------------------------------------------------------- admin


def platform_roles_of(db: Session, user_id: uuid.UUID) -> list[str]:
    return list(
        db.execute(
            select(Role.code)
            .join(UserPlatformRole, UserPlatformRole.role_id == Role.id)
            .where(UserPlatformRole.user_id == user_id)
        ).scalars()
    )


def set_user_status(
    db: Session,
    actor_id: uuid.UUID,
    target_id: uuid.UUID,
    status: str,
    reason: str,
    client: ClientInfo,
) -> User:
    if actor_id == target_id:
        raise Forbidden("You cannot change your own account status", code="self_action")
    user = db.get(User, target_id)
    if user is None:
        raise NotFound("User not found")
    if platform_roles_of(db, target_id) and "platform_super_admin" not in platform_roles_of(
        db, actor_id
    ):
        raise Forbidden("Only a super admin can change platform staff accounts")
    user.status = status
    user.suspended_reason = reason if status == "suspended" else None
    if status == "suspended":
        revoke_all_sessions(db, target_id, "account_suspended")
    audit.record(
        db,
        f"admin.user.{status}",
        actor_user_id=actor_id,
        category="security",
        target_type="user",
        target_id=target_id,
        reason=reason,
        request_id=client.request_id,
        ip=client.ip,
    )
    return user


def grant_platform_role(
    db: Session, actor_id: uuid.UUID, target_id: uuid.UUID, role_code: str, client: ClientInfo
) -> None:
    role = db.execute(
        select(Role).where(Role.code == role_code, Role.scope == "platform")
    ).scalar_one_or_none()
    if role is None:
        raise NotFound("Role not found")
    if db.get(User, target_id) is None:
        raise NotFound("User not found")
    if db.get(UserPlatformRole, (target_id, role.id)) is not None:
        raise Conflict("Role already granted")
    db.add(UserPlatformRole(user_id=target_id, role_id=role.id, granted_by=actor_id))
    audit.record(
        db,
        "admin.platform_role.granted",
        actor_user_id=actor_id,
        category="security",
        target_type="user",
        target_id=target_id,
        data={"role": role_code},
        request_id=client.request_id,
        ip=client.ip,
    )
