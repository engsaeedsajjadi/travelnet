"""Supplier tenancy: registration, isolation (API + raw RLS), roles, verification, contracts,
encrypted provider connections."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import create_engine, text

from tests.conftest import APP_URL, SUPPLIER_PAYLOAD


def _rls(
    sql: str,
    *,
    supplier: str = "",
    user: str = "",
    platform: str = "",
    params: dict[str, Any] | None = None,
) -> list[Any]:
    engine = create_engine(APP_URL)
    try:
        with engine.begin() as c:
            c.execute(
                text(
                    "SELECT set_config('app.user_id', :u, true), "
                    "set_config('app.supplier_id', :s, true), "
                    "set_config('app.is_platform', :p, true)"
                ),
                {"u": user, "s": supplier, "p": platform},
            )
            res = c.execute(text(sql), params or {})
            return list(res) if res.returns_rows else []
    finally:
        engine.dispose()


def test_register_supplier_makes_caller_owner(supplier_owner: Any) -> None:
    s = supplier_owner()
    cur = s.get("/suppliers/current").json()
    assert cur["status"] == "pending_verification"
    assert cur["kind"] == "hotel"
    caps = s.get("/suppliers/current/capabilities").json()
    assert {c["service_type"] for c in caps} == {"hotel", "tour"}
    mine = s.get("/suppliers/mine").json()
    assert mine[0]["role_code"] == "supplier_owner"
    members = s.get("/suppliers/current/members").json()
    assert len(members) == 1


def test_duplicate_capability_rejected(login: Any) -> None:
    a = login()
    body = {
        **SUPPLIER_PAYLOAD,
        "slug": "dup-cap",
        "capabilities": [{"service_type": "hotel"}, {"service_type": "hotel"}],
    }
    assert a.post("/suppliers", json=body).status_code == 422


def test_supplier_header_cannot_select_foreign_supplier(supplier_owner: Any) -> None:
    a, b = supplier_owner(), supplier_owner()
    r = a.get("/suppliers/current", headers={**a.h(), "X-Supplier-ID": b.supplier_id})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "not_a_member"


def test_agency_member_is_not_supplier_member(agency_owner: Any) -> None:
    a = agency_owner()
    r = a.get("/suppliers/current")
    assert r.status_code == 403


def test_only_agency_owner_can_register_agency_as_supplier(agency_owner: Any, login: Any) -> None:
    owner = agency_owner()
    stranger = login()
    body = {**SUPPLIER_PAYLOAD, "kind": "agency", "slug": "ag-sup", "agency_id": owner.agency_id}
    r = stranger.post("/suppliers", json=body)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "not_agency_owner"
    r = owner.post("/suppliers", json=body, headers={"Authorization": f"Bearer {owner.access}"})
    assert r.status_code == 201, r.text
    assert r.json()["agency_id"] == owner.agency_id


def test_rls_isolates_supplier_rows(supplier_owner: Any) -> None:
    a, b = supplier_owner(), supplier_owner()
    rows = _rls("SELECT supplier_id FROM supplier_capabilities", supplier=a.supplier_id)
    assert {str(r[0]) for r in rows} == {a.supplier_id}
    # Unverified suppliers are invisible without context.
    assert _rls("SELECT id FROM suppliers") == []
    rows = _rls("SELECT id FROM suppliers", platform="on")
    assert {a.supplier_id, b.supplier_id} <= {str(r[0]) for r in rows}
    # Cross-tenant write affects nothing.
    _rls(
        "UPDATE suppliers SET name_fa = 'hacked' WHERE id = :b",
        supplier=a.supplier_id,
        params={"b": b.supplier_id},
    )
    assert b.get("/suppliers/current").json()["name_fa"] != "hacked"


def test_member_roles_and_escalation_guard(supplier_owner: Any, login: Any) -> None:
    owner = supplier_owner()
    op = login()
    r = owner.post(
        "/suppliers/current/members", json={"mobile": op.mobile, "role_code": "supplier_operator"}
    )
    assert r.status_code == 201, r.text
    member_id = r.json()["id"]
    op.supplier_id = owner.supplier_id
    # Operator can read but not manage members, update profile or create products.
    assert op.get("/suppliers/current").status_code == 200
    assert op.patch("/suppliers/current", json={"name_fa": "x" * 5}).status_code == 403
    assert (
        op.post(
            "/suppliers/current/members",
            json={"mobile": "09130000009", "role_code": "supplier_owner"},
        ).status_code
        == 403
    )
    # Owner cannot remove themselves; last owner protection.
    me = next(
        m for m in owner.get("/suppliers/current/members").json() if m["user_id"] == owner.user_id
    )
    r = owner.patch(f"/suppliers/current/members/{me['id']}", json={"status": "removed"})
    assert r.status_code == 403
    r = owner.patch(f"/suppliers/current/members/{member_id}", json={"status": "removed"})
    assert r.status_code == 200


def test_verified_supplier_legal_fields_locked(live_supplier: Any) -> None:
    sup, _admin = live_supplier()
    r = sup.patch("/suppliers/current", json={"legal_name": "نام جدید"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "legal_info_locked"
    assert sup.patch("/suppliers/current", json={"phone": "02112345678"}).status_code == 200


def test_admin_verification_workflow_and_mfa(
    supplier_owner: Any, platform_admin: Any, login: Any
) -> None:
    sup = supplier_owner()
    admin = platform_admin()
    r = admin.get("/admin/suppliers?status=pending_verification")
    assert sup.supplier_id in {s["id"] for s in r.json()["items"]}
    r = admin.post(f"/admin/suppliers/{sup.supplier_id}/reject", json={"reason": "مدارک ناقص"})
    assert r.json()["status"] == "rejected"
    assert sup.post("/suppliers/current/resubmit").json()["status"] == "pending_verification"
    r = admin.post(f"/admin/suppliers/{sup.supplier_id}/reactivate", json={"reason": "xxx"})
    assert r.status_code == 409
    admin.post(f"/admin/suppliers/{sup.supplier_id}/verify", json={"reason": "تایید"})
    admin.post(f"/admin/suppliers/{sup.supplier_id}/suspend", json={"reason": "تخلف"})
    r = sup.get("/suppliers/current")
    assert r.status_code == 403 and r.json()["error"]["code"] == "supplier_inactive"
    # A normal user cannot reach admin endpoints.
    assert login().get("/admin/suppliers").status_code == 403


def test_contract_single_active(supplier_owner: Any, platform_admin: Any) -> None:
    sup = supplier_owner()
    admin = platform_admin()
    ids = []
    for ref in ("C-1", "C-2"):
        r = admin.post(
            f"/admin/suppliers/{sup.supplier_id}/contracts",
            json={"reference": ref, "commission_bps": 500, "valid_from": "2026-01-01"},
        )
        assert r.status_code == 201
        ids.append(r.json()["id"])
    ok = admin.post(
        f"/admin/supplier-contracts/{ids[0]}/status", json={"status": "active", "reason": "signed"}
    )
    assert ok.status_code == 200 and ok.json()["signed_at"]
    r = admin.post(
        f"/admin/supplier-contracts/{ids[1]}/status", json={"status": "active", "reason": "signed"}
    )
    assert r.status_code == 409
    bad = admin.post(
        f"/admin/suppliers/{sup.supplier_id}/contracts",
        json={"reference": "C-3", "commission_bps": 20000, "valid_from": "2026-01-01"},
    )
    assert bad.status_code == 422
    assert len(sup.get("/suppliers/current/contracts").json()) == 2


def test_provider_connection_credentials_are_write_only(supplier_owner: Any) -> None:
    sup = supplier_owner()
    adapters = sup.get("/suppliers/adapters").json()
    assert any(a["code"] == "sandbox_demo" and a["is_sandbox"] for a in adapters)
    r = sup.post(
        "/suppliers/current/connections",
        json={
            "provider_code": "sandbox_demo",
            "is_sandbox": True,
            "credentials": {"api_key": "super-secret-value"},
        },
    )
    assert r.status_code == 201, r.text
    conn = r.json()
    assert conn["credential_keys"] == ["api_key"]
    assert "super-secret-value" not in r.text
    assert conn["enabled"] is False and conn["status"] == "unverified"
    stored = _rls(
        "SELECT encrypted_credentials FROM provider_connections WHERE id = :i",
        platform="on",
        params={"i": conn["id"]},
    )[0][0]
    assert "super-secret-value" not in stored and stored.startswith("k1:")
    # Cannot enable before a successful health check.
    r = sup.patch(f"/suppliers/current/connections/{conn['id']}", json={"enabled": True})
    assert r.status_code == 409
    r = sup.post(f"/suppliers/current/connections/{conn['id']}/health-check")
    assert r.json()["status"] == "healthy"
    r = sup.patch(f"/suppliers/current/connections/{conn['id']}", json={"enabled": True})
    assert r.json()["enabled"] is True


def test_sandbox_adapter_requires_sandbox_flag_and_unknown_adapter(supplier_owner: Any) -> None:
    sup = supplier_owner()
    r = sup.post(
        "/suppliers/current/connections",
        json={"provider_code": "sandbox_demo", "is_sandbox": False},
    )
    assert r.status_code == 422
    r = sup.post(
        "/suppliers/current/connections",
        json={"provider_code": "made_up_airline", "is_sandbox": False},
    )
    assert r.status_code == 404


def test_connection_idor_blocked(supplier_owner: Any) -> None:
    a, b = supplier_owner(), supplier_owner()
    conn = b.post(
        "/suppliers/current/connections", json={"provider_code": "sandbox_demo", "is_sandbox": True}
    ).json()
    assert a.post(f"/suppliers/current/connections/{conn['id']}/health-check").status_code == 404
    assert (
        a.patch(
            f"/suppliers/current/connections/{conn['id']}", json={"credentials": {"k": "v"}}
        ).status_code
        == 404
    )
    assert str(uuid.UUID(conn["id"]))
