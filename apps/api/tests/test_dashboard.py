"""Agency home KPIs: counts follow real data, wallet only for finance roles, tenant-scoped."""

from __future__ import annotations

import uuid
from typing import Any

from tests.test_bookings import B2B_UNIT, body, book, product
from tests.test_finance import pay, topup
from tests.test_marketplace import verified_agency


def test_agency_dashboard_counts(agency_owner: Any, live_supplier: Any, login: Any) -> None:
    sup, admin = live_supplier()
    a = verified_agency(agency_owner, admin)
    d = a.get("/agencies/current/dashboard").json()
    assert d["bookings"]["month_count"] == 0 and d["wallet"]["balance"] == 0
    assert d["subscription_status"] is None

    pid, _ = product(sup, admin)
    topup(a, B2B_UNIT)
    paid = book(a, body(pid)).json()
    assert pay(a, paid["id"]).status_code == 200
    book(a, body(pid))  # confirmed, unpaid
    c = a.post("/agencies/current/crm/customers", json={"name": "مشتری داشبورد"}).json()
    a.post(
        f"/agencies/current/crm/customers/{c['id']}/activities",
        json={"kind": "task", "body": "پیگیری", "due_at": "2020-01-01T00:00:00Z"},
    )
    a.post(
        "/agencies/current/support/tickets",
        data={"subject": "سوال", "category": "other", "body": "متن"},
    )

    d = a.get("/agencies/current/dashboard").json()
    k = d["bookings"]
    assert k["month_count"] == 2 and k["month_confirmed_amount"] == 2 * B2B_UNIT
    assert k["unpaid_confirmed"] == 1 and k["pending_supplier"] == 0
    assert d["wallet"]["balance"] == 0
    assert (d["my_open_tasks"], d["overdue_tasks"], d["open_tickets"]) == (1, 1, 1)
    assert d["active_disputes"] == 0

    # an agent sees counts but not the wallet; another agency sees nothing of this one
    m = "0913" + f"{uuid.uuid4().int % 10_000_000:07d}"
    a.post("/agencies/current/members", json={"mobile": m, "role_code": "agency_agent"})
    agent = login(m)
    agent.agency_id = a.agency_id
    ad = agent.get("/agencies/current/dashboard").json()
    assert ad["wallet"] is None and ad["bookings"]["month_count"] == 2
    assert ad["my_open_tasks"] == 0
    other = agency_owner().get("/agencies/current/dashboard").json()
    assert other["bookings"]["month_count"] == 0 and other["open_tickets"] == 0
