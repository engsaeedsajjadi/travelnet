"""Operator CLI.

    python -m app.cli create-platform-admin --mobile 09120000000 [--role platform_super_admin]
    python -m app.cli sms-test --mobile 09120000000
    python -m app.cli expire-bookings   # run every few minutes (cron / scheduler)
    python -m app.cli process-refunds   # execute pending gateway refunds (cron)
    python -m app.cli run-subscriptions # renewals, past-due and expiry (cron, hourly)

Creates (or promotes) a user and grants a platform role. The user must enrol TOTP MFA
(POST /api/v1/auth/mfa/setup + /enable) before any admin endpoint will accept them.
"""

from __future__ import annotations

import argparse
import uuid

from sqlalchemy import select

from app.core import audit
from app.core.db import get_sessionmaker
from app.locale.mobile import normalize_ir_mobile
from app.modules.identity.models import Role, User, UserPlatformRole


def create_platform_admin(mobile: str, role_code: str) -> str:
    mobile = normalize_ir_mobile(mobile)
    with get_sessionmaker()() as db, db.begin():
        role = db.execute(
            select(Role).where(Role.code == role_code, Role.scope == "platform")
        ).scalar_one_or_none()
        if role is None:
            raise SystemExit(f"Unknown platform role: {role_code}")
        user = db.execute(select(User).where(User.mobile == mobile)).scalar_one_or_none()
        if user is None:
            user = User(id=uuid.uuid4(), mobile=mobile)
            db.add(user)
            db.flush()
        if db.get(UserPlatformRole, (user.id, role.id)) is None:
            db.add(UserPlatformRole(user_id=user.id, role_id=role.id))
        audit.record(
            db,
            "cli.platform_role.granted",
            actor_user_id=None,
            category="security",
            target_type="user",
            target_id=user.id,
            data={"role": role_code},
        )
        return str(user.id)


def sms_test(mobile: str) -> str:
    """Send one test code through the configured SMS adapter; raises on provider errors."""
    import secrets  # noqa: PLC0415

    from app.core.config import get_settings  # noqa: PLC0415
    from app.integrations.sms.base import get_sms_provider  # noqa: PLC0415

    e164 = normalize_ir_mobile(mobile)
    get_sms_provider().send_otp(e164, f"{secrets.randbelow(10**6):06d}")
    return get_settings().sms_provider


def expire_bookings() -> int:
    """Expire booking requests whose supplier-confirmation window has passed and release
    their held capacity. Safe to run concurrently (rows are claimed with SKIP LOCKED)."""
    from app.core.db import DbContext, apply_context  # noqa: PLC0415
    from app.modules.bookings.service import expire_holds  # noqa: PLC0415

    total = 0
    with get_sessionmaker()() as db:
        while True:
            with db.begin():
                apply_context(db, DbContext(is_platform=True))
                n = expire_holds(db)
            total += n
            if n == 0:
                return total


def process_refunds() -> tuple[int, int]:
    """Execute pending gateway refunds. Returns (succeeded, failed)."""
    from app.core.db import DbContext, apply_context  # noqa: PLC0415
    from app.modules.finance.service import pending_refund_ids, process_refund  # noqa: PLC0415

    with get_sessionmaker()() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        ids = pending_refund_ids(db)
    ok = failed = 0
    for rid in ids:
        if process_refund(rid).status == "succeeded":
            ok += 1
        else:
            failed += 1
    return ok, failed


def run_subscriptions() -> int:
    """Apply due subscription transitions (renewal invoices, past due, expiry, cancel at
    period end). Idempotent; returns how many subscriptions changed status."""
    from app.core.db import DbContext, apply_context  # noqa: PLC0415
    from app.modules.subscriptions.service import run_due  # noqa: PLC0415

    with get_sessionmaker()() as db, db.begin():
        apply_context(db, DbContext(is_platform=True))
        return run_due(db)


def main() -> None:
    parser = argparse.ArgumentParser(prog="travelnet")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-platform-admin")
    p.add_argument("--mobile", required=True)
    p.add_argument("--role", default="platform_super_admin")
    t = sub.add_parser("sms-test")
    t.add_argument("--mobile", required=True)
    sub.add_parser("expire-bookings")
    sub.add_parser("process-refunds")
    sub.add_parser("run-subscriptions")
    args = parser.parse_args()
    if args.cmd == "run-subscriptions":
        print(f"Subscriptions changed: {run_subscriptions()}.")
    if args.cmd == "process-refunds":
        ok, failed = process_refunds()
        print(f"Refunds: {ok} succeeded, {failed} failed.")
    if args.cmd == "expire-bookings":
        print(f"Expired {expire_bookings()} booking request(s).")
    if args.cmd == "sms-test":
        print(f"Sent a test code via SMS_PROVIDER={sms_test(args.mobile)}.")
    if args.cmd == "create-platform-admin":
        uid = create_platform_admin(args.mobile, args.role)
        print(f"Granted {args.role} to user {uid}. Enrol MFA before using admin endpoints.")


if __name__ == "__main__":
    main()
