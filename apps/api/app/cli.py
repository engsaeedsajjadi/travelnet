"""Operator CLI.

    python -m app.cli create-platform-admin --mobile 09120000000 [--role platform_super_admin]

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


def main() -> None:
    parser = argparse.ArgumentParser(prog="travelnet")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-platform-admin")
    p.add_argument("--mobile", required=True)
    p.add_argument("--role", default="platform_super_admin")
    args = parser.parse_args()
    if args.cmd == "create-platform-admin":
        uid = create_platform_admin(args.mobile, args.role)
        print(f"Granted {args.role} to user {uid}. Enrol MFA before using admin endpoints.")


if __name__ == "__main__":
    main()
