"""TravelNet load test (Phase 10). Standard library + httpx only.

    # public search / catalogue (anonymous)
    python tests/load/loadtest.py search --base http://localhost:8000 --concurrency 32 --seconds 30

    # concurrent booking of one product: never more confirmations than units
    python tests/load/loadtest.py booking --base http://localhost:8000 \
        --token "$AGENCY_ACCESS_TOKEN" --agency "$AGENCY_ID" --product "$PRODUCT_ID" \
        --date 2027-01-09 --requests 60

Run against a staging copy, never production: the booking scenario creates real bookings.
Prints throughput and latency percentiles as JSON.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time
import uuid
from collections import Counter
from typing import Any

import httpx

SEARCHES: list[tuple[str, dict[str, Any]]] = [
    ("/api/v1/catalog/products", {}),
    ("/api/v1/catalog/products", {"service_type": "hotel"}),
    ("/api/v1/catalog/products", {"q": "هتل"}),
    ("/api/v1/catalog/products", {"service_type": "hotel", "page": 2}),
    ("/api/v1/catalog/products", {"on": "2027-01-09", "service_type": "hotel"}),
    ("/api/v1/reference/cities", {"q": "اصفهان"}),
    ("/api/v1/reference/provinces", {}),
]


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return round(s[min(len(s) - 1, int(len(s) * p))] * 1000, 1)


def summary(name: str, lat: list[float], codes: Counter[int], elapsed: float) -> dict[str, Any]:
    return {
        "scenario": name,
        "requests": len(lat),
        "seconds": round(elapsed, 1),
        "rps": round(len(lat) / elapsed, 1) if elapsed else 0,
        "p50_ms": pct(lat, 0.50),
        "p95_ms": pct(lat, 0.95),
        "p99_ms": pct(lat, 0.99),
        "mean_ms": round(statistics.mean(lat) * 1000, 1) if lat else 0,
        "status_codes": dict(sorted(codes.items())),
    }


async def search(base: str, concurrency: int, seconds: float) -> dict[str, Any]:
    lat: list[float] = []
    codes: Counter[int] = Counter()
    stop = time.monotonic() + seconds

    async def worker(client: httpx.AsyncClient) -> None:
        while time.monotonic() < stop:
            path, params = random.choice(SEARCHES)
            t = time.perf_counter()
            r = await client.get(base + path, params=params)
            lat.append(time.perf_counter() - t)
            codes[r.status_code] += 1

    start = time.monotonic()
    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=concurrency)) as c:
        await asyncio.gather(*(worker(c) for _ in range(concurrency)))
    return summary("search", lat, codes, time.monotonic() - start)


async def booking(
    base: str, token: str, agency: str, product: str, day: str, n: int
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}", "X-Agency-ID": agency}
    body = {
        "items": [{"product_id": product, "service_date": day, "units": 1}],
        "adults": 1,
        "contact_name": "آزمون بار",
        "contact_mobile": "09120000000",
        "passengers": [
            {
                "pax_type": "adult",
                "first_name": "آزمون",
                "last_name": "بار",
                "document_type": "national_id",
                "document_number": "0013542419",
            }
        ],
    }
    lat: list[float] = []
    codes: Counter[int] = Counter()
    statuses: Counter[str] = Counter()

    async def one(client: httpx.AsyncClient) -> None:
        t = time.perf_counter()
        r = await client.post(
            f"{base}/api/v1/agencies/current/bookings",
            json=body,
            headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        )
        lat.append(time.perf_counter() - t)
        codes[r.status_code] += 1
        if r.status_code in (200, 201):
            statuses[r.json()["status"]] += 1

    start = time.monotonic()
    async with httpx.AsyncClient(timeout=60, limits=httpx.Limits(max_connections=n)) as c:
        await asyncio.gather(*(one(c) for _ in range(n)))
    out = summary("booking", lat, codes, time.monotonic() - start)
    out["booking_status"] = dict(statuses)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["search", "booking"])
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--seconds", type=float, default=20)
    ap.add_argument("--token")
    ap.add_argument("--agency")
    ap.add_argument("--product")
    ap.add_argument("--date")
    ap.add_argument("--requests", type=int, default=50)
    a = ap.parse_args()
    if a.scenario == "search":
        result = asyncio.run(search(a.base.rstrip("/"), a.concurrency, a.seconds))
    else:
        if not (a.token and a.agency and a.product and a.date):
            ap.error("booking needs --token --agency --product --date")
        result = asyncio.run(
            booking(a.base.rstrip("/"), a.token, a.agency, a.product, a.date, a.requests)
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
