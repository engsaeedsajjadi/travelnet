"""Finance (ADR-016): wallet top-ups, booking payments, recognition with commissions, refunds,
PSP settlements, supplier payouts, idempotency, concurrency, tenant isolation and the
append-only / balanced guarantees of the ledger."""

from __future__ import annotations

import threading
import uuid
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.main import create_app
from tests.conftest import API, APP_URL, Actor
from tests.test_bookings import B2B_UNIT, B2C_UNIT, body, book, product
from tests.test_marketplace import as_platform, verified_agency

PLATFORM_BPS = 800  # live_supplier's contract


@pytest.fixture
def world(agency_owner: Any, live_supplier: Any) -> dict[str, Any]:
    sup, admin = live_supplier()
    a = verified_agency(agency_owner, admin)
    return {"sup": sup, "admin": admin, "agency": a}


def key() -> dict[str, str]:
    return {"Idempotency-Key": uuid.uuid4().hex}


def ref_of(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def gateway(client: TestClient, redirect_url: str, outcome: str = "succeeded") -> Any:
    """Act as the payer on the sandbox page, then follow the browser back to the callback."""
    ref = ref_of(redirect_url)
    r = client.post(
        f"{API}/integrations/sandbox-payment/{ref}/complete",
        data={"outcome": outcome},
        follow_redirects=False,
    )
    assert r.status_code == 303, r.text
    assert f"gateway_ref={ref}" in r.headers["location"]
    r = client.get(f"{API}/payments/callback", params={"gateway_ref": ref}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def topup(a: Actor, amount: int) -> dict[str, Any]:
    r = a.post(
        "/agencies/current/wallet/topups", json={"amount": amount}, headers={**a.h(), **key()}
    )
    assert r.status_code == 201, r.text
    gateway(a.client, r.json()["redirect_url"])
    return dict(r.json()["payment"])


def pay(a: Actor, booking_id: str, method: str = "wallet") -> Any:
    return a.post(
        f"/agencies/current/bookings/{booking_id}/pay",
        json={"method": method},
        headers={**a.h(), **key()},
    )


def wallet(a: Actor) -> dict[str, Any]:
    return dict(a.get("/agencies/current/wallet").json())


def platform(admin: Actor) -> dict[str, int]:
    ov = admin.get("/admin/finance/overview").json()
    assert ov["balanced"] is True and ov["total_debit"] == ov["total_credit"]
    return {x["code"]: x["balance"] for x in ov["platform_accounts"]}


# ---------------------------------------------------------------- wallet


def test_topup_is_credited_once_and_pays_booking(world: dict[str, Any]) -> None:
    sup, a, admin = world["sup"], world["agency"], world["admin"]
    h = {**a.h(), **key()}
    r = a.post("/agencies/current/wallet/topups", json={"amount": 100_000_000}, headers=h)
    assert r.status_code == 201, r.text
    p = r.json()["payment"]
    assert p["status"] == "pending" and p["is_sandbox"] is True and p["purpose"] == "wallet_topup"
    assert "/integrations/sandbox-payment/" in r.json()["redirect_url"]
    # nothing is credited before the gateway confirms
    assert wallet(a)["balance"] == 0
    # same key replays the same payment; a different amount with it is refused
    r2 = a.post("/agencies/current/wallet/topups", json={"amount": 100_000_000}, headers=h)
    assert r2.status_code == 200 and r2.json()["payment"]["id"] == p["id"]
    r3 = a.post("/agencies/current/wallet/topups", json={"amount": 5}, headers=h)
    assert r3.status_code == 409 and r3.json()["error"]["code"] == "idempotency_conflict"

    back = gateway(a.client, r.json()["redirect_url"])
    assert back.headers["location"].endswith(f"/finance?payment={p['id']}")
    # the browser (or an attacker) replaying the callback does not credit twice
    ref = ref_of(r.json()["redirect_url"])
    again = a.client.get(
        f"{API}/payments/callback", params={"gateway_ref": ref}, follow_redirects=False
    )
    assert again.status_code == 303
    w = wallet(a)
    assert (w["balance"], w["available"], w["credit_limit"]) == (100_000_000, 100_000_000, 0)
    pays = a.get("/agencies/current/payments").json()
    assert pays["total"] == 1 and pays["items"][0]["status"] == "succeeded"
    assert pays["items"][0]["tracking_code"]

    pid, _ = product(sup, admin)
    b = book(a, body(pid)).json()
    assert b["payment_status"] == "unpaid" and b["status"] == "confirmed"
    r = pay(a, b["id"])
    assert r.status_code == 200, r.text
    paid = r.json()["booking"]
    assert paid["payment_status"] == "paid" and paid["payment_method"] == "wallet"
    assert paid["paid_amount"] == B2B_UNIT and paid["status"] == "confirmed"
    assert wallet(a)["balance"] == 100_000_000 - B2B_UNIT
    # paying twice is refused
    r = pay(a, b["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_paid"

    # confirmed + paid -> recognised: supplier net and platform commission
    commission = B2B_UNIT * PLATFORM_BPS // 10_000
    pos = sup.get("/suppliers/current/finance").json()
    assert pos["balance"] == B2B_UNIT - commission
    assert pos["not_yet_due"] == B2B_UNIT - commission and pos["available"] == 0
    lines = sup.get("/suppliers/current/finance/transactions").json()
    assert lines["total"] == 1 and lines["items"][0]["kind"] == "recognition"
    books = platform(admin)
    assert books["commission_revenue"] == commission
    assert books["unearned"] == 0 and books["gateway_clearing"] == 100_000_000
    stmt = a.get("/agencies/current/wallet/transactions").json()
    assert [x["kind"] for x in stmt["items"]] == ["booking_payment", "wallet_topup"]
    assert [x["amount"] for x in stmt["items"]] == [-B2B_UNIT, 100_000_000]
    entries = admin.get("/admin/finance/entries").json()
    assert entries["total"] == 3
    for e in entries["items"]:
        assert sum(x["debit"] for x in e["lines"]) == sum(x["credit"] for x in e["lines"])


def test_insufficient_funds_then_credit_limit(world: dict[str, Any]) -> None:
    a, admin = world["agency"], world["admin"]
    pid, _ = product(world["sup"], admin)
    b = book(a, body(pid)).json()
    r = pay(a, b["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "insufficient_funds"
    assert a.get(f"/agencies/current/bookings/{b['id']}").json()["payment_status"] == "unpaid"
    # agencies cannot raise their own limit
    r = a.client.put(
        f"{API}/admin/finance/agencies/{a.agency_id}/credit-limit",
        json={"credit_limit": 50_000_000, "reason": "اعتبار"},
        headers=a.h(),
    )
    assert r.status_code == 403
    r = admin.client.put(
        f"{API}/admin/finance/agencies/{a.agency_id}/credit-limit",
        json={"credit_limit": 50_000_000, "reason": "قرارداد اعتباری"},
        headers=admin.h(),
    )
    assert r.status_code == 200, r.text
    assert r.json()["available"] == 50_000_000
    assert pay(a, b["id"]).status_code == 200
    w = wallet(a)
    assert (w["balance"], w["available"]) == (-B2B_UNIT, 50_000_000 - B2B_UNIT)
    # lowering the limit stops new spending but does not erase the debt
    r = admin.client.put(
        f"{API}/admin/finance/agencies/{a.agency_id}/credit-limit",
        json={"credit_limit": 0, "reason": "لغو اعتبار"},
        headers=admin.h(),
    )
    assert r.status_code == 200 and r.json()["available"] == -B2B_UNIT


def test_concurrent_wallet_payments_spend_once(world: dict[str, Any]) -> None:
    a = world["agency"]
    pid, _ = product(world["sup"], world["admin"])
    topup(a, B2B_UNIT)
    ids = [book(a, body(pid, n=1)).json()["id"] for _ in range(4)]
    barrier = threading.Barrier(len(ids))
    codes: list[int] = []
    lock = threading.Lock()

    def worker(bid: str) -> None:
        with TestClient(create_app()) as c:
            barrier.wait()
            r = c.post(
                f"{API}/agencies/current/bookings/{bid}/pay",
                json={"method": "wallet"},
                headers={**a.h(), **key()},
            )
            with lock:
                codes.append(r.status_code)

    threads = [threading.Thread(target=worker, args=(i,)) for i in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409, 409, 409]
    assert wallet(a)["balance"] == 0


# ---------------------------------------------------------------- gateway & commissions


def test_gateway_payment_supplier_confirm_commissions_and_cancel(world: dict[str, Any]) -> None:
    sup, a, admin = world["sup"], world["agency"], world["admin"]
    r = a.post("/marketplace/partnerships", json={"supplier_id": sup.supplier_id})
    assert r.status_code == 201, r.text
    r = sup.post(
        f"/suppliers/current/partnerships/{r.json()['id']}/accept", json={"commission_bps": 350}
    )
    assert r.status_code == 200, r.text

    pid, _ = product(sup, admin, booking_mode="request")
    b = book(a, body(pid, units=2)).json()
    total = 2 * B2B_UNIT
    assert b["status"] == "pending_supplier" and b["total_amount"] == total

    r = pay(a, b["id"], "gateway")
    assert r.status_code == 201, r.text
    assert r.json()["payment"]["purpose"] == "booking" and r.json()["booking"] is None
    back = gateway(a.client, r.json()["redirect_url"])
    assert back.headers["location"].endswith(
        f"/bookings/{b['id']}?payment={r.json()['payment']['id']}"
    )
    paid = a.get(f"/agencies/current/bookings/{b['id']}").json()
    # paying never confirms a booking
    assert paid["status"] == "pending_supplier" and paid["payment_status"] == "paid"
    assert paid["payment_method"] == "gateway" and paid["agency_commission"] is None
    assert platform(admin)["unearned"] == total
    assert sup.get("/suppliers/current/finance").json()["balance"] == 0

    r = sup.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code == 200, r.text
    platform_part = total * PLATFORM_BPS // 10_000
    agency_part = total * 350 // 10_000
    net = total - platform_part - agency_part
    c = a.get(f"/agencies/current/bookings/{b['id']}").json()
    assert c["status"] == "confirmed" and c["agency_commission"] == agency_part
    assert wallet(a)["balance"] == agency_part
    assert sup.get("/suppliers/current/finance").json()["balance"] == net
    books = platform(admin)
    assert books["unearned"] == 0 and books["commission_revenue"] == platform_part

    # cancel 30 days out: 10% penalty; the rest goes back to the wallet and every share is
    # reversed in proportion
    r = a.post(f"/agencies/current/bookings/{b['id']}/cancel", json={"reason": "انصراف"})
    assert r.status_code == 200, r.text
    penalty = total // 10
    refund = total - penalty
    x = r.json()
    assert x["cancellation_penalty"] == penalty and x["refunded_amount"] == refund
    assert x["payment_status"] == "partially_refunded"
    platform_back = platform_part * refund // total
    agency_back = agency_part * refund // total
    supplier_back = refund - platform_back - agency_back
    assert wallet(a)["balance"] == agency_part + refund - agency_back
    assert sup.get("/suppliers/current/finance").json()["balance"] == net - supplier_back
    books = platform(admin)
    assert books["commission_revenue"] == platform_part - platform_back
    assert books["unearned"] == 0 and books["gateway_clearing"] == total
    # nothing more to pay or refund
    assert pay(a, b["id"]).status_code == 409


def test_failed_gateway_payment_leaves_booking_unpaid(world: dict[str, Any]) -> None:
    a = world["agency"]
    pid, _ = product(world["sup"], world["admin"])
    b = book(a, body(pid)).json()
    r = pay(a, b["id"], "gateway")
    gateway(a.client, r.json()["redirect_url"], outcome="failed")
    p = a.get("/agencies/current/payments").json()["items"][0]
    assert p["status"] == "failed" and p["failure_reason"]
    assert a.get(f"/agencies/current/bookings/{b['id']}").json()["payment_status"] == "unpaid"
    # the agency may try again
    r = pay(a, b["id"], "gateway")
    assert r.status_code == 201
    gateway(a.client, r.json()["redirect_url"], outcome="cancelled")
    statuses = sorted(x["status"] for x in a.get("/agencies/current/payments").json()["items"])
    assert statuses == ["cancelled", "failed"]
    assert a.get(f"/agencies/current/bookings/{b['id']}").json()["payment_status"] == "unpaid"


def test_supplier_reject_returns_payment_to_wallet(world: dict[str, Any]) -> None:
    sup, a, admin = world["sup"], world["agency"], world["admin"]
    topup(a, B2B_UNIT)
    pid, _ = product(sup, admin, booking_mode="request")
    b = book(a, body(pid)).json()
    assert pay(a, b["id"]).status_code == 200
    assert wallet(a)["balance"] == 0
    r = sup.post(f"/suppliers/current/bookings/{b['id']}/reject", json={"reason": "اتاق پر است"})
    assert r.status_code == 200, r.text
    x = a.get(f"/agencies/current/bookings/{b['id']}").json()
    assert x["payment_status"] == "refunded" and x["refunded_amount"] == B2B_UNIT
    assert wallet(a)["balance"] == B2B_UNIT
    assert platform(admin)["unearned"] == 0
    assert sup.get("/suppliers/current/finance").json()["balance"] == 0


def test_overpayment_is_credited_to_wallet(world: dict[str, Any]) -> None:
    a, admin = world["agency"], world["admin"]
    pid, _ = product(world["sup"], admin)
    b = book(a, body(pid)).json()
    online = pay(a, b["id"], "gateway").json()
    topup(a, B2B_UNIT)
    assert pay(a, b["id"]).status_code == 200
    assert wallet(a)["balance"] == 0
    # the payer finishes the old gateway payment after the booking was already paid
    gateway(a.client, online["redirect_url"])
    x = a.get(f"/agencies/current/bookings/{b['id']}").json()
    assert x["paid_amount"] == B2B_UNIT and x["payment_method"] == "wallet"
    assert wallet(a)["balance"] == B2B_UNIT
    refunds = admin.get("/admin/finance/refunds").json()
    assert refunds["total"] == 1 and refunds["items"][0]["method"] == "wallet"
    assert platform(admin)["gateway_clearing"] == 2 * B2B_UNIT


# ---------------------------------------------------------------- B2C


def test_b2c_gateway_payment_and_refund(world: dict[str, Any], login: Any) -> None:
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin)
    cust = login()
    b = book(cust, body(pid, n=1), path="/me/bookings").json()
    assert b["total_amount"] == B2C_UNIT
    # wallets are B2B only; another customer can not pay this booking
    other = login()
    r = other.post(f"/me/bookings/{b['id']}/pay", headers={**other.h(), **key()})
    assert r.status_code == 404
    r = cust.post(f"/me/bookings/{b['id']}/pay", headers={**cust.h(), **key()})
    assert r.status_code == 201, r.text
    back = gateway(cust.client, r.json()["redirect_url"])
    assert f"/account/bookings/{b['id']}?payment=" in back.headers["location"]
    assert cust.get("/me/payments").json()["total"] == 1
    assert other.get("/me/payments").json()["total"] == 0
    x = cust.get(f"/me/bookings/{b['id']}").json()
    assert x["payment_status"] == "paid" and x["status"] == "confirmed"

    r = cust.post(f"/me/bookings/{b['id']}/cancel", json={"reason": "تغییر برنامه"})
    assert r.status_code == 200, r.text
    refund = B2C_UNIT - B2C_UNIT // 10
    assert r.json()["refunded_amount"] == refund
    pending = admin.get("/admin/finance/refunds", params={"status": "pending"}).json()
    assert pending["total"] == 1 and pending["items"][0]["amount"] == refund
    assert platform(admin)["refunds_payable"] == refund
    assert admin.get("/admin/finance/overview").json()["refunds_pending"] == 1

    from app.cli import process_refunds  # noqa: PLC0415

    assert process_refunds() == (1, 0)
    assert process_refunds() == (0, 0)
    done = admin.get("/admin/finance/refunds").json()["items"][0]
    assert done["status"] == "succeeded" and done["tracking_code"].startswith("SBX-RFD-")
    books = platform(admin)
    assert books["refunds_payable"] == 0 and books["gateway_clearing"] == B2C_UNIT - refund
    # processing a finished refund again does nothing
    r = admin.post(f"/admin/finance/refunds/{done['id']}/process")
    assert r.status_code == 200 and r.json()["status"] == "succeeded"


# ---------------------------------------------------------------- settlements & payouts


def test_psp_settlement_and_supplier_payout(world: dict[str, Any]) -> None:
    sup, a, admin = world["sup"], world["agency"], world["admin"]
    today = date.today()
    pid, _ = product(sup, admin, day=today)
    topup(a, 100_000_000)
    b = book(a, body(pid, day=today)).json()
    assert pay(a, b["id"]).status_code == 200
    net = B2B_UNIT - B2B_UNIT * PLATFORM_BPS // 10_000
    pos = sup.get("/suppliers/current/finance").json()
    assert pos["balance"] == net and pos["available"] == 0

    # PSP settlement can not exceed what the gateway owes
    s = {"amount": 100_000_001, "bank_reference": "PSP-0001", "settled_on": str(today)}
    r = admin.post("/admin/finance/psp-settlements", json=s)
    assert r.status_code == 409 and r.json()["error"]["code"] == "exceeds_balance"
    s["amount"] = 100_000_000
    r = admin.post("/admin/finance/psp-settlements", json=s)
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "psp_settlement"
    r = admin.post("/admin/finance/psp-settlements", json={**s, "amount": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_reference"

    payout = {
        "supplier_id": sup.supplier_id,
        "amount": 10_000_000,
        "bank_reference": "SATNA-1001",
        "paid_on": str(today),
    }
    # not due yet (settlement days after the service date)
    r = admin.post("/admin/finance/payouts", json=payout)
    assert r.status_code == 409 and r.json()["error"]["code"] == "exceeds_balance"
    as_platform("UPDATE bookings SET settlement_days = 0 WHERE id = :id", id=b["id"])
    pos = sup.get("/suppliers/current/finance").json()
    assert pos["available"] == net and pos["not_yet_due"] == 0
    r = admin.post("/admin/finance/payouts", json={**payout, "amount": net + 1})
    assert r.status_code == 409
    r = admin.post("/admin/finance/payouts", json=payout)
    assert r.status_code == 201, r.text
    r = admin.post("/admin/finance/payouts", json={**payout, "amount": 1})
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_reference"

    pos = sup.get("/suppliers/current/finance").json()
    assert pos["balance"] == net - 10_000_000 and pos["paid_out"] == 10_000_000
    assert sup.get("/suppliers/current/payouts").json()["total"] == 1
    note = sup.get("/suppliers/current/notifications").json()["items"][0]
    assert note["kind"] == "finance.payout"
    books = platform(admin)
    assert books["bank"] == 100_000_000 - 10_000_000 and books["gateway_clearing"] == 0
    rows = admin.get("/admin/finance/suppliers").json()
    row = next(x for x in rows if x["supplier_id"] == sup.supplier_id)
    assert row["balance"] == net - 10_000_000


# ---------------------------------------------------------------- access & integrity


def test_finance_tenant_isolation_and_rbac(
    world: dict[str, Any], agency_owner: Any, supplier_owner: Any, login: Any
) -> None:
    sup, a, admin = world["sup"], world["agency"], world["admin"]
    topup(a, 10_000_000)
    pid, _ = product(sup, admin)
    b = book(a, body(pid)).json()
    other = verified_agency(agency_owner, admin)
    assert other.get("/agencies/current/payments").json()["total"] == 0
    assert other.get("/agencies/current/wallet").json()["balance"] == 0
    assert other.get("/agencies/current/wallet/transactions").json()["total"] == 0
    pay_id = a.get("/agencies/current/payments").json()["items"][0]["id"]
    assert other.post(f"/agencies/current/payments/{pay_id}/verify").status_code == 404
    assert pay(other, b["id"]).status_code == 404
    # suppliers only see their own position
    assert sup.get("/admin/finance/overview").status_code == 403
    assert a.get("/admin/finance/overview").status_code == 403

    # an agent may pay bookings but not top up the wallet
    agent = login()
    r = a.post(
        "/agencies/current/members", json={"mobile": agent.mobile, "role_code": "agency_agent"}
    )
    assert r.status_code == 201, r.text
    agent.agency_id = a.agency_id
    r = agent.post(
        "/agencies/current/wallet/topups", json={"amount": 1000}, headers={**agent.h(), **key()}
    )
    assert r.status_code == 403
    # a supplier operator can not read finance
    op = login()
    r = sup.post(
        "/suppliers/current/members", json={"mobile": op.mobile, "role_code": "supplier_operator"}
    )
    assert r.status_code == 201, r.text
    op.supplier_id = sup.supplier_id
    assert op.get("/suppliers/current/finance").status_code == 403

    # raw RLS: another agency's context sees none of the first agency's money
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.agency_id', :a, true)"), {"a": other.agency_id})
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": other.user_id})
            n = c.execute(
                text("SELECT count(*) FROM ledger_accounts WHERE agency_id = :a"),
                {"a": a.agency_id},
            ).scalar_one()
            assert n == 0
            assert c.execute(text("SELECT count(*) FROM journal_lines")).scalar_one() == 0
            assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 0
    finally:
        eng.dispose()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE journal_lines SET credit = credit + 1",
        "DELETE FROM journal_entries",
        "UPDATE ledger_accounts SET code = code || 'x'",
        "DELETE FROM payments",
    ],
)
def test_ledger_is_append_only(world: dict[str, Any], sql: str) -> None:
    topup(world["agency"], 10_000_000)
    with pytest.raises(DBAPIError, match="permission denied"):
        as_platform(sql)


def test_unbalanced_or_overdrawn_entries_are_rejected(world: dict[str, Any]) -> None:
    a = world["agency"]
    topup(a, 10_000_000)
    eng = create_engine(APP_URL)
    try:
        with eng.connect() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', false)"))
            accounts: dict[str, Any] = dict(
                c.execute(text("SELECT code, id FROM ledger_accounts")).all()
            )
            c.commit()
            wallet_id = accounts[f"agency:{a.agency_id}:wallet:IRR"]
            bank_id = accounts.get("platform:bank:IRR") or accounts["platform:gateway_clearing:IRR"]

            def entry(lines: list[tuple[Any, int, int]]) -> None:
                eid = uuid.uuid4()
                with c.begin():
                    c.execute(
                        text(
                            "INSERT INTO journal_entries (id, reference, kind, source_key,"
                            " currency, memo) VALUES (:id, :r, 'wallet_topup', :k, 'IRR', 't')"
                        ),
                        {"id": eid, "r": "JE-T" + eid.hex[:8], "k": eid.hex},
                    )
                    for acc, d, cr in lines:
                        c.execute(
                            text(
                                "INSERT INTO journal_lines (id, entry_id, account_id, debit,"
                                " credit) VALUES (:id, :e, :a, :d, :c)"
                            ),
                            {"id": uuid.uuid4(), "e": eid, "a": acc, "d": d, "c": cr},
                        )

            with pytest.raises(DBAPIError, match="unbalanced journal entry"):
                entry([(bank_id, 100, 0)])
            # a wallet can not go below zero (no credit limit)
            with pytest.raises(DBAPIError, match="insufficient funds"):
                entry([(wallet_id, 10_000_001, 0), (bank_id, 0, 10_000_001)])
            entry([(wallet_id, 10_000_000, 0), (bank_id, 0, 10_000_000)])
    finally:
        eng.dispose()
    assert wallet(a)["balance"] == 0
