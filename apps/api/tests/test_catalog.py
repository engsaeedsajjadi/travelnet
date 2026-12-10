"""Catalog: product lifecycle, moderation, visibility, inventory oversell/locking, pricing."""

from __future__ import annotations

import threading
import uuid
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from tests.conftest import API, APP_URL


def _city(client: Any, q: str) -> str:
    r = client.get(f"{API}/reference/cities", params={"q": q})
    assert r.status_code == 200 and r.json(), r.text
    return str(r.json()[0]["id"])


def _hotel_body(client: Any, **kw: Any) -> dict[str, Any]:
    return {
        "title_fa": "هتل عباسی",
        "valid_from": "2026-01-01",
        "valid_to": "2027-12-31",
        "refundable": True,
        "cancellation_rules": [{"hours_before": 48, "penalty_bps": 1000}],
        "details": {
            "service_type": "hotel",
            "city_id": _city(client, "اصفهان"),
            "star_rating": 5,
            "amenities": ["wifi", "parking"],
        },
        **kw,
    }


def _published_hotel(live_supplier: Any) -> tuple[Any, Any, dict[str, Any]]:
    sup, admin = live_supplier()
    r = sup.post("/suppliers/current/products", json=_hotel_body(sup.client))
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert sup.post(f"/suppliers/current/products/{pid}/submit").status_code == 200
    r = admin.post(f"/admin/catalog/products/{pid}/publish", json={})
    assert r.status_code == 200, r.text
    return sup, admin, r.json()


def test_reference_data(client: Any) -> None:
    provinces = client.get(f"{API}/reference/provinces").json()
    assert len(provinces) == 31
    airports = client.get(f"{API}/reference/cities", params={"has_airport": True}).json()
    assert {"THR", "IFN", "SYZ", "MHD"} <= {c["iata_code"] for c in airports}
    # Arabic Yeh/Kaf normalisation: "شيراز" (Arabic ي) finds شیراز.
    assert client.get(f"{API}/reference/cities", params={"q": "شيراز"}).json()


def test_product_requires_capability(supplier_owner: Any) -> None:
    sup = supplier_owner()  # hotel + tour capabilities
    body = {
        "title_fa": "پرواز",
        "valid_from": "2026-01-01",
        "details": {
            "service_type": "flight",
            "airline_code": "IR",
            "flight_number": "452",
            "origin_iata": "THR",
            "destination_iata": "MHD",
            "departure_at": "2026-03-01T08:00:00+03:30",
            "arrival_at": "2026-03-01T09:30:00+03:30",
        },
    }
    r = sup.post("/suppliers/current/products", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "capability_missing"


def test_detail_validation(supplier_owner: Any) -> None:
    sup = supplier_owner(capabilities=[{"service_type": "flight"}], kind="airline")
    body = {
        "title_fa": "پرواز",
        "valid_from": "2026-01-01",
        "details": {
            "service_type": "flight",
            "airline_code": "IR",
            "flight_number": "452",
            "origin_iata": "THR",
            "destination_iata": "THR",
            "departure_at": "2026-03-01T08:00:00+03:30",
            "arrival_at": "2026-03-01T07:30:00+03:30",
        },
    }
    assert sup.post("/suppliers/current/products", json=body).status_code == 422
    bad_city = _hotel_body(sup.client)
    sup2 = supplier_owner()
    bad_city["details"]["city_id"] = str(uuid.uuid4())
    r = sup2.post("/suppliers/current/products", json=bad_city)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_reference"


def test_instant_booking_requires_capability_mode(supplier_owner: Any) -> None:
    sup = supplier_owner()  # tour capability is request-only
    body = {
        "title_fa": "تور کیش",
        "valid_from": "2026-01-01",
        "booking_mode": "instant",
        "details": {
            "service_type": "tour",
            "destination_city_id": _city(sup.client, "شیراز"),
            "start_date": "2026-04-01",
            "end_date": "2026-04-04",
            "duration_nights": 3,
        },
    }
    r = sup.post("/suppliers/current/products", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "instant_not_allowed"
    body["booking_mode"] = None
    r = sup.post("/suppliers/current/products", json=body)
    assert r.status_code == 201 and r.json()["booking_mode"] == "request"


def test_unverified_supplier_cannot_submit(supplier_owner: Any) -> None:
    sup = supplier_owner()
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    r = sup.post(f"/suppliers/current/products/{pid}/submit")
    assert r.status_code == 403 and r.json()["error"]["code"] == "supplier_not_verified"


def test_publish_requires_active_contract(supplier_owner: Any, platform_admin: Any) -> None:
    sup = supplier_owner()
    admin = platform_admin()
    admin.post(f"/admin/suppliers/{sup.supplier_id}/verify", json={"reason": "ok ok"})
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    assert sup.post(f"/suppliers/current/products/{pid}/submit").status_code == 200
    r = admin.post(f"/admin/catalog/products/{pid}/publish", json={})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_active_contract"


def test_full_lifecycle_and_public_visibility(live_supplier: Any, client: Any) -> None:
    sup, admin, product = _published_hotel(live_supplier)
    pid = product["id"]
    assert product["status"] == "published" and product["published_at"]
    # Anonymous browse sees it with details, filterable by city and text.
    items = client.get(f"{API}/catalog/products", params={"service_type": "hotel"}).json()
    assert pid in {p["id"] for p in items["items"]}
    city = product["details"]["city_id"]
    assert client.get(f"{API}/catalog/products", params={"city_id": city}).json()["total"] >= 1
    assert client.get(f"{API}/catalog/products", params={"q": "عباسي"}).json()["total"] >= 1
    detail = client.get(f"{API}/catalog/products/{pid}").json()
    assert detail["details"]["star_rating"] == 5
    assert "national_id" not in detail["supplier"]
    # Editing a live product sends it back to review and hides it.
    r = sup.patch(
        f"/suppliers/current/products/{pid}",
        json={"version": detail["version"], "title_fa": "هتل عباسی اصفهان"},
    )
    assert r.status_code == 200 and r.json()["status"] == "pending_review"
    assert client.get(f"{API}/catalog/products/{pid}").status_code == 404
    # Reject needs a note; then publish again; suspend; reinstate.
    assert admin.post(f"/admin/catalog/products/{pid}/reject", json={}).status_code == 422
    assert admin.post(f"/admin/catalog/products/{pid}/publish", json={}).status_code == 200
    r = admin.post(f"/admin/catalog/products/{pid}/suspend", json={"note": "شکایت مشتری"})
    assert r.json()["status"] == "suspended"
    assert client.get(f"{API}/catalog/products/{pid}").status_code == 404
    assert admin.post(f"/admin/catalog/products/{pid}/reinstate", json={}).status_code == 200
    # Invalid transitions.
    assert sup.post(f"/suppliers/current/products/{pid}/submit").status_code == 409
    assert sup.post(f"/suppliers/current/products/{pid}/archive").json()["status"] == "archived"


def test_stale_version_rejected(live_supplier: Any) -> None:
    sup, _admin = live_supplier()
    p = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()
    ok = sup.patch(
        f"/suppliers/current/products/{p['id']}",
        json={"version": p["version"], "title_fa": "نسخه دوم"},
    )
    assert ok.status_code == 200 and ok.json()["version"] == p["version"] + 1
    stale = sup.patch(
        f"/suppliers/current/products/{p['id']}",
        json={"version": p["version"], "title_fa": "نسخه قدیمی"},
    )
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"


def test_b2b_and_private_products_not_public(live_supplier: Any, client: Any) -> None:
    sup, admin = live_supplier()
    for vis in ("b2b", "private"):
        pid = sup.post(
            "/suppliers/current/products", json=_hotel_body(sup.client, visibility=vis)
        ).json()["id"]
        sup.post(f"/suppliers/current/products/{pid}/submit")
        admin.post(f"/admin/catalog/products/{pid}/publish", json={})
        assert client.get(f"{API}/catalog/products/{pid}").status_code == 404


def test_product_idor(live_supplier: Any, supplier_owner: Any) -> None:
    sup, _ = live_supplier()
    other = supplier_owner()
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    assert other.get(f"/suppliers/current/products/{pid}").status_code == 404
    assert (
        other.patch(
            f"/suppliers/current/products/{pid}", json={"version": 1, "title_fa": "hack"}
        ).status_code
        == 404
    )
    assert other.post(f"/suppliers/current/products/{pid}/archive").status_code == 404
    assert (
        other.post(
            f"/suppliers/current/products/{pid}/inventory",
            json={"unit_code": "DBL", "unit_name": "x", "total_units": 5},
        ).status_code
        == 404
    )
    # Raw RLS: other supplier's context cannot see the draft at all.
    engine = create_engine(APP_URL)
    with engine.begin() as c:
        c.execute(text("SELECT set_config('app.supplier_id', :s, true)"), {"s": other.supplier_id})
        assert (
            c.execute(
                text("SELECT count(*) FROM travel_products WHERE id = :p"), {"p": pid}
            ).scalar_one()
            == 0
        )
    engine.dispose()


# ---------------------------------------------------------------- inventory


def test_inventory_create_update_history(live_supplier: Any) -> None:
    sup, _ = live_supplier()
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    inv = sup.post(
        f"/suppliers/current/products/{pid}/inventory",
        json={
            "unit_code": "DBL",
            "unit_name": "دوتخته",
            "service_date": "2026-05-01",
            "total_units": 10,
        },
    ).json()
    assert inv["available_units"] == 10
    dup = sup.post(
        f"/suppliers/current/products/{pid}/inventory",
        json={
            "unit_code": "DBL",
            "unit_name": "دوتخته",
            "service_date": "2026-05-01",
            "total_units": 3,
        },
    )
    assert dup.status_code == 409
    r = sup.patch(
        f"/suppliers/current/inventory/{inv['id']}",
        json={"version": inv["version"], "total_units": 12, "reason": "افزایش ظرفیت"},
    )
    assert r.status_code == 200 and r.json()["total_units"] == 12
    stale = sup.patch(
        f"/suppliers/current/inventory/{inv['id']}",
        json={"version": inv["version"], "total_units": 1},
    )
    assert stale.status_code == 409
    hist = sup.get(f"/suppliers/current/inventory/{inv['id']}/history").json()
    assert [h["change_type"] for h in hist] == ["set_total", "create"]
    assert hist[0]["delta_total"] == 2


def test_inventory_history_is_append_only(live_supplier: Any) -> None:
    sup, _ = live_supplier()
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    sup.post(
        f"/suppliers/current/products/{pid}/inventory",
        json={"unit_code": "SGL", "unit_name": "یک‌تخته", "total_units": 2},
    )
    engine = create_engine(APP_URL)
    with pytest.raises(Exception, match="permission denied"), engine.begin() as c:
        c.execute(text("SELECT set_config('app.supplier_id', :s, true)"), {"s": sup.supplier_id})
        c.execute(text("UPDATE inventory_history SET delta_total = 999"))
    engine.dispose()


def _holder(supplier_id: str, user_id: str) -> Session:
    from app.core.db import DbContext, apply_context, get_sessionmaker  # noqa: PLC0415

    db = get_sessionmaker()()
    apply_context(db, DbContext(user_id=uuid.UUID(user_id), supplier_id=uuid.UUID(supplier_id)))
    return db


def test_concurrent_holds_never_oversell(live_supplier: Any) -> None:
    from app.core.errors import InvalidState  # noqa: PLC0415
    from app.modules.catalog.service import hold_units, release_units  # noqa: PLC0415

    sup, _ = live_supplier()
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    inv = sup.post(
        f"/suppliers/current/products/{pid}/inventory",
        json={"unit_code": "DBL", "unit_name": "دوتخته", "total_units": 5},
    ).json()
    results: list[str] = []
    lock = threading.Lock()

    def worker() -> None:
        db = _holder(sup.supplier_id, sup.user_id)
        try:
            hold_units(
                db, uuid.UUID(inv["id"]), 1, supplier_id=uuid.UUID(sup.supplier_id), actor=None
            )
            db.commit()
            outcome = "ok"
        except InvalidState:
            db.rollback()
            outcome = "sold_out"
        finally:
            db.close()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 5 and results.count("sold_out") == 7
    after = sup.get(f"/suppliers/current/products/{pid}/inventory").json()[0]
    assert after["held_units"] == 5 and after["available_units"] == 0
    # Cannot shrink below committed units.
    r = sup.patch(
        f"/suppliers/current/inventory/{inv['id']}",
        json={"version": after["version"], "total_units": 4},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "below_committed"
    db = _holder(sup.supplier_id, sup.user_id)
    with pytest.raises(InvalidState):
        release_units(
            db, uuid.UUID(inv["id"]), 6, supplier_id=uuid.UUID(sup.supplier_id), actor=None
        )
    db.rollback()
    release_units(db, uuid.UUID(inv["id"]), 2, supplier_id=uuid.UUID(sup.supplier_id), actor=None)
    db.commit()
    db.close()
    hist = sup.get(f"/suppliers/current/inventory/{inv['id']}/history").json()
    assert sum(1 for h in hist if h["change_type"] == "hold") == 5
    assert any(h["change_type"] == "release" and h["delta_held"] == -2 for h in hist)


# ---------------------------------------------------------------- pricing


def test_pricing_rules_and_quote(live_supplier: Any, client: Any) -> None:
    sup, _admin, product = _published_hotel(live_supplier)
    pid = product["id"]
    base = {"valid_from": "2026-01-01", "valid_to": "2026-12-31"}
    r = sup.post(
        f"/suppliers/current/products/{pid}/pricing-rules",
        json={**base, "passenger_type": "adult", "amount": 30_000_000},
    )
    assert r.status_code == 201, r.text
    sup.post(
        f"/suppliers/current/products/{pid}/pricing-rules",
        json={**base, "passenger_type": "child", "amount": 15_000_000},
    )
    # Nowruz season, higher priority, unit-specific.
    sup.post(
        f"/suppliers/current/products/{pid}/pricing-rules",
        json={
            "valid_from": "2026-03-15",
            "valid_to": "2026-04-05",
            "unit_code": "DBL",
            "passenger_type": "adult",
            "amount": 55_000_000,
            "priority": 10,
        },
    )
    # B2B-only rule must not leak into B2C quotes.
    sup.post(
        f"/suppliers/current/products/{pid}/pricing-rules",
        json={**base, "passenger_type": "adult", "amount": 1, "channel": "b2b", "priority": 100},
    )
    q = client.get(
        f"{API}/catalog/products/{pid}/quote",
        params={"service_date": "2026-06-01", "adults": 2, "children": 1},
    ).json()
    assert q["total"] == 2 * 30_000_000 + 15_000_000 and q["is_final"] is False
    q = client.get(
        f"{API}/catalog/products/{pid}/quote",
        params={"service_date": "2026-03-20", "adults": 1, "unit_code": "DBL"},
    ).json()
    assert q["total"] == 55_000_000
    q = client.get(
        f"{API}/catalog/products/{pid}/quote",
        params={"service_date": "2026-03-20", "adults": 1, "unit_code": "SGL"},
    ).json()
    assert q["total"] == 30_000_000
    r = client.get(
        f"{API}/catalog/products/{pid}/quote", params={"service_date": "2026-06-01", "infants": 1}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "price_unavailable"
    r = client.get(
        f"{API}/catalog/products/{pid}/quote", params={"service_date": "2028-01-01", "adults": 1}
    )
    assert r.json()["error"]["code"] == "date_out_of_range"
    # Negative amounts and float amounts are rejected.
    bad = sup.post(
        f"/suppliers/current/products/{pid}/pricing-rules",
        json={**base, "passenger_type": "adult", "amount": -5},
    )
    assert bad.status_code == 422
    bad = sup.post(
        f"/suppliers/current/products/{pid}/pricing-rules",
        json={**base, "passenger_type": "adult", "amount": 10.5},
    )
    assert bad.status_code == 422


def test_operator_role_cannot_price_or_edit(live_supplier: Any, login: Any) -> None:
    sup, _ = live_supplier()
    op = login()
    sup.post(
        "/suppliers/current/members", json={"mobile": op.mobile, "role_code": "supplier_operator"}
    )
    op.supplier_id = sup.supplier_id
    pid = sup.post("/suppliers/current/products", json=_hotel_body(sup.client)).json()["id"]
    assert (
        op.post(
            f"/suppliers/current/products/{pid}/pricing-rules",
            json={
                "passenger_type": "adult",
                "amount": 1,
                "valid_from": "2026-01-01",
                "valid_to": "2026-02-01",
            },
        ).status_code
        == 403
    )
    assert op.post("/suppliers/current/products", json=_hotel_body(sup.client)).status_code == 403
    r = op.post(
        f"/suppliers/current/products/{pid}/inventory",
        json={"unit_code": "DBL", "unit_name": "دوتخته", "total_units": 2},
    )
    assert r.status_code == 201
