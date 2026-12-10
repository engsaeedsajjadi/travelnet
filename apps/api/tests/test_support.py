"""Support tickets (agency, supplier and customer requesters, internal notes, SLA, attachments)
and booking disputes (buyer opens, supplier responds, platform decides; a refund is borne by
the supplier and reaches the buyer's wallet or the gateway refund queue)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import create_engine, text

from app.cli import process_refunds
from tests.conftest import APP_URL, Actor
from tests.test_bookings import B2B_UNIT, B2C_UNIT, body, book, product
from tests.test_finance import PLATFORM_BPS, gateway, key, pay, platform, topup, wallet
from tests.test_marketplace import verified_agency

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
TICKETS = "/support/tickets"


def open_ticket(a: Actor, base: str, file: bool = False, **kw: Any) -> Any:
    data = {"subject": "مشکل در پرداخت", "category": "payment", "body": "پرداخت انجام نشد", **kw}
    files = {"file": ("receipt.pdf", PDF, "application/pdf")} if file else None
    return a.post(f"{base}{TICKETS}", data=data, files=files)


@pytest.fixture
def world(agency_owner: Any, live_supplier: Any, platform_admin: Any) -> dict[str, Any]:
    sup, admin = live_supplier()
    return {
        "sup": sup,
        "admin": admin,
        "agency": verified_agency(agency_owner, admin),
        "support": platform_admin("platform_support"),
    }


# ---------------------------------------------------------------- tickets


def test_ticket_flow_internal_notes_and_attachment(world: dict[str, Any]) -> None:
    a, staff = world["agency"], world["support"]
    base = "/agencies/current"
    r = open_ticket(a, base, file=True, priority="urgent")
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["status"] == "open" and t["requester_side"] == "agency"
    assert t["reference"] and t["sla_state"] == "ok"
    [m] = t["messages"]
    assert m["file_name"] == "receipt.pdf" and m["author_side"] == "requester"
    r = a.get(f"{base}{TICKETS}/{t['id']}/messages/{m['id']}/attachment")
    assert r.status_code == 200 and r.content == PDF

    queue = staff.get(f"/admin{TICKETS}", params={"priority": "urgent"}).json()
    assert [x["id"] for x in queue["items"]] == [t["id"]]
    assert staff.get(f"/admin{TICKETS}/{t['id']}/messages/{m['id']}/attachment").content == PDF

    r = staff.post(
        f"/admin{TICKETS}/{t['id']}/messages", data={"body": "یادداشت داخلی", "internal": "true"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "open" and r.json()["first_responded_at"] is None
    r = staff.post(f"/admin{TICKETS}/{t['id']}/messages", data={"body": "در حال بررسی است"})
    d = r.json()
    assert d["status"] == "awaiting_requester" and d["first_responded_at"]
    assert d["assigned_to"] == staff.user_id
    assert [x["internal"] for x in d["messages"]] == [False, True, False]

    # the requester never sees the internal note, nor staff names
    mine = a.get(f"{base}{TICKETS}/{t['id']}").json()
    assert [x["body"] for x in mine["messages"]] == ["پرداخت انجام نشد", "در حال بررسی است"]
    assert mine["messages"][1]["author_name"] is None

    r = a.post(f"{base}{TICKETS}/{t['id']}/messages", data={"body": "ممنون، حل شد"})
    assert r.json()["status"] == "open"
    r = staff.patch(f"/admin{TICKETS}/{t['id']}", json={"version": 0, "status": "resolved"})
    assert r.status_code == 409
    cur = staff.get(f"/admin{TICKETS}/{t['id']}").json()
    r = staff.patch(
        f"/admin{TICKETS}/{t['id']}", json={"version": cur["version"], "status": "resolved"}
    )
    assert r.status_code == 200 and r.json()["resolved_at"]
    # a reply reopens a resolved ticket; a closed one stays closed
    assert (
        a.post(f"{base}{TICKETS}/{t['id']}/messages", data={"body": "باز هم"}).json()["status"]
        == "open"
    )
    assert a.post(f"{base}{TICKETS}/{t['id']}/close").json()["status"] == "closed"
    r = a.post(f"{base}{TICKETS}/{t['id']}/messages", data={"body": "دوباره"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ticket_closed"


def test_sla_and_priority(world: dict[str, Any]) -> None:
    a, staff = world["agency"], world["support"]
    t = open_ticket(a, "/agencies/current", priority="low").json()
    created = datetime.fromisoformat(t["created_at"])
    due = datetime.fromisoformat(t["first_response_due_at"])
    assert round((due - created).total_seconds() / 3600) == 24
    r = staff.patch(
        f"/admin{TICKETS}/{t['id']}", json={"version": t["version"], "priority": "urgent"}
    )
    assert r.status_code == 200
    due = datetime.fromisoformat(r.json()["first_response_due_at"])
    assert round((due - created).total_seconds() / 3600) == 1

    # overdue tickets are flagged
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            c.execute(
                text(
                    "UPDATE support_tickets SET first_response_due_at = now() - interval '1 hour'"
                    " WHERE id = :i"
                ),
                {"i": t["id"]},
            )
    finally:
        eng.dispose()
    assert staff.get(f"/admin{TICKETS}/{t['id']}").json()["sla_state"] == "breached"


def test_supplier_and_customer_tickets_and_isolation(
    world: dict[str, Any], agency_owner: Any, login: Any
) -> None:
    a, sup, staff = world["agency"], world["sup"], world["support"]
    ta = open_ticket(a, "/agencies/current").json()
    ts = open_ticket(sup, "/suppliers/current", category="technical").json()
    cust = login()
    tc = open_ticket(cust, "/me", category="booking").json()
    assert (ts["requester_side"], tc["requester_side"]) == ("supplier", "customer")
    assert staff.get(f"/admin{TICKETS}").json()["total"] == 3

    other = agency_owner()
    stranger = login()
    for r in (
        other.get(f"/agencies/current{TICKETS}/{ta['id']}"),
        other.post(f"/agencies/current{TICKETS}/{ta['id']}/messages", data={"body": "x"}),
        stranger.get(f"/me{TICKETS}/{tc['id']}"),
        cust.get(f"/me{TICKETS}/{ta['id']}"),
    ):
        assert r.status_code == 404, r.text
    assert other.get(f"/agencies/current{TICKETS}").json()["total"] == 0
    assert cust.get(f"/me{TICKETS}").json()["total"] == 1
    # requesters can not reach the staff queue
    assert a.get(f"/admin{TICKETS}").status_code == 403
    # a booking reference must belong to the requester
    r = open_ticket(other, "/agencies/current", booking_id=ta["id"])
    assert r.status_code == 404

    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": stranger.user_id})
            assert c.execute(text("SELECT count(*) FROM support_tickets")).scalar_one() == 0
            assert c.execute(text("SELECT count(*) FROM support_messages")).scalar_one() == 0
    finally:
        eng.dispose()


# ---------------------------------------------------------------- disputes


def paid_b2b_booking(w: dict[str, Any]) -> dict[str, Any]:
    a = w["agency"]
    pid, _ = product(w["sup"], w["admin"])
    topup(a, B2B_UNIT)
    b = book(a, body(pid)).json()
    assert pay(a, b["id"]).status_code == 200
    return dict(b)


def test_b2b_dispute_refund_is_borne_by_supplier(world: dict[str, Any]) -> None:
    a, sup, admin = world["agency"], world["sup"], world["admin"]
    b = paid_b2b_booking(world)
    net = B2B_UNIT - B2B_UNIT * PLATFORM_BPS // 10_000
    assert sup.get("/suppliers/current/finance").json()["balance"] == net
    base = f"/agencies/current/bookings/{b['id']}/disputes"

    r = a.post(
        base,
        json={
            "reason": "quality",
            "description": "اتاق با توضیحات تطابق نداشت",
            "claimed_amount": B2B_UNIT + 1,
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "exceeds_balance"
    r = a.post(
        base,
        json={
            "reason": "quality",
            "description": "اتاق با توضیحات تطابق نداشت",
            "claimed_amount": 5_000_000,
        },
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["status"] == "open" and d["refundable"] == B2B_UNIT
    r = a.post(
        base,
        json={"reason": "other", "description": "اعتراض دوم برای همین رزرو", "claimed_amount": 1},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "dispute_exists"

    # the supplier sees it, responds and adds evidence; it can not open or withdraw
    sd = sup.get("/suppliers/current/disputes").json()
    assert [x["id"] for x in sd["items"]] == [d["id"]]
    r = sup.post(
        f"/suppliers/current/disputes/{d['id']}/response", json={"response": "اتاق طبق قرارداد بود"}
    )
    assert r.status_code == 200 and r.json()["supplier_response"] == "اتاق طبق قرارداد بود"
    r = sup.post(
        f"/suppliers/current/disputes/{d['id']}/evidence",
        data={"note": "عکس اتاق"},
        files={"file": ("room.pdf", PDF, "application/pdf")},
    )
    assert r.status_code == 201
    ev = r.json()
    assert a.get(f"/agencies/current/disputes/{d['id']}/evidence/{ev['id']}").content == PDF
    assert sup.post(f"/suppliers/current/disputes/{d['id']}/withdraw").status_code in (
        403,
        404,
        405,
    )

    # agency staff without disputes permission is refused; platform decides
    support = world["support"]
    assert support.get("/admin/disputes").status_code == 403
    fin = admin  # super admin holds ADMIN_DISPUTES_MANAGE
    r = fin.post(f"/admin/disputes/{d['id']}/review")
    assert r.status_code == 200 and r.json()["status"] == "under_review"
    cur = fin.get(f"/admin/disputes/{d['id']}").json()
    assert len(cur["evidence"]) == 1
    r = fin.post(
        f"/admin/disputes/{d['id']}/decision",
        json={
            "version": cur["version"],
            "outcome": "refund",
            "amount": B2B_UNIT + 1,
            "note": "بیش از حد",
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "exceeds_balance"
    before = wallet(a)["balance"]
    r = fin.post(
        f"/admin/disputes/{d['id']}/decision",
        json={
            "version": cur["version"],
            "outcome": "refund",
            "amount": 4_000_000,
            "note": "بخشی از ادعا پذیرفته شد",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "resolved" and r.json()["decision_amount"] == 4_000_000
    assert wallet(a)["balance"] == before + 4_000_000
    assert sup.get("/suppliers/current/finance").json()["balance"] == net - 4_000_000
    x = a.get(f"/agencies/current/bookings/{b['id']}").json()
    assert x["payment_status"] == "partially_refunded" and x["refunded_amount"] == 4_000_000
    platform(admin)  # still balanced
    # deciding twice is refused; a new dispute may be opened for what is left
    r = fin.post(
        f"/admin/disputes/{d['id']}/decision",
        json={"version": r.json()["version"], "outcome": "rejected", "note": "دوباره"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "dispute_closed"
    r = a.post(
        base,
        json={"reason": "other", "description": "اعتراض جدید پس از رأی", "claimed_amount": 1_000},
    )
    assert r.status_code == 201


def test_reject_withdraw_and_not_disputable(world: dict[str, Any], agency_owner: Any) -> None:
    a, admin = world["agency"], world["admin"]
    pid, _ = product(world["sup"], admin)
    unpaid = book(a, body(pid)).json()
    r = a.post(
        f"/agencies/current/bookings/{unpaid['id']}/disputes",
        json={"reason": "other", "description": "پرداخت نشده ولی اعتراض", "claimed_amount": 1},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_disputable"

    b = paid_b2b_booking(world)
    base = f"/agencies/current/bookings/{b['id']}/disputes"
    payload = {
        "reason": "service_not_provided",
        "description": "ترانسفر فرودگاه انجام نشد",
        "claimed_amount": 1_000_000,
    }
    d = a.post(base, json=payload).json()
    # another agency cannot see, withdraw or dispute it
    other = verified_agency(agency_owner, admin)
    assert other.get(f"/agencies/current/disputes/{d['id']}").status_code == 404
    assert other.post(f"/agencies/current/disputes/{d['id']}/withdraw").status_code == 404
    assert other.post(base, json=payload).status_code == 404

    r = a.post(f"/agencies/current/disputes/{d['id']}/withdraw")
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"
    r = a.post(f"/agencies/current/disputes/{d['id']}/evidence", data={"note": "دیر"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "dispute_closed"

    d2 = a.post(base, json=payload).json()
    r = admin.post(
        f"/admin/disputes/{d2['id']}/decision",
        json={"version": d2["version"], "outcome": "rejected", "note": "مدارک کافی نیست"},
    )
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert a.get(f"/agencies/current/bookings/{b['id']}").json()["refunded_amount"] == 0
    assert admin.get("/admin/disputes", params={"status": "active"}).json()["total"] == 0


def test_b2c_dispute_refund_goes_to_gateway_queue(world: dict[str, Any], login: Any) -> None:
    sup, admin = world["sup"], world["admin"]
    pid, _ = product(sup, admin)
    cust = login()
    b = book(cust, body(pid, n=1), path="/me/bookings").json()
    r = cust.post(f"/me/bookings/{b['id']}/pay", headers={**cust.h(), **key()})
    gateway(cust.client, r.json()["redirect_url"])
    r = cust.post(
        f"/me/bookings/{b['id']}/disputes",
        json={
            "reason": "overcharge",
            "description": "هزینه اضافه دریافت شد",
            "claimed_amount": B2C_UNIT,
        },
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert cust.get("/me/disputes").json()["total"] == 1
    assert login().get(f"/me/disputes/{d['id']}").status_code == 404

    r = admin.post(
        f"/admin/disputes/{d['id']}/decision",
        json={
            "version": d["version"],
            "outcome": "refund",
            "amount": B2C_UNIT,
            "note": "کل مبلغ بازگردانده شود",
        },
    )
    assert r.status_code == 200, r.text
    x = cust.get(f"/me/bookings/{b['id']}").json()
    assert x["payment_status"] == "refunded"
    pending = admin.get("/admin/finance/refunds", params={"status": "pending"}).json()
    assert pending["total"] == 1 and pending["items"][0]["amount"] == B2C_UNIT
    assert platform(admin)["refunds_payable"] == B2C_UNIT
    assert process_refunds() == (1, 0)
    assert platform(admin)["refunds_payable"] == 0
    # nothing left to dispute
    r = cust.post(
        f"/me/bookings/{b['id']}/disputes",
        json={
            "reason": "other",
            "description": "اعتراض دوباره پس از بازپرداخت",
            "claimed_amount": 1,
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_disputable"


def test_dispute_rls(world: dict[str, Any], agency_owner: Any) -> None:
    a, sup = world["agency"], world["sup"]
    b = paid_b2b_booking(world)
    a.post(
        f"/agencies/current/bookings/{b['id']}/disputes",
        json={"reason": "quality", "description": "کیفیت خدمات پایین بود", "claimed_amount": 1_000},
    )
    other = agency_owner()
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.agency_id', :a, true)"), {"a": other.agency_id})
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": other.user_id})
            assert c.execute(text("SELECT count(*) FROM disputes")).scalar_one() == 0
            c.execute(text("SELECT set_config('app.agency_id', '', true)"))
            c.execute(
                text("SELECT set_config('app.supplier_id', :s, true)"), {"s": sup.supplier_id}
            )
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": sup.user_id})
            assert c.execute(text("SELECT count(*) FROM disputes")).scalar_one() == 1
    finally:
        eng.dispose()
