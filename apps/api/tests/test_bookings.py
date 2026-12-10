"""Bookings: allotment confirmation, supplier confirmation, idempotency, concurrent oversell,
hold expiry, cancellation penalties, price-lock bookings, B2C rules, passenger data protection
and tenant isolation (API and raw RLS)."""

from __future__ import annotations

import random
import threading
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import create_app
from app.modules.bookings.schemas import valid_iran_national_id
from tests.conftest import API, APP_URL, Actor
from tests.test_marketplace import (
    _city,
    as_platform,
    offer,
    rfq_body,
    verified_agency,
    verified_supplier,
)

DAY = date.today() + timedelta(days=30)
B2C_UNIT = 50_000_000
B2B_UNIT = 42_000_000


def national_id(rng: random.Random | None = None) -> str:
    rng = rng or random.Random()  # noqa: S311
    while True:
        d = [rng.randint(0, 9) for _ in range(9)]
        s = sum(d[i] * (10 - i) for i in range(9)) % 11
        code = "".join(map(str, d)) + str(s if s < 2 else 11 - s)
        if valid_iran_national_id(code):
            return code


def pax(n: int = 1, **kw: Any) -> list[dict[str, Any]]:
    return [
        {
            "pax_type": "adult",
            "first_name": "علی",
            "last_name": f"رضایی{i}",
            "document_type": "national_id",
            "document_number": national_id(),
            **kw,
        }
        for i in range(n)
    ]


def product(
    sup: Actor,
    admin: Actor,
    *,
    visibility: str = "public",
    units: int | None = 5,
    day: date = DAY,
    **kw: Any,
) -> tuple[str, str | None]:
    body = {
        "title_fa": "هتل عباسی",
        "visibility": visibility,
        "valid_from": "2026-01-01",
        "valid_to": "2027-12-31",
        "refundable": True,
        "cancellation_rules": [
            {"hours_before": 72, "penalty_bps": 2000},
            {"hours_before": 24 * 60, "penalty_bps": 1000},
        ],
        "details": {"service_type": "hotel", "city_id": _city(sup.client, "اصفهان")},
        **kw,
    }
    r = sup.post("/suppliers/current/products", json=body)
    assert r.status_code == 201, r.text
    pid = str(r.json()["id"])
    assert sup.post(f"/suppliers/current/products/{pid}/submit").status_code == 200
    r = admin.post(f"/admin/catalog/products/{pid}/publish", json={})
    assert r.status_code == 200, r.text
    for channel, amount in (("b2c", B2C_UNIT), ("b2b", B2B_UNIT)):
        r = sup.post(
            f"/suppliers/current/products/{pid}/pricing-rules",
            json={
                "passenger_type": "unit",
                "channel": channel,
                "amount": amount,
                "valid_from": "2026-01-01",
                "valid_to": "2027-12-31",
            },
        )
        assert r.status_code == 201, r.text
    inv_id = None
    if units is not None:
        r = sup.post(
            f"/suppliers/current/products/{pid}/inventory",
            json={
                "unit_code": "DBL",
                "unit_name": "دوتخته",
                "service_date": day.isoformat(),
                "total_units": units,
            },
        )
        assert r.status_code == 201, r.text
        inv_id = str(r.json()["id"])
    return pid, inv_id


def inventory(sup: Actor, pid: str) -> dict[str, Any]:
    rows = sup.get(f"/suppliers/current/products/{pid}/inventory").json()
    return dict(rows[0])


def body(pid: str, n: int = 2, units: int = 1, day: date = DAY, **kw: Any) -> dict[str, Any]:
    return {
        "items": [{"product_id": pid, "service_date": day.isoformat(), "units": units}],
        "adults": n,
        "passengers": pax(n),
        **kw,
    }


def book(actor: Actor, payload: dict[str, Any], key: str | None = None, path: str = "") -> Any:
    path = path or "/agencies/current/bookings"
    return actor.post(
        path,
        json=payload,
        headers={**actor.h(), "Idempotency-Key": key or uuid.uuid4().hex},
    )


@pytest.fixture
def world(agency_owner: Any, live_supplier: Any) -> dict[str, Any]:
    sup, admin = live_supplier()
    a = verified_agency(agency_owner, admin)
    return {"sup": sup, "admin": admin, "agency": a}


# ---------------------------------------------------------------- creation


def test_instant_booking_is_confirmed_from_allotment(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"])
    r = a.get(f"/marketplace/products/{pid}/availability", params={"service_date": str(DAY)})
    assert r.json() == [{"unit_code": "DBL", "unit_name": "دوتخته", "available_units": 5}]
    r = book(a, body(pid, n=2, units=2))
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["status"] == "confirmed" and b["confirmation_source"] == "allotment"
    assert b["payment_status"] == "unpaid"
    assert b["reference"].startswith("TN-") and b["channel"] == "b2b"
    assert b["total_amount"] == 2 * B2B_UNIT and b["currency"] == "IRR"
    assert b["items"][0]["held_units"] == 2 and b["items"][0]["unit_code"] == "DBL"
    # passenger documents are masked
    p = b["passengers"][0]
    assert "document_number" not in p and len(p["document_last4"]) == 4
    inv = inventory(sup, pid)
    assert (inv["sold_units"], inv["held_units"], inv["available_units"]) == (2, 0, 3)
    r = a.get(f"/marketplace/products/{pid}/availability", params={"service_date": str(DAY)})
    assert r.json()[0]["available_units"] == 3
    # the supplier is notified and sees it
    note = sup.get("/suppliers/current/notifications").json()["items"][0]
    assert note["kind"] == "booking.confirmed"
    assert sup.get("/suppliers/current/bookings").json()["items"][0]["id"] == b["id"]


def test_request_mode_waits_for_supplier_then_confirm(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"], booking_mode="request")
    b = book(a, body(pid)).json()
    assert b["status"] == "pending_supplier" and b["confirmation_source"] is None
    assert b["hold_expires_at"] is not None
    inv = inventory(sup, pid)
    assert (inv["held_units"], inv["sold_units"]) == (1, 0)

    r = sup.post(
        f"/suppliers/current/bookings/{b['id']}/confirm",
        json={"supplier_reference": "HTL-7781"},
    )
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["status"] == "confirmed" and c["confirmation_source"] == "supplier"
    assert c["supplier_reference"] == "HTL-7781" and c["hold_expires_at"] is None
    assert [e["to_status"] for e in c["events"]] == ["pending_supplier", "confirmed"]
    inv = inventory(sup, pid)
    assert (inv["held_units"], inv["sold_units"]) == (0, 1)
    # cannot be confirmed twice
    r = sup.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code == 409
    kinds = [n["kind"] for n in a.get("/agencies/current/notifications").json()["items"]]
    assert kinds[0] == "booking.confirmed"


def test_product_without_inventory_goes_to_supplier(world: dict[str, Any]) -> None:
    pid, _ = product(world["sup"], world["admin"], units=None)
    b = book(world["agency"], body(pid)).json()
    assert b["status"] == "pending_supplier" and b["items"][0]["held_units"] == 0


def test_supplier_reject_releases_hold(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"], booking_mode="request")
    b = book(a, body(pid, units=3)).json()
    r = sup.post(f"/suppliers/current/bookings/{b['id']}/reject", json={"reason": "x"})
    assert r.status_code == 422
    r = sup.post(f"/suppliers/current/bookings/{b['id']}/reject", json={"reason": "اتاق پر است"})
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert r.json()["status_reason"] == "اتاق پر است" and r.json()["closed_at"]
    assert inventory(sup, pid)["available_units"] == 5


def test_validation_errors(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"])
    # missing idempotency key
    r = a.post("/agencies/current/bookings", json=body(pid))
    assert r.status_code == 422
    # invalid national id
    bad = body(pid, n=1)
    bad["passengers"][0]["document_number"] = "1234567890"
    assert book(a, bad).status_code == 422
    # Persian digits are accepted and normalised
    good = body(pid, n=1)
    nid = national_id()
    persian = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    good["passengers"][0]["document_number"] = nid.translate(persian)
    r = book(a, good)
    assert r.status_code == 201, r.text
    assert r.json()["passengers"][0]["document_last4"] == nid[-4:]
    # passenger counts must match
    mismatch = body(pid, n=2)
    mismatch["adults"] = 3
    assert book(a, mismatch).status_code == 422
    # child without birth date
    child = body(pid, n=1, children=1)
    child["passengers"].append({**pax(1)[0], "pax_type": "child"})
    assert book(a, child).status_code == 422
    # past date
    past = body(pid)
    past["items"][0]["service_date"] = (date.today() - timedelta(days=1)).isoformat()
    assert book(a, past).status_code == 422
    # date without capacity
    other = body(pid)
    other["items"][0]["service_date"] = (DAY + timedelta(days=1)).isoformat()
    r = book(a, other)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_available"
    # unknown product
    r = book(a, body(str(uuid.uuid4())))
    assert r.status_code == 404 and r.json()["error"]["code"] == "product_not_found"
    # too many units
    r = book(a, body(pid, units=6))
    assert r.status_code == 409 and r.json()["error"]["code"] == "sold_out"


def test_unverified_agency_and_wrong_role_cannot_book(
    world: dict[str, Any], agency_owner: Any, login: Any
) -> None:
    pid, _ = product(world["sup"], world["admin"])
    unverified = agency_owner()
    r = book(unverified, body(pid))
    assert r.status_code == 403 and r.json()["error"]["code"] == "agency_not_verified"
    a = world["agency"]
    acc = login()
    r = a.post(
        "/agencies/current/members", json={"mobile": acc.mobile, "role_code": "agency_accountant"}
    )
    assert r.status_code == 201, r.text
    acc.agency_id = a.agency_id
    assert book(acc, body(pid)).status_code == 403


# ---------------------------------------------------------------- idempotency


def test_idempotent_replay_and_conflict(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"])
    payload = body(pid)
    first = book(a, payload, key="booking-attempt-0001")
    assert first.status_code == 201
    again = book(a, payload, key="booking-attempt-0001")
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert inventory(sup, pid)["sold_units"] == 1
    changed = {**payload, "notes": "تغییر"}
    r = book(a, changed, key="booking-attempt-0001")
    assert r.status_code == 409 and r.json()["error"]["code"] == "idempotency_conflict"
    assert a.get("/agencies/current/bookings").json()["total"] == 1


def test_concurrent_bookings_never_oversell(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"], units=5)
    n = 12
    payloads = [body(pid, n=1) for _ in range(n)]
    barrier = threading.Barrier(n)
    codes: list[int] = []
    lock = threading.Lock()

    def worker(p: dict[str, Any]) -> None:
        with TestClient(create_app()) as c:
            barrier.wait()
            r = c.post(
                f"{API}/agencies/current/bookings",
                json=p,
                headers={**a.h(), "Idempotency-Key": uuid.uuid4().hex},
            )
        with lock:
            codes.append(r.status_code)

    threads = [threading.Thread(target=worker, args=(p,)) for p in payloads]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201] * 5 + [409] * 7
    inv = inventory(sup, pid)
    assert (inv["sold_units"], inv["available_units"]) == (5, 0)
    assert a.get("/agencies/current/bookings").json()["total"] == 5


def test_concurrent_replays_create_one_booking(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"])
    payload = body(pid)
    barrier = threading.Barrier(4)
    results: list[tuple[int, str]] = []
    lock = threading.Lock()

    def worker() -> None:
        with TestClient(create_app()) as c:
            barrier.wait()
            r = c.post(
                f"{API}/agencies/current/bookings",
                json=payload,
                headers={**a.h(), "Idempotency-Key": "same-key-for-all"},
            )
        with lock:
            results.append((r.status_code, r.json().get("id", "")))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(c for c, _ in results) == [200, 200, 200, 201]
    assert len({i for _, i in results}) == 1
    assert inventory(sup, pid)["sold_units"] == 1


# ---------------------------------------------------------------- expiry & cancellation


def test_hold_expiry_releases_inventory(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"], booking_mode="request")
    b = book(a, body(pid, units=2)).json()
    assert inventory(sup, pid)["held_units"] == 2
    as_platform(
        "UPDATE bookings SET hold_expires_at = now() - interval '1 minute' WHERE id = :i",
        i=b["id"],
    )
    # the supplier can no longer confirm, and the listing expires it lazily
    r = sup.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "hold_expired"
    d = a.get(f"/agencies/current/bookings/{b['id']}").json()
    assert d["status"] == "expired" and d["events"][-1]["actor_side"] == "system"
    inv = inventory(sup, pid)
    assert (inv["held_units"], inv["available_units"]) == (0, 5)


def test_expire_bookings_cli(world: dict[str, Any]) -> None:
    from app.cli import expire_bookings  # noqa: PLC0415

    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"], booking_mode="request")
    ids = [book(a, body(pid)).json()["id"] for _ in range(3)]
    as_platform(
        "UPDATE bookings SET hold_expires_at = now() - interval '1 minute' WHERE id = ANY(:i)",
        i=ids[:2],
    )
    assert expire_bookings() == 2
    assert expire_bookings() == 0
    statuses = sorted(x["status"] for x in a.get("/agencies/current/bookings").json()["items"])
    assert statuses == ["expired", "expired", "pending_supplier"]
    assert inventory(sup, pid)["held_units"] == 1


def test_cancellation_penalty_and_release(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"])
    b = book(a, body(pid, units=2)).json()
    # 30 days out: the 60-day rule applies (10%)
    q = a.get(f"/agencies/current/bookings/{b['id']}/cancellation-quote").json()
    assert q["penalty"] == 2 * B2B_UNIT // 10 and q["is_final"] is False
    assert q["refund_due"] == 2 * B2B_UNIT - q["penalty"]
    # stale version
    r = a.post(f"/agencies/current/bookings/{b['id']}/cancel", json={"version": 99})
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_version"
    r = a.post(
        f"/agencies/current/bookings/{b['id']}/cancel",
        json={"version": b["version"], "reason": "انصراف مسافر"},
    )
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["status"] == "cancelled" and c["cancellation_penalty"] == q["penalty"]
    assert c["refund_due"] == q["refund_due"] and c["payment_status"] == "unpaid"
    inv = inventory(sup, pid)
    assert (inv["sold_units"], inv["available_units"]) == (0, 5)
    assert a.post(f"/agencies/current/bookings/{b['id']}/cancel", json={}).status_code == 409
    assert sup.get("/suppliers/current/notifications").json()["items"][0]["kind"] == (
        "booking.cancelled"
    )


def test_pending_cancel_is_free_and_non_refundable_is_full(world: dict[str, Any]) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"], booking_mode="request")
    b = book(a, body(pid)).json()
    r = a.post(f"/agencies/current/bookings/{b['id']}/cancel", json={})
    assert r.json()["cancellation_penalty"] == 0
    assert inventory(sup, pid)["held_units"] == 0

    pid2, _ = product(sup, world["admin"], refundable=False, cancellation_rules=[])
    b2 = book(a, body(pid2)).json()
    q = a.get(f"/agencies/current/bookings/{b2['id']}/cancellation-quote").json()
    assert q["penalty"] == B2B_UNIT and q["refund_due"] == 0


# ---------------------------------------------------------------- price locks


def test_booking_from_price_lock(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    s = verified_supplier(supplier_owner, admin)
    rfq = a.post("/marketplace/rfqs", json=rfq_body(client, adults=2)).json()
    o = offer(s, rfq["id"], amount=90_000_000)
    r = a.post(f"/marketplace/offers/{o['id']}/accept", json={"round": 1})
    assert r.status_code == 200, r.text
    lock_id = r.json()["price_lock"]["id"]

    # passengers must match the RFQ
    r = book(a, {"price_lock_id": lock_id, "adults": 1, "passengers": pax(1)})
    assert r.status_code == 422
    r = book(a, {"price_lock_id": lock_id, "adults": 2, "passengers": pax(2)})
    assert r.status_code == 201, r.text
    b = r.json()
    # a negotiated price is not a reservation: the supplier still has to confirm
    assert b["status"] == "pending_supplier" and b["price_lock_id"] == lock_id
    assert b["total_amount"] == 90_000_000 and b["supplier"]["id"] == s.supplier_id
    locks = a.get("/marketplace/price-locks").json()["items"]
    assert locks[0]["status"] == "consumed"
    # cannot be used twice
    r = book(a, {"price_lock_id": lock_id, "adults": 2, "passengers": pax(2)})
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_lock_inactive"
    r = s.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code == 200 and r.json()["status"] == "confirmed"


# ---------------------------------------------------------------- B2C


def test_customer_books_public_products_at_b2c_price(world: dict[str, Any], login: Any) -> None:
    sup, admin = world["sup"], world["admin"]
    public, _ = product(sup, admin)
    b2b_only, _ = product(sup, admin, visibility="b2b")
    cust = login()
    path = "/me/bookings"
    r = book(cust, body(b2b_only), path=path)
    assert r.status_code == 404 and r.json()["error"]["code"] == "product_not_found"
    r = book(cust, body(public), path=path)
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["channel"] == "b2c" and b["agency"] is None and b["total_amount"] == B2C_UNIT
    assert b["contact_mobile"] == "+98" + cust.mobile[1:]
    assert cust.get("/me/bookings").json()["total"] == 1
    # price locks are B2B only
    lock_body = {"price_lock_id": str(uuid.uuid4()), "adults": 1, "passengers": pax(1)}
    r = book(cust, lock_body, path=path)
    assert r.status_code == 422
    # another customer cannot see it
    other = login()
    assert other.get(f"/me/bookings/{b['id']}").status_code == 404
    assert other.post(f"/me/bookings/{b['id']}/cancel", json={}).status_code == 404
    r = cust.post(f"/me/bookings/{b['id']}/cancel", json={"reason": "تغییر برنامه"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"


# ---------------------------------------------------------------- privacy & isolation


def test_passenger_document_view_is_audited(world: dict[str, Any], supplier_owner: Any) -> None:
    sup, a = world["sup"], world["agency"]
    pid, _ = product(sup, world["admin"])
    payload = body(pid, n=1)
    number = payload["passengers"][0]["document_number"]
    b = book(a, payload).json()
    pid_ = b["passengers"][0]["id"]
    r = a.get(f"/agencies/current/bookings/{b['id']}/passengers/{pid_}/document")
    assert r.status_code == 200 and r.json()["document_number"] == number
    r = sup.get(f"/suppliers/current/bookings/{b['id']}/passengers/{pid_}/document")
    assert r.status_code == 200 and r.json()["document_number"] == number
    other = verified_supplier(supplier_owner, world["admin"])
    r = other.get(f"/suppliers/current/bookings/{b['id']}/passengers/{pid_}/document")
    assert r.status_code == 404
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            n = c.execute(
                text(
                    "SELECT count(*) FROM audit_logs "
                    "WHERE action = 'booking.passenger_document.viewed'"
                )
            ).scalar_one()
            stored = c.execute(
                text("SELECT document_encrypted::text FROM booking_passengers WHERE id = :i"),
                {"i": pid_},
            ).scalar_one()
    finally:
        eng.dispose()
    assert n == 2
    assert number not in stored


def test_tenant_isolation(world: dict[str, Any], agency_owner: Any, supplier_owner: Any) -> None:
    sup, a, admin = world["sup"], world["agency"], world["admin"]
    pid, _ = product(sup, admin, booking_mode="request")
    b = book(a, body(pid)).json()
    other_agency = verified_agency(agency_owner, admin)
    other_sup = verified_supplier(supplier_owner, admin)
    assert other_agency.get("/agencies/current/bookings").json()["total"] == 0
    assert other_agency.get(f"/agencies/current/bookings/{b['id']}").status_code == 404
    r = other_agency.post(f"/agencies/current/bookings/{b['id']}/cancel", json={})
    assert r.status_code == 404
    assert other_sup.get("/suppliers/current/bookings").json()["total"] == 0
    r = other_sup.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code == 404
    # the agency may not act as the supplier
    r = a.post(f"/suppliers/current/bookings/{b['id']}/confirm", json={})
    assert r.status_code in (403, 404)
    # admin sees everything; non-admin cannot
    assert admin.get("/admin/bookings").json()["total"] == 1
    assert admin.get(f"/admin/bookings/{b['id']}").json()["reference"] == b["reference"]
    assert a.get("/admin/bookings").status_code == 403

    # raw RLS: another agency's context sees nothing, and nobody can delete
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(
                text("SELECT set_config('app.agency_id', :a, true)"),
                {"a": other_agency.agency_id},
            )
            c.execute(
                text("SELECT set_config('app.user_id', :u, true)"), {"u": other_agency.user_id}
            )
            for table in ("bookings", "booking_items", "booking_passengers", "booking_events"):
                assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0  # noqa: S608
        with pytest.raises(Exception, match="permission denied"), eng.begin() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            c.execute(text("DELETE FROM bookings"))
        with pytest.raises(Exception, match="permission denied"), eng.begin() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            c.execute(text("UPDATE booking_events SET note = 'x'"))
    finally:
        eng.dispose()
