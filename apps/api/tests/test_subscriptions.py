"""Subscriptions (ADR-017): admin-defined plans, trial / free / paid lifecycle, invoices paid
from the wallet or the gateway, renewal, grace and expiry, cancellation, plan limits and the
enforcement switch, supplier subscriptions and tenant isolation."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import create_engine, text

from app.cli import run_subscriptions
from app.core.config import get_settings
from tests.conftest import API, APP_URL, Actor
from tests.test_finance import gateway, key, platform, ref_of, topup, wallet
from tests.test_marketplace import as_platform, verified_agency, verified_supplier

PRICE = 30_000_000


def plan(
    admin: Actor, audience: str = "agency", activate: bool = True, **kw: Any
) -> dict[str, Any]:
    body = {
        "code": f"p-{uuid.uuid4().hex[:8]}",
        "audience": audience,
        "name_fa": "طرح آزمایشی",
        "price_amount": PRICE,
        "period_months": 1,
        **kw,
    }
    r = admin.post("/admin/subscriptions/plans", json=body)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "draft"
    if activate:
        r = admin.post(f"/admin/subscriptions/plans/{p['id']}/status", json={"status": "active"})
        assert r.status_code == 200, r.text
        p = r.json()
    return dict(p)


def subscribe(a: Actor, plan_id: str, base: str = "/agencies/current") -> Any:
    return a.post(f"{base}/subscription", json={"plan_id": plan_id})


def pay_invoice(a: Actor, inv_id: str, method: str, base: str = "/agencies/current") -> Any:
    return a.post(
        f"{base}/subscription/invoices/{inv_id}/pay",
        json={"method": method},
        headers={**a.h(), **key()},
    )


def summary(a: Actor, base: str = "/agencies/current") -> dict[str, Any]:
    r = a.get(f"{base}/subscription")
    assert r.status_code == 200, r.text
    return dict(r.json())


def end_period(sub_id: str) -> None:
    """Move the current period (and trial) into the past."""
    as_platform(
        "UPDATE subscriptions SET current_period_start = current_period_start - interval '40 days',"
        " current_period_end = now() - interval '1 minute',"
        " trial_ends_at = CASE WHEN trial_ends_at IS NULL THEN NULL"
        " ELSE now() - interval '1 minute' END WHERE id = :i",
        i=sub_id,
    )


def age_invoices(sub_id: str, days: int) -> None:
    as_platform(
        "UPDATE subscription_invoices SET due_at = due_at - make_interval(days => :d)"
        " WHERE subscription_id = :i AND status = 'open'",
        d=days,
        i=sub_id,
    )


@pytest.fixture
def world(agency_owner: Any, platform_admin: Any) -> dict[str, Any]:
    admin = platform_admin()
    return {"admin": admin, "agency": verified_agency(agency_owner, admin)}


# ---------------------------------------------------------------- plans


def test_plan_admin_and_visibility(world: dict[str, Any], platform_admin: Any) -> None:
    admin, a = world["admin"], world["agency"]
    draft = plan(admin, activate=False)
    live = plan(admin, limits={"members": 3, "branches": None})
    assert live["limits"] == {"members": 3}
    sup_plan = plan(admin, audience="supplier", limits={"products": 5})

    visible = {p["id"] for p in a.get("/subscription-plans", params={"audience": "agency"}).json()}
    assert live["id"] in visible and draft["id"] not in visible and sup_plan["id"] not in visible

    # unknown limit keys, duplicate codes and stale versions are refused
    r = admin.post(
        "/admin/subscriptions/plans",
        json={
            **{k: draft[k] for k in ("audience", "name_fa", "period_months")},
            "code": "x-bad",
            "price_amount": 1,
            "limits": {"products": 1},
        },
    )
    assert r.status_code == 422
    r = admin.post(
        "/admin/subscriptions/plans",
        json={
            "code": live["code"],
            "audience": "agency",
            "name_fa": "تکراری",
            "price_amount": 1,
            "period_months": 1,
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_exists"
    r = admin.patch(
        f"/admin/subscriptions/plans/{live['id']}", json={"version": 999, "trial_days": 3}
    )
    assert r.status_code == 409
    r = admin.patch(
        f"/admin/subscriptions/plans/{live['id']}",
        json={"version": live["version"], "trial_days": 3},
    )
    assert r.status_code == 200 and r.json()["trial_days"] == 3

    # a draft plan cannot be subscribed to, nor a plan for the other audience
    for pid in (draft["id"], sup_plan["id"]):
        r = subscribe(a, pid)
        assert r.status_code == 404 and r.json()["error"]["code"] == "plan_not_found"

    # agencies and platform users without the plan permission cannot manage plans
    assert a.post("/admin/subscriptions/plans", json={}).status_code == 403
    support = platform_admin("platform_support")
    assert support.get("/admin/subscriptions/plans").status_code == 403


# ---------------------------------------------------------------- lifecycle


def test_paid_plan_wallet_payment_renewal_and_expiry(world: dict[str, Any]) -> None:
    admin, a = world["admin"], world["agency"]
    p = plan(admin)
    s = summary(a)
    assert s["subscription"] is None and s["entitled"] is False and s["enforcement"] is False

    r = subscribe(a, p["id"])
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["subscription"]["status"] == "incomplete" and s["entitled"] is False
    [inv] = s["open_invoices"]
    assert inv["number"].startswith("INV-") and inv["total"] == PRICE and inv["tax_amount"] == 0

    r = pay_invoice(a, inv["id"], "wallet")
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_funds"
    topup(a, PRICE + 1_000)
    r = pay_invoice(a, inv["id"], "wallet")
    assert r.status_code == 200, r.text
    assert r.json()["invoice"]["status"] == "paid"
    assert r.json()["invoice"]["payment_method"] == "wallet"
    r = pay_invoice(a, inv["id"], "wallet")
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_paid"
    assert wallet(a)["balance"] == 1_000
    assert platform(admin)["subscription_revenue"] == PRICE

    s = summary(a)
    sub_id = s["subscription"]["id"]
    assert s["subscription"]["status"] == "active" and s["entitled"] is True

    # period ends -> renewal invoice, past_due but still entitled during grace
    end_period(sub_id)
    s = summary(a)
    assert s["subscription"]["status"] == "past_due" and s["entitled"] is True
    [renewal] = s["open_invoices"]
    assert renewal["number"] != inv["number"]
    # refreshing again issues no second invoice
    assert len(summary(a)["open_invoices"]) == 1
    notes = a.get("/agencies/current/notifications").json()
    assert any(n["kind"] == "subscription.invoice" for n in notes["items"])

    # grace passes unpaid -> expired, invoice void, cannot be paid any more
    age_invoices(sub_id, get_settings().subscription_grace_days + 1)
    s = summary(a)
    assert s["subscription"]["status"] == "expired" and s["entitled"] is False
    assert s["open_invoices"] == []
    r = pay_invoice(a, renewal["id"], "wallet")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invoice_void"
    statuses = {
        i["number"]: i["status"]
        for i in a.get("/agencies/current/subscription/invoices").json()["items"]
    }
    assert statuses == {inv["number"]: "paid", renewal["number"]: "void"}

    # the tenant can subscribe again after expiry
    assert subscribe(a, p["id"]).json()["subscription"]["status"] == "incomplete"


def test_trial_once_then_invoice(world: dict[str, Any]) -> None:
    admin, a = world["admin"], world["agency"]
    p = plan(admin, trial_days=14)
    s = subscribe(a, p["id"]).json()
    assert s["subscription"]["status"] == "trialing" and s["entitled"] is True
    assert s["open_invoices"] == [] and s["subscription"]["trial_ends_at"]
    r = subscribe(a, p["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_subscribed"

    end_period(s["subscription"]["id"])
    s = summary(a)
    assert s["subscription"]["status"] == "past_due" and len(s["open_invoices"]) == 1

    # switching plans cancels the old one and voids its invoice; no second trial
    other = plan(admin, trial_days=30)
    s2 = subscribe(a, other["id"]).json()
    assert s2["subscription"]["status"] == "incomplete"
    assert s2["subscription"]["id"] != s["subscription"]["id"]
    invs = a.get("/agencies/current/subscription/invoices").json()["items"]
    assert sorted(i["status"] for i in invs) == ["open", "void"]


def test_free_plan_and_cancel_at_period_end(world: dict[str, Any]) -> None:
    admin, a = world["admin"], world["agency"]
    p = plan(admin, price_amount=0)
    s = subscribe(a, p["id"]).json()
    assert s["subscription"]["status"] == "active" and s["open_invoices"] == []
    [inv] = a.get("/agencies/current/subscription/invoices").json()["items"]
    assert inv["status"] == "paid" and inv["payment_method"] == "free"
    assert platform(admin).get("subscription_revenue", 0) == 0

    # free plans renew by themselves
    sub_id = s["subscription"]["id"]
    end_period(sub_id)
    s = summary(a)
    assert s["subscription"]["status"] == "active"
    assert a.get("/agencies/current/subscription/invoices").json()["total"] == 2

    r = a.post("/agencies/current/subscription/cancel")
    assert r.status_code == 200 and r.json()["subscription"]["cancel_at_period_end"] is True
    r = a.post("/agencies/current/subscription/cancel", params={"resume": "true"})
    assert r.json()["subscription"]["cancel_at_period_end"] is False
    a.post("/agencies/current/subscription/cancel")
    end_period(sub_id)
    s = summary(a)
    assert s["subscription"]["status"] == "cancelled" and s["entitled"] is False
    r = a.post("/agencies/current/subscription/cancel")
    assert r.status_code == 404


def test_cancel_incomplete_voids_invoice(world: dict[str, Any]) -> None:
    a = world["agency"]
    p = plan(world["admin"])
    inv = subscribe(a, p["id"]).json()["open_invoices"][0]
    s = a.post("/agencies/current/subscription/cancel").json()
    assert s["subscription"]["status"] == "cancelled" and s["open_invoices"] == []
    r = pay_invoice(a, inv["id"], "wallet")
    assert r.status_code == 409 and r.json()["error"]["code"] == "invoice_void"


def test_gateway_payment_is_idempotent(world: dict[str, Any]) -> None:
    admin, a = world["admin"], world["agency"]
    p = plan(admin)
    inv = subscribe(a, p["id"]).json()["open_invoices"][0]
    h = {**a.h(), **key()}
    url = f"/agencies/current/subscription/invoices/{inv['id']}/pay"
    r = a.post(url, json={"method": "gateway"}, headers=h)
    assert r.status_code == 201, r.text
    redirect = r.json()["redirect_url"]
    assert r.json()["invoice"]["status"] == "open"
    # same key replays the same payment
    r2 = a.post(url, json={"method": "gateway"}, headers=h)
    assert r2.status_code == 200 and r2.json()["redirect_url"] == redirect

    back = gateway(a.client, redirect)
    assert "/subscription?payment=" in back.headers["location"]
    again = a.client.get(
        f"{API}/payments/callback", params={"gateway_ref": ref_of(redirect)}, follow_redirects=False
    )
    assert again.status_code == 303
    s = summary(a)
    assert s["subscription"]["status"] == "active" and s["open_invoices"] == []
    books = platform(admin)
    assert books["subscription_revenue"] == PRICE and books["gateway_clearing"] == PRICE
    pays = a.get("/agencies/current/payments").json()["items"]
    assert [(x["purpose"], x["status"], x["subscription_invoice_id"]) for x in pays] == [
        ("subscription", "succeeded", inv["id"])
    ]


def test_second_gateway_payment_goes_to_wallet(world: dict[str, Any]) -> None:
    """Two checkouts opened for one invoice and both paid: the second is not lost."""
    admin, a = world["admin"], world["agency"]
    inv = subscribe(a, plan(admin)["id"]).json()["open_invoices"][0]
    urls = [pay_invoice(a, inv["id"], "gateway").json()["redirect_url"] for _ in range(2)]
    for u in urls:
        gateway(a.client, u)
    assert wallet(a)["balance"] == PRICE
    books = platform(admin)
    assert books["subscription_revenue"] == PRICE and books["gateway_clearing"] == 2 * PRICE


# ---------------------------------------------------------------- limits


def test_plan_limits_and_enforcement(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, a = world["admin"], world["agency"]

    def add_member() -> Any:
        return a.post(
            "/agencies/current/members",
            json={
                "mobile": "0913" + f"{uuid.uuid4().int % 10_000_000:07d}",
                "role_code": "agency_agent",
            },
        )

    # no subscription and enforcement off: nothing is blocked
    assert add_member().status_code == 201
    monkeypatch.setattr(get_settings(), "subscription_enforcement", True)
    r = add_member()
    assert r.status_code == 402 and r.json()["error"]["code"] == "subscription_required"
    assert summary(a)["enforcement"] is True

    p = plan(admin, price_amount=0, limits={"members": 3, "branches": 1})
    subscribe(a, p["id"])
    assert add_member().status_code == 201  # owner + 2 = 3
    r = add_member()
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_limit_reached"
    assert r.json()["error"]["details"] == {"limit": "members", "allowed": 3, "used": 3}
    usage = {u["key"]: (u["used"], u["limit"]) for u in summary(a)["usage"]}
    assert usage["members"] == (3, 3) and usage["branches"] == (1, 1)  # the head office
    assert usage["monthly_bookings"] == (0, None)
    r = a.post("/branches", json={"code": "ISF1", "name": "شعبه اصفهان", "province_code": "ISF"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_limit_reached"


def test_supplier_subscription_gateway_only(
    supplier_owner: Any, platform_admin: Any, agency_owner: Any
) -> None:
    admin = platform_admin()
    sup = verified_supplier(supplier_owner, admin)
    base = "/suppliers/current"
    agency_plan = plan(admin)
    p = plan(admin, audience="supplier", limits={"products": 0})
    assert subscribe(sup, agency_plan["id"], base).status_code == 404
    inv = subscribe(sup, p["id"], base).json()["open_invoices"][0]
    r = pay_invoice(sup, inv["id"], "wallet", base)
    assert r.status_code == 409 and r.json()["error"]["code"] == "wallet_unavailable"
    r = pay_invoice(sup, inv["id"], "gateway", base)
    assert r.status_code == 201, r.text
    back = gateway(sup.client, r.json()["redirect_url"])
    assert "/supplier/subscription?payment=" in back.headers["location"]
    s = summary(sup, base)
    assert s["subscription"]["status"] == "active"
    assert {u["key"] for u in s["usage"]} == {"members", "products"}

    # the agency side and other tenants never see the supplier's invoice
    other = verified_agency(agency_owner, admin)
    r = pay_invoice(other, inv["id"], "wallet")
    assert r.status_code == 404
    assert other.get("/agencies/current/subscription/invoices").json()["total"] == 0
    rows = admin.get("/admin/subscriptions").json()["items"]
    assert any(x["supplier_id"] == sup.supplier_id and x["status"] == "active" for x in rows)
    invs = admin.get("/admin/subscriptions/invoices", params={"status": "paid"}).json()
    assert invs["total"] == 1


def test_tenant_isolation_and_rls(world: dict[str, Any], agency_owner: Any, login: Any) -> None:
    admin, a = world["admin"], world["agency"]
    inv = subscribe(a, plan(admin)["id"]).json()["open_invoices"][0]
    b = verified_agency(agency_owner, admin)
    assert summary(b)["subscription"] is None
    assert pay_invoice(b, inv["id"], "wallet").status_code == 404
    assert pay_invoice(b, inv["id"], "gateway").status_code == 404

    # an agent (no subscription permission) can read but not change the subscription
    agent_mobile = "0913" + f"{uuid.uuid4().int % 10_000_000:07d}"
    a.post("/agencies/current/members", json={"mobile": agent_mobile, "role_code": "agency_agent"})
    agent = login(agent_mobile)
    agent.agency_id = a.agency_id
    assert agent.get("/agencies/current/subscription").status_code == 200
    assert agent.post("/agencies/current/subscription/cancel").status_code == 403

    # raw RLS: another agency's context sees no subscription rows
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.agency_id', :a, true)"), {"a": b.agency_id})
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": b.user_id})
            n = c.execute(text("SELECT count(*) FROM subscriptions")).scalar_one()
            m = c.execute(text("SELECT count(*) FROM subscription_invoices")).scalar_one()
            assert (n, m) == (0, 0)
            c.execute(text("SELECT set_config('app.agency_id', :a, true)"), {"a": a.agency_id})
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": a.user_id})
            assert c.execute(text("SELECT count(*) FROM subscription_invoices")).scalar_one() == 1
    finally:
        eng.dispose()


def test_run_subscriptions_cli(world: dict[str, Any]) -> None:
    a = world["agency"]
    s = subscribe(a, plan(world["admin"], price_amount=0)["id"]).json()
    end_period(s["subscription"]["id"])
    assert run_subscriptions() >= 0
    invs = a.get("/agencies/current/subscription/invoices").json()
    assert invs["total"] == 2
