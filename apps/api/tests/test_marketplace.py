"""Marketplace: partnerships, B2B listing, RFQ → offer → counter → agree → accept, expiry,
tenant scoping (API and raw RLS) and concurrent award."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import create_app
from tests.conftest import API, APP_URL, Actor


def _in(**kw: float) -> str:
    return (datetime.now(UTC) + timedelta(**kw)).isoformat()


def _city(client: Any, q: str) -> str:
    r = client.get(f"{API}/reference/cities", params={"q": q})
    assert r.status_code == 200 and r.json(), r.text
    return str(r.json()[0]["id"])


def verified_agency(agency_owner: Any, admin: Actor) -> Actor:
    a: Actor = agency_owner()
    r = admin.post(f"/admin/agencies/{a.agency_id}/verify", json={"reason": "مدارک تایید شد"})
    assert r.status_code == 200, r.text
    return a


def verified_supplier(supplier_owner: Any, admin: Actor, **overrides: Any) -> Actor:
    s: Actor = supplier_owner(**overrides)
    r = admin.post(f"/admin/suppliers/{s.supplier_id}/verify", json={"reason": "مدارک کامل"})
    assert r.status_code == 200, r.text
    return s


def as_platform(sql: str, **params: Any) -> None:
    """Simulate the passage of time through the app role with platform context."""
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            c.execute(text(sql), params)
    finally:
        eng.dispose()


def rfq_body(client: Any, **kw: Any) -> dict[str, Any]:
    start = date.today() + timedelta(days=20)
    return {
        "service_type": "hotel",
        "title": "۲۰ اتاق دوتخته در اصفهان",
        "destination_city_id": _city(client, "اصفهان"),
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=3)).isoformat(),
        "adults": 40,
        "budget_amount": 900_000_000,
        "expires_at": _in(days=3),
        **kw,
    }


def offer(sup: Actor, rfq_id: str, amount: int = 850_000_000, **kw: Any) -> dict[str, Any]:
    r = sup.post(
        f"/suppliers/current/rfqs/{rfq_id}/offers",
        json={"amount": amount, "valid_until": _in(days=2), "message": "شامل صبحانه", **kw},
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


# ---------------------------------------------------------------- permissions


def test_unverified_parties_are_blocked(
    agency_owner: Any, supplier_owner: Any, client: TestClient
) -> None:
    a = agency_owner()
    r = a.post("/marketplace/rfqs", json=rfq_body(client))
    assert r.status_code == 403 and r.json()["error"]["code"] == "agency_not_verified"
    assert a.get("/marketplace/products").status_code == 403
    s = supplier_owner()
    r = s.get("/suppliers/current/rfqs")
    assert r.status_code == 403 and r.json()["error"]["code"] == "supplier_not_verified"


def test_agency_accountant_cannot_manage_rfqs(
    agency_owner: Any, platform_admin: Any, login: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    acc = login()
    r = a.post(
        "/agencies/current/members", json={"mobile": acc.mobile, "role_code": "agency_accountant"}
    )
    assert r.status_code == 201, r.text
    acc.agency_id = a.agency_id
    r = acc.post("/marketplace/rfqs", json=rfq_body(client))
    assert r.status_code == 403


# ---------------------------------------------------------------- partnerships


def test_partnership_lifecycle(agency_owner: Any, supplier_owner: Any, platform_admin: Any) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    s = verified_supplier(supplier_owner, admin)
    other = verified_supplier(supplier_owner, admin)

    # directory shows public fields only
    d = a.get("/marketplace/suppliers", params={"service_type": "hotel"}).json()
    entry = next(x for x in d["items"] if x["id"] == s.supplier_id)
    assert "national_id" not in entry and entry["service_types"] == ["hotel", "tour"]

    r = a.post("/marketplace/partnerships", json={"supplier_id": s.supplier_id, "message": "سلام"})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["status"] == "pending" and r.json()["initiated_by"] == "agency"
    # duplicate
    r = a.post("/marketplace/partnerships", json={"supplier_id": s.supplier_id})
    assert r.status_code == 409 and r.json()["error"]["code"] == "partnership_exists"
    # the requester cannot accept its own request
    assert a.post(f"/marketplace/partnerships/{pid}/accept", json={}).status_code == 409
    # another supplier cannot see or act on it
    assert other.get("/suppliers/current/partnerships").json()["total"] == 0
    assert other.post(f"/suppliers/current/partnerships/{pid}/accept", json={}).status_code == 404

    # the supplier is notified and accepts with a commission
    notes = s.get("/suppliers/current/notifications").json()
    assert notes["unread"] == 1 and notes["items"][0]["kind"] == "partnership.requested"
    r = s.post(f"/suppliers/current/partnerships/{pid}/accept", json={"commission_bps": 350})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "active" and r.json()["commission_bps"] == 350
    assert r.json()["agency"]["name_fa"] == "آژانس مسافرتی نمونه"

    # terms change needs the current version
    r = s.patch(
        f"/suppliers/current/partnerships/{pid}", json={"commission_bps": 400, "version": 1}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_version"
    v = r = s.get("/suppliers/current/partnerships").json()["items"][0]["version"]
    r = s.patch(
        f"/suppliers/current/partnerships/{pid}", json={"commission_bps": 400, "version": v}
    )
    assert r.status_code == 200 and r.json()["commission_bps"] == 400
    kinds = [n["kind"] for n in a.get("/agencies/current/notifications").json()["items"]]
    assert kinds[:2] == ["partnership.terms_changed", "partnership.active"]

    # agency terminates, then may ask again
    r = a.post(f"/marketplace/partnerships/{pid}/terminate", json={"reason": "پایان قرارداد"})
    assert r.status_code == 200 and r.json()["status"] == "terminated"
    r = a.post("/marketplace/partnerships", json={"supplier_id": s.supplier_id})
    assert r.status_code == 201 and r.json()["id"] == pid and r.json()["status"] == "pending"

    # admin sees everything
    assert admin.get("/admin/marketplace/partnerships").json()["total"] == 1


def test_supplier_invites_agency_and_sees_only_public_agency_fields(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    unverified = agency_owner()
    s = verified_supplier(supplier_owner, admin)
    items = s.get("/suppliers/current/agency-directory").json()["items"]
    ids = {x["id"] for x in items}
    assert a.agency_id in ids and unverified.agency_id not in ids
    assert set(items[0]) == {
        "id",
        "name_fa",
        "name_en",
        "province_code",
        "city",
        "partnership_id",
        "partnership_status",
    }
    r = s.post(
        "/suppliers/current/partnerships",
        json={"agency_id": unverified.agency_id, "commission_bps": 100},
    )
    assert r.status_code == 404
    r = s.post(
        "/suppliers/current/partnerships", json={"agency_id": a.agency_id, "commission_bps": 250}
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    r = a.post(f"/marketplace/partnerships/{pid}/accept", json={})
    assert r.status_code == 200 and r.json()["commission_bps"] == 250
    # an agency may not set the commission
    r = a.post(f"/marketplace/partnerships/{pid}/terminate", json={"commission_bps": 0})
    assert r.status_code == 422


# ---------------------------------------------------------------- B2B listing


def _product(sup: Actor, admin: Actor, visibility: str) -> str:
    body = {
        "title_fa": f"هتل {visibility}",
        "visibility": visibility,
        "valid_from": "2026-01-01",
        "valid_to": "2027-12-31",
        "details": {"service_type": "hotel", "city_id": _city(sup.client, "اصفهان")},
    }
    r = sup.post("/suppliers/current/products", json=body)
    assert r.status_code == 201, r.text
    pid = str(r.json()["id"])
    assert sup.post(f"/suppliers/current/products/{pid}/submit").status_code == 200
    r = admin.post(f"/admin/catalog/products/{pid}/publish", json={})
    assert r.status_code == 200, r.text
    for channel, amount in (("b2c", 50_000_000), ("b2b", 42_000_000)):
        r = sup.post(
            f"/suppliers/current/products/{pid}/pricing-rules",
            json={
                "passenger_type": "unit",
                "channel": channel,
                "amount": amount,
                "currency": "IRR",
                "valid_from": "2026-01-01",
                "valid_to": "2027-12-31",
            },
        )
        assert r.status_code == 201, r.text
    return pid


def test_b2b_listing_visibility(agency_owner: Any, live_supplier: Any, client: TestClient) -> None:
    sup, admin = live_supplier()
    a = verified_agency(agency_owner, admin)
    public, b2b, private = (_product(sup, admin, v) for v in ("public", "b2b", "private"))

    def visible() -> set[str]:
        r = a.get("/marketplace/products", params={"supplier_id": sup.supplier_id})
        assert r.status_code == 200, r.text
        return {p["id"] for p in r.json()["items"]}

    assert visible() == {public, b2b}
    assert a.get(f"/marketplace/products/{private}").status_code == 404
    pub = {p["id"] for p in client.get(f"{API}/catalog/products").json()["items"]}
    assert b2b not in pub and private not in pub

    pid = a.post("/marketplace/partnerships", json={"supplier_id": sup.supplier_id}).json()["id"]
    assert sup.post(f"/suppliers/current/partnerships/{pid}/accept", json={}).status_code == 200
    assert visible() == {public, b2b, private}

    q = a.get(
        f"/marketplace/products/{b2b}/quote",
        params={"service_date": "2026-06-01", "units": 2},
    ).json()
    assert q["channel"] == "b2b" and q["total"] == 84_000_000

    a.post(f"/marketplace/partnerships/{pid}/terminate", json={})
    assert visible() == {public, b2b}


# ---------------------------------------------------------------- RFQ negotiation


def test_rfq_offer_counter_agree_accept(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    s1 = verified_supplier(supplier_owner, admin)
    s2 = verified_supplier(supplier_owner, admin)
    flights_only = verified_supplier(
        supplier_owner, admin, kind="airline", capabilities=[{"service_type": "flight"}]
    )

    r = a.post("/marketplace/rfqs", json=rfq_body(client))
    assert r.status_code == 201, r.text
    rfq = r.json()
    assert rfq["reference"].startswith("RFQ-") and rfq["accepting_offers"]

    # matching suppliers are notified and see it; a non-matching one does not
    assert s1.get("/suppliers/current/notifications").json()["items"][0]["kind"] == "rfq.created"
    assert [x["id"] for x in s1.get("/suppliers/current/rfqs").json()["items"]] == [rfq["id"]]
    assert flights_only.get("/suppliers/current/rfqs").json()["total"] == 0
    assert flights_only.get(f"/suppliers/current/rfqs/{rfq['id']}").status_code == 404
    r = flights_only.post(
        f"/suppliers/current/rfqs/{rfq['id']}/offers",
        json={"amount": 1, "valid_until": _in(days=1)},
    )
    assert r.status_code == 404

    o1 = offer(s1, rfq["id"])
    o2 = offer(s2, rfq["id"], amount=870_000_000)
    # one live offer per supplier
    r = s1.post(
        f"/suppliers/current/rfqs/{rfq['id']}/offers",
        json={"amount": 1000, "valid_until": _in(days=1)},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "offer_exists"
    # suppliers do not see each other's offers
    mine = s1.get(f"/suppliers/current/rfqs/{rfq['id']}").json()
    assert mine["my_offer"]["id"] == o1["id"] and mine["offer_count"] == 0
    assert s2.get("/suppliers/current/offers").json()["items"][0]["id"] == o2["id"]

    detail = a.get(f"/marketplace/rfqs/{rfq['id']}").json()
    assert {x["id"] for x in detail["offers"]} == {o1["id"], o2["id"]}

    # agency counters o1
    r = a.post(
        f"/marketplace/offers/{o1['id']}/counter",
        json={"amount": 800_000_000, "valid_until": _in(days=1), "round": 1},
    )
    assert r.status_code == 200 and r.json()["status"] == "pending_supplier", r.text
    # cannot accept while it is the supplier's turn
    r = a.post(f"/marketplace/offers/{o1['id']}/accept", json={"round": 2})
    assert r.status_code == 409
    # stale round from the supplier
    r = s1.post(
        f"/suppliers/current/offers/{o1['id']}/agree", json={"valid_until": _in(days=1), "round": 1}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "stale_round"
    # supplier counters back, agency counters again, supplier agrees
    r = s1.post(
        f"/suppliers/current/offers/{o1['id']}/counter",
        json={"amount": 820_000_000, "valid_until": _in(days=1), "round": 2},
    )
    assert r.status_code == 200 and r.json()["status"] == "pending_agency"
    a.post(
        f"/marketplace/offers/{o1['id']}/counter",
        json={"amount": 810_000_000, "valid_until": _in(days=1), "round": 3},
    )
    r = s1.post(
        f"/suppliers/current/offers/{o1['id']}/agree",
        json={"valid_until": _in(days=1), "round": 4, "message": "قبول"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["current_amount"] == 810_000_000 and r.json()["status"] == "pending_agency"
    assert [x["action"] for x in r.json()["revisions"]] == [
        "offer",
        "counter",
        "counter",
        "counter",
        "agree",
    ]

    # accept: RFQ awarded, price locked, competitor declined, nobody claims a booking
    r = a.post(f"/marketplace/offers/{o1['id']}/accept", json={"round": 5})
    assert r.status_code == 200, r.text
    lock = r.json()["price_lock"]
    assert lock["amount"] == 810_000_000 and lock["status"] == "active"
    assert lock["terms"]["adults"] == 40 and lock["terms"]["rfq_reference"] == rfq["reference"]
    detail = a.get(f"/marketplace/rfqs/{rfq['id']}").json()
    assert detail["status"] == "awarded" and detail["awarded_offer_id"] == o1["id"]
    statuses = {x["id"]: x["status"] for x in detail["offers"]}
    assert statuses == {o1["id"]: "accepted", o2["id"]: "declined"}
    assert a.get("/marketplace/price-locks").json()["items"][0]["id"] == lock["id"]

    s1_kinds = [n["kind"] for n in s1.get("/suppliers/current/notifications").json()["items"]]
    assert s1_kinds[0] == "offer.accepted"
    s2_kinds = [n["kind"] for n in s2.get("/suppliers/current/notifications").json()["items"]]
    assert s2_kinds[0] == "offer.declined"
    # supplier still sees the RFQ it offered on, now closed
    r = s2.get(f"/suppliers/current/rfqs/{rfq['id']}")
    assert r.status_code == 200 and r.json()["status"] == "awarded"
    # nothing more can happen on an awarded RFQ
    r = a.post(f"/marketplace/offers/{o2['id']}/accept", json={"round": 1})
    assert r.status_code == 409

    assert admin.get("/admin/marketplace/rfqs").json()["total"] == 1
    assert len(admin.get(f"/admin/marketplace/rfqs/{rfq['id']}").json()["offers"]) == 2


def test_rfq_audiences(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    partner = verified_supplier(supplier_owner, admin)
    stranger = verified_supplier(supplier_owner, admin)

    r = a.post("/marketplace/rfqs", json=rfq_body(client, audience="partners"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_active_partners"
    pid = a.post("/marketplace/partnerships", json={"supplier_id": partner.supplier_id}).json()[
        "id"
    ]
    partner.post(f"/suppliers/current/partnerships/{pid}/accept", json={})

    rp = a.post("/marketplace/rfqs", json=rfq_body(client, audience="partners")).json()
    assert partner.get(f"/suppliers/current/rfqs/{rp['id']}").status_code == 200
    assert stranger.get(f"/suppliers/current/rfqs/{rp['id']}").status_code == 404

    rt = a.post(
        "/marketplace/rfqs",
        json=rfq_body(client, audience="supplier", target_supplier_id=stranger.supplier_id),
    ).json()
    assert stranger.get(f"/suppliers/current/rfqs/{rt['id']}").status_code == 200
    assert partner.get(f"/suppliers/current/rfqs/{rt['id']}").status_code == 404

    # validation
    r = a.post("/marketplace/rfqs", json=rfq_body(client, audience="supplier"))
    assert r.status_code == 422
    r = a.post("/marketplace/rfqs", json=rfq_body(client, expires_at=_in(minutes=5)))
    assert r.status_code == 422
    r = a.post("/marketplace/rfqs", json=rfq_body(client, start_date="2020-01-01"))
    assert r.status_code == 422


def test_tenant_isolation(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    intruder = verified_agency(agency_owner, admin)
    s = verified_supplier(supplier_owner, admin)
    rfq = a.post("/marketplace/rfqs", json=rfq_body(client)).json()
    o = offer(s, rfq["id"])

    assert intruder.get(f"/marketplace/rfqs/{rfq['id']}").status_code == 404
    assert intruder.get("/marketplace/rfqs").json()["total"] == 0
    assert (
        intruder.post(f"/marketplace/offers/{o['id']}/accept", json={"round": 1}).status_code == 404
    )
    assert intruder.post(f"/marketplace/rfqs/{rfq['id']}/cancel", json={}).status_code == 404
    assert intruder.get("/agencies/current/notifications").json()["total"] == 0

    # raw RLS: a session for another agency, or a non-matching supplier, sees no rows
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as c:
            c.execute(
                text("SELECT set_config('app.agency_id', :a, true)"), {"a": intruder.agency_id}
            )
            for t in ("rfqs", "rfq_offers", "offer_revisions", "notifications"):
                assert c.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() == 0, t  # noqa: S608
            # and cannot touch another tenant's row
            res = c.execute(
                text("UPDATE rfqs SET status = 'cancelled' WHERE id = :id"), {"id": rfq["id"]}
            )
            assert res.rowcount == 0
        with eng.begin() as c:
            c.execute(
                text("SELECT set_config('app.supplier_id', :s, true)"), {"s": str(uuid.uuid4())}
            )
            assert c.execute(text("SELECT count(*) FROM rfqs")).scalar_one() == 0
    finally:
        eng.dispose()
    assert a.get(f"/marketplace/rfqs/{rfq['id']}").json()["status"] == "open"


def test_offer_expiry_and_cancel(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    s1 = verified_supplier(supplier_owner, admin)
    s2 = verified_supplier(supplier_owner, admin)
    rfq = a.post("/marketplace/rfqs", json=rfq_body(client)).json()
    o1 = offer(s1, rfq["id"])
    o2 = offer(s2, rfq["id"])

    # o1's validity passes
    as_platform(
        "UPDATE rfq_offers SET valid_until = now() - interval '1 minute' WHERE id = :i",
        i=o1["id"],
    )
    r = a.post(f"/marketplace/offers/{o1['id']}/accept", json={"round": 1})
    assert r.status_code == 409
    statuses = {
        x["id"]: x["status"] for x in a.get(f"/marketplace/rfqs/{rfq['id']}").json()["offers"]
    }
    assert statuses[o1["id"]] == "expired"
    # an expired offer may be replaced by a fresh one
    o1b = offer(s1, rfq["id"], amount=860_000_000)
    assert o1b["id"] != o1["id"]

    # supplier withdraws, agency cancels the RFQ → remaining live offer declined
    r = s2.post(f"/suppliers/current/offers/{o2['id']}/withdraw", json={"round": 1})
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"
    r = a.post(f"/marketplace/rfqs/{rfq['id']}/cancel", json={"reason": "سفر لغو شد"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    statuses = {x["id"]: x["status"] for x in r.json()["offers"]}
    assert statuses[o1b["id"]] == "declined"
    assert s1.get("/suppliers/current/notifications").json()["items"][0]["kind"] == "rfq.cancelled"
    # no new offers on a closed RFQ
    r = s2.post(
        f"/suppliers/current/rfqs/{rfq['id']}/offers",
        json={"amount": 5, "valid_until": _in(days=1)},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "rfq_closed"

    # RFQ deadline passing closes it for offers
    rfq2 = a.post("/marketplace/rfqs", json=rfq_body(client)).json()
    as_platform(
        "UPDATE rfqs SET expires_at = now() - interval '1 minute' WHERE id = :i", i=rfq2["id"]
    )
    assert s1.get("/suppliers/current/rfqs").json()["total"] == 0


def test_mark_notifications_read(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    s = verified_supplier(supplier_owner, admin)
    a.post("/marketplace/partnerships", json={"supplier_id": s.supplier_id})
    page = s.get("/suppliers/current/notifications", params={"unread_only": True}).json()
    assert page["unread"] == 1
    nid = page["items"][0]["id"]
    # another tenant cannot mark it read
    assert a.post("/agencies/current/notifications/read", json={"id": nid}).json() == {"updated": 0}
    assert s.post("/suppliers/current/notifications/read", json={"id": nid}).json() == {
        "updated": 1
    }
    assert s.get("/suppliers/current/notifications").json()["unread"] == 0


def test_concurrent_accept_awards_once(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any, client: TestClient
) -> None:
    admin = platform_admin()
    a = verified_agency(agency_owner, admin)
    sups = [verified_supplier(supplier_owner, admin) for _ in range(4)]
    rfq = a.post("/marketplace/rfqs", json=rfq_body(client)).json()
    offers = [offer(s, rfq["id"], amount=800_000_000 + i) for i, s in enumerate(sups)]

    barrier = threading.Barrier(len(offers))
    codes: list[int] = []
    lock = threading.Lock()

    def worker(offer_id: str) -> None:
        with TestClient(create_app()) as c:
            barrier.wait()
            r = c.post(
                f"{API}/marketplace/offers/{offer_id}/accept", json={"round": 1}, headers=a.h()
            )
        with lock:
            codes.append(r.status_code)

    threads = [threading.Thread(target=worker, args=(o["id"],)) for o in offers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409, 409, 409]
    detail = a.get(f"/marketplace/rfqs/{rfq['id']}").json()
    assert sum(1 for x in detail["offers"] if x["status"] == "accepted") == 1
    assert a.get("/marketplace/price-locks").json()["total"] == 1
