"""Tenant isolation, IDOR and privilege-escalation tests (API level + raw RLS level)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import create_engine, text

from tests.conftest import AGENCY_PAYLOAD, APP_URL


def test_agency_registration_makes_caller_owner_with_hq(agency_owner: Any) -> None:
    a = agency_owner()
    cur = a.get("/agencies/current").json()
    assert cur["status"] == "pending_verification"
    mine = a.get("/agencies/mine", headers=a.h(agency=None)).json()
    assert mine[0]["role_code"] == "agency_owner"
    branches = a.get("/branches").json()
    assert len(branches) == 1 and branches[0]["is_headquarters"]


def test_duplicate_slug_conflict(agency_owner: Any, login: Any) -> None:
    agency_owner(slug="unique-slug")
    b = login()
    r = b.post("/agencies", json={**AGENCY_PAYLOAD, "slug": "unique-slug"})
    assert r.status_code == 409


def test_cannot_select_foreign_agency_via_header(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    r = a.get("/agencies/current", headers=a.h(agency=b.agency_id))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "not_a_member"
    r = a.get("/agencies/current", headers=a.h(agency="not-a-uuid"))
    assert r.status_code == 403


def test_branch_idor_blocked(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    b_branch = b.post("/branches", json={"code": "B1", "name": "شعبه اصفهان"}).json()
    assert a.get(f"/branches/{b_branch['id']}").status_code == 404
    assert a.patch(f"/branches/{b_branch['id']}", json={"name": "hacked"}).status_code == 404
    assert b.get(f"/branches/{b_branch['id']}").json()["name"] == "شعبه اصفهان"


def test_member_idor_blocked(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    member = b.post(
        "/agencies/current/members", json={"mobile": "09130000001", "role_code": "agency_agent"}
    ).json()
    r = a.patch(f"/agencies/current/members/{member['id']}", json={"status": "removed"})
    assert r.status_code == 404
    assert all(m["id"] != member["id"] for m in a.get("/agencies/current/members").json())


def test_agent_cannot_manage_members_or_escalate(agency_owner: Any, login: Any) -> None:
    owner = agency_owner()
    agent = login()
    owner.post(
        "/agencies/current/members", json={"mobile": agent.mobile, "role_code": "agency_agent"}
    )
    agent.agency_id = owner.agency_id
    # agents lack agency.members.manage
    r = agent.post(
        "/agencies/current/members", json={"mobile": "09130000002", "role_code": "agency_owner"}
    )
    assert r.status_code == 403
    # agents cannot edit agency profile
    assert agent.patch("/agencies/current", json={"name_fa": "x" * 5}).status_code == 403


def test_manager_cannot_grant_owner_or_unheld_permissions(agency_owner: Any, login: Any) -> None:
    owner = agency_owner()
    mgr = login()
    owner.post(
        "/agencies/current/members", json={"mobile": mgr.mobile, "role_code": "agency_manager"}
    )
    mgr.agency_id = owner.agency_id
    r = mgr.post(
        "/agencies/current/members", json={"mobile": "09130000003", "role_code": "agency_owner"}
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "privilege_escalation"
    # manager can add an agent
    agent = mgr.post(
        "/agencies/current/members", json={"mobile": "09130000004", "role_code": "agency_agent"}
    ).json()
    # manager cannot modify the owner
    owner_member = next(
        m for m in mgr.get("/agencies/current/members").json() if m["role_code"] == "agency_owner"
    )
    r = mgr.patch(f"/agencies/current/members/{owner_member['id']}", json={"status": "removed"})
    assert r.status_code == 403
    # manager cannot change own role
    me = next(m for m in mgr.get("/agencies/current/members").json() if m["user_id"] == mgr.user_id)
    r = mgr.patch(f"/agencies/current/members/{me['id']}", json={"role_code": "agency_owner"})
    assert r.status_code == 403
    assert agent["role_code"] == "agency_agent"


def test_last_owner_cannot_be_removed(agency_owner: Any, login: Any) -> None:
    owner = agency_owner()
    second = login()
    m = owner.post(
        "/agencies/current/members", json={"mobile": second.mobile, "role_code": "agency_owner"}
    ).json()
    second.agency_id = owner.agency_id
    first = next(
        x for x in second.get("/agencies/current/members").json() if x["user_id"] == owner.user_id
    )
    assert (
        second.patch(
            f"/agencies/current/members/{first['id']}", json={"status": "removed"}
        ).status_code
        == 200
    )
    # now `second` is the only owner and cannot remove itself (self-action) — and
    # nobody else can, so the invariant holds.
    assert (
        second.patch(f"/agencies/current/members/{m['id']}", json={"status": "removed"}).status_code
        == 403
    )


def test_removed_member_loses_access(agency_owner: Any, login: Any) -> None:
    owner = agency_owner()
    agent = login()
    m = owner.post(
        "/agencies/current/members", json={"mobile": agent.mobile, "role_code": "agency_agent"}
    ).json()
    agent.agency_id = owner.agency_id
    assert agent.get("/agencies/current").status_code == 200
    owner.patch(f"/agencies/current/members/{m['id']}", json={"status": "removed"})
    assert agent.get("/agencies/current").status_code == 403


def test_tenant_cannot_self_verify(agency_owner: Any) -> None:
    a = agency_owner()
    r = a.patch("/agencies/current", json={"status": "verified"})
    assert r.status_code == 200  # unknown field ignored ...
    assert a.get("/agencies/current").json()["status"] == "pending_verification"  # ... not applied


def test_audit_logs_are_tenant_scoped(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    b.post("/branches", json={"code": "SECRET", "name": "شعبه محرمانه"})
    logs = a.get("/agencies/current/audit-logs").json()["items"]
    assert logs and all(item["agency_id"] == a.agency_id for item in logs)


# ---------------------------------------------------------------- database-level RLS


def _app_conn_query(
    sql: str,
    *,
    user: str = "",
    agency: str = "",
    platform: str = "off",
    params: dict[str, Any] | None = None,
) -> list[Any]:
    engine = create_engine(APP_URL)
    try:
        with engine.begin() as c:
            c.execute(
                text(
                    "SELECT set_config('app.user_id', :u, true), "
                    "set_config('app.agency_id', :a, true), "
                    "set_config('app.is_platform', :p, true)"
                ),
                {"u": user, "a": agency, "p": platform},
            )
            res = c.execute(text(sql), params or {})
            return list(res) if res.returns_rows else []
    finally:
        engine.dispose()


def test_rls_hides_other_tenants_even_without_where_clause(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    b.post("/branches", json={"code": "B2", "name": "شعبه شیراز"})
    rows = _app_conn_query("SELECT agency_id FROM agency_branches", agency=a.agency_id)
    assert {str(r[0]) for r in rows} == {a.agency_id}
    rows = _app_conn_query("SELECT id FROM agencies", agency=a.agency_id)
    assert {str(r[0]) for r in rows} == {a.agency_id}
    # No context at all -> nothing visible.
    assert _app_conn_query("SELECT id FROM agencies") == []
    # Platform context sees both.
    rows = _app_conn_query("SELECT id FROM agencies", platform="on")
    assert {a.agency_id, b.agency_id} <= {str(r[0]) for r in rows}


def test_rls_blocks_cross_tenant_writes(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    # Update of another tenant's agency affects zero rows.
    _app_conn_query(
        "UPDATE agencies SET name_fa = 'hacked' WHERE id = :b",
        agency=a.agency_id,
        params={"b": b.agency_id},
    )
    assert b.get("/agencies/current").json()["name_fa"] != "hacked"
    # Insert into another tenant is rejected by WITH CHECK.
    try:
        _app_conn_query(
            "INSERT INTO agency_branches (id, agency_id, code, name) VALUES (:id, :b, 'X', 'x')",
            agency=a.agency_id,
            params={"id": str(uuid.uuid4()), "b": b.agency_id},
        )
        raised = False
    except Exception as exc:
        raised = "row-level security" in str(exc)
    assert raised


def test_audit_log_is_append_only_for_app_role(agency_owner: Any) -> None:
    agency_owner()
    for sql in ("UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"):
        try:
            _app_conn_query(sql, platform="on")
            denied = False
        except Exception as exc:
            denied = "permission denied" in str(exc)
        assert denied, sql


def test_app_role_cannot_bypass_rls() -> None:
    rows = _app_conn_query(
        "SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = current_user"
    )
    assert rows == [(False, False)]
