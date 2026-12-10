from __future__ import annotations

from typing import Any

import pyotp


def test_non_admin_cannot_reach_admin_endpoints(login: Any, agency_owner: Any) -> None:
    owner = agency_owner()
    for path in ("/admin/users", "/admin/agencies", "/admin/audit-logs"):
        assert owner.get(path).status_code == 403


def test_admin_without_mfa_is_refused(login: Any, owner_engine: Any) -> None:
    from sqlalchemy import text  # noqa: PLC0415

    a = login()
    with owner_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO user_platform_roles (user_id, role_id) SELECT :u, id "
                "FROM roles WHERE code='platform_super_admin'"
            ),
            {"u": a.user_id},
        )
    r = a.get("/admin/users")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "mfa_required"
    # Enrol MFA via the API, then access works.
    secret = a.post("/auth/mfa/setup").json()["secret"]
    assert a.post("/auth/mfa/enable", json={"code": pyotp.TOTP(secret).now()}).status_code == 204
    assert a.get("/admin/users").status_code == 200


def test_new_session_requires_mfa_step_up(platform_admin: Any, client: Any, sms: Any) -> None:
    admin = platform_admin()
    client.post("/api/v1/auth/otp/request", json={"mobile": admin.mobile})
    code = sms.last_code_for("+98" + admin.mobile[1:])
    tok = client.post("/api/v1/auth/otp/verify", json={"mobile": admin.mobile, "code": code}).json()
    assert tok["mfa_verified"] is False
    r = client.get(
        "/api/v1/admin/users", headers={"Authorization": f"Bearer {tok['access_token']}"}
    )
    assert r.json()["error"]["code"] == "mfa_required"


def test_agency_verification_workflow(platform_admin: Any, agency_owner: Any) -> None:
    admin = platform_admin("platform_operator")
    a = agency_owner()
    pending = admin.get("/admin/agencies?status=pending_verification").json()
    assert any(x["id"] == a.agency_id for x in pending["items"])
    r = admin.post(f"/admin/agencies/{a.agency_id}/verify", json={"reason": "مدارک تایید شد"})
    assert r.status_code == 200 and r.json()["status"] == "verified"
    # Legal info locked after verification
    r = a.patch("/agencies/current", json={"national_id": "12345678901"})
    assert r.json()["error"]["code"] == "legal_info_locked"
    # Invalid transition
    r = admin.post(f"/admin/agencies/{a.agency_id}/reject", json={"reason": "late reject"})
    assert r.status_code == 409
    # Suspension blocks tenant access; reactivation restores it.
    admin.post(f"/admin/agencies/{a.agency_id}/suspend", json={"reason": "تخلف"})
    assert a.get("/agencies/current").json()["error"]["code"] == "agency_inactive"
    admin.post(f"/admin/agencies/{a.agency_id}/reactivate", json={"reason": "رفع تخلف"})
    assert a.get("/agencies/current").status_code == 200
    logs = admin.get(f"/admin/audit-logs?agency_id={a.agency_id}&action=admin.agency").json()
    assert [x["action"] for x in logs["items"]] == [
        "admin.agency.verified",
        "admin.agency.suspended",
        "admin.agency.verified",
    ][::-1]


def test_rejected_agency_can_fix_and_resubmit(platform_admin: Any, agency_owner: Any) -> None:
    admin = platform_admin("platform_operator")
    a = agency_owner()
    admin.post(f"/admin/agencies/{a.agency_id}/reject", json={"reason": "مجوز ناخوانا"})
    assert a.patch("/agencies/current", json={"license_number": "B-1234"}).status_code == 200
    assert a.post("/agencies/current/resubmit").json()["status"] == "pending_verification"


def test_operator_cannot_suspend_users_or_grant_roles(platform_admin: Any, login: Any) -> None:
    op = platform_admin("platform_operator")
    victim = login()
    assert (
        op.post(f"/admin/users/{victim.user_id}/suspend", json={"reason": "test"}).status_code
        == 403
    )
    assert (
        op.post(
            f"/admin/users/{op.user_id}/platform-roles", json={"role_code": "platform_super_admin"}
        ).status_code
        == 403
    )


def test_suspension_revokes_sessions(platform_admin: Any, login: Any) -> None:
    admin = platform_admin()
    u = login()
    r = admin.post(f"/admin/users/{u.user_id}/suspend", json={"reason": "fraud review"})
    assert r.status_code == 200 and r.json()["status"] == "suspended"
    assert u.get("/users/me").status_code == 401
    assert (
        admin.post(f"/admin/users/{admin.user_id}/suspend", json={"reason": "self"}).status_code
        == 403
    )


def test_super_admin_grants_role(platform_admin: Any, login: Any) -> None:
    admin = platform_admin()
    u = login()
    r = admin.post(
        f"/admin/users/{u.user_id}/platform-roles", json={"role_code": "platform_support"}
    )
    assert r.status_code == 204
    assert admin.get(f"/admin/users/{u.user_id}").json()["platform_roles"] == ["platform_support"]
