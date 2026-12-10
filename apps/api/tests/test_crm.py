"""Agency CRM: customers, encrypted national IDs with audited reveal, contacts, activities and
tasks, bookings matched by mobile, permissions and tenant isolation."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import create_engine, text

from tests.conftest import APP_URL, Actor
from tests.test_bookings import body, book, national_id, product
from tests.test_marketplace import verified_agency

CRM = "/agencies/current/crm"


def mobile() -> str:
    return "0935" + f"{uuid.uuid4().int % 10_000_000:07d}"


def customer(a: Actor, **kw: Any) -> dict[str, Any]:
    r = a.post(f"{CRM}/customers", json={"name": "مریم احمدی", "mobile": mobile(), **kw})
    assert r.status_code == 201, r.text
    return dict(r.json())


def add_member(a: Actor, login: Any, role: str) -> Actor:
    m = mobile()
    r = a.post("/agencies/current/members", json={"mobile": m, "role_code": role})
    assert r.status_code == 201, r.text
    u: Actor = login(m)
    u.agency_id = a.agency_id
    return u


def test_customer_crud_and_national_id(agency_owner: Any, platform_admin: Any) -> None:
    a = agency_owner()
    nid = national_id()
    c = customer(a, national_id=nid, tags=["VIP", " vip ", "VIP"], source="referral")
    assert c["national_id_last4"] == nid[-4:] and "national_id" not in c
    assert c["tags"] == ["VIP", "vip"] and c["contacts"] == [] and c["bookings_count"] == 0

    # the stored value is ciphertext, never the ID itself
    admin = platform_admin()
    eng = create_engine(APP_URL)
    try:
        with eng.begin() as conn:
            conn.execute(text("SELECT set_config('app.is_platform', 'on', true)"))
            raw = conn.execute(
                text("SELECT national_id_enc FROM crm_customers WHERE id = :i"), {"i": c["id"]}
            ).scalar_one()
    finally:
        eng.dispose()
    assert raw and nid not in str(raw)

    r = a.post(f"{CRM}/customers/{c['id']}/national-id")
    assert r.status_code == 200 and r.json()["national_id"] == nid
    logs = admin.get(
        f"/admin/audit-logs?agency_id={a.agency_id}&action=crm.customer.national_id_viewed"
    ).json()
    assert logs["total"] == 1

    # duplicate mobile in the same agency, invalid inputs
    r = a.post(f"{CRM}/customers", json={"name": "تکراری", "mobile": c["mobile"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "customer_exists"
    assert (
        a.post(f"{CRM}/customers", json={"name": "x", "national_id": "1234567890"}).status_code
        == 422
    )
    assert a.post(f"{CRM}/customers", json={"name": "علی", "mobile": "12"}).status_code == 422

    # update with optimistic version; filters
    r = a.patch(f"{CRM}/customers/{c['id']}", json={"version": c["version"], "status": "active"})
    assert r.status_code == 200 and r.json()["status"] == "active"
    r = a.patch(f"{CRM}/customers/{c['id']}", json={"version": c["version"], "city": "یزد"})
    assert r.status_code == 409
    customer(a, name="شرکت آلفا", kind="company")
    assert a.get(f"{CRM}/customers").json()["total"] == 2
    assert a.get(f"{CRM}/customers", params={"q": "آلفا"}).json()["total"] == 1
    assert a.get(f"{CRM}/customers", params={"tag": "VIP"}).json()["total"] == 1
    assert a.get(f"{CRM}/customers", params={"status": "active"}).json()["total"] == 1


def test_contacts_activities_tasks_and_assignee(agency_owner: Any, login: Any) -> None:
    a = agency_owner()
    agent = add_member(a, login, "agency_agent")
    c = customer(a, kind="company", name="شرکت بتا")

    r = a.post(f"{CRM}/customers/{c['id']}/contacts", json={"full_name": "رضا", "mobile": mobile()})
    assert r.status_code == 201
    contact = r.json()
    r = a.post(f"{CRM}/customers/{c['id']}/activities", json={"kind": "note", "body": "تماس اول"})
    assert r.status_code == 201
    r = a.post(
        f"{CRM}/customers/{c['id']}/activities",
        json={"kind": "task", "body": "ارسال پیش‌فاکتور", "due_at": "2027-01-05T08:00:00Z"},
    )
    task = r.json()
    # a due date only makes sense on a task: dropped elsewhere
    r = a.post(
        f"{CRM}/customers/{c['id']}/activities",
        json={"kind": "note", "body": "x", "due_at": "2027-01-05T08:00:00Z"},
    )
    assert r.status_code == 201 and r.json()["due_at"] is None

    # assign to a member: ok; to an outsider: refused
    outsider = agency_owner()
    r = a.patch(
        f"{CRM}/customers/{c['id']}",
        json={"version": c["version"], "assigned_to": outsider.user_id},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_assignee"
    r = a.patch(
        f"{CRM}/customers/{c['id']}", json={"version": c["version"], "assigned_to": agent.user_id}
    )
    assert r.status_code == 200 and r.json()["assignee"]["id"] == agent.user_id
    assert agent.get(f"{CRM}/customers", params={"mine": "true"}).json()["total"] == 1
    assert a.get(f"{CRM}/customers", params={"mine": "true"}).json()["total"] == 0

    tasks = agent.get(f"{CRM}/tasks").json()
    assert [t["id"] for t in tasks] == [task["id"]] and tasks[0]["customer_name"] == "شرکت بتا"
    r = agent.post(f"{CRM}/tasks/{task['id']}/done")
    assert r.status_code == 200 and r.json()["done_at"]
    assert agent.get(f"{CRM}/tasks").json() == []
    r = agent.post(f"{CRM}/tasks/{task['id']}/done", params={"done": "false"})
    assert r.json()["done_at"] is None

    d = a.get(f"{CRM}/customers/{c['id']}").json()
    assert len(d["contacts"]) == 1 and len(d["activities"]) == 3
    r = a.delete(f"{CRM}/customers/{c['id']}/contacts/{contact['id']}")
    assert r.status_code == 204
    assert a.get(f"{CRM}/customers/{c['id']}").json()["contacts"] == []

    # the accountant role has no CRM access
    acc = add_member(a, login, "agency_accountant")
    assert acc.get(f"{CRM}/customers").status_code == 403


def test_customer_bookings_by_mobile(agency_owner: Any, live_supplier: Any) -> None:
    sup, admin = live_supplier()
    a = verified_agency(agency_owner, admin)
    pid, _ = product(sup, admin)
    m = mobile()
    c = customer(a, mobile=m)
    assert book(a, body(pid, contact_mobile=m)).status_code == 201
    assert book(a, body(pid)).status_code == 201  # contact = the owner, not this customer
    rows = a.get(f"{CRM}/customers/{c['id']}/bookings").json()
    assert len(rows) == 1
    assert a.get(f"{CRM}/customers/{c['id']}").json()["bookings_count"] == 1


def test_tenant_isolation(agency_owner: Any) -> None:
    a, b = agency_owner(), agency_owner()
    c = customer(a, national_id=national_id())
    task = a.post(
        f"{CRM}/customers/{c['id']}/activities", json={"kind": "task", "body": "پیگیری"}
    ).json()
    # the same mobile is fine in another agency
    assert (
        b.post(f"{CRM}/customers", json={"name": "مریم", "mobile": c["mobile"]}).status_code == 201
    )
    assert b.get(f"{CRM}/customers").json()["total"] == 1
    for r in (
        b.get(f"{CRM}/customers/{c['id']}"),
        b.post(f"{CRM}/customers/{c['id']}/national-id"),
        b.patch(f"{CRM}/customers/{c['id']}", json={"version": 1, "name": "هک"}),
        b.post(f"{CRM}/customers/{c['id']}/contacts", json={"full_name": "هک"}),
        b.post(f"{CRM}/tasks/{task['id']}/done"),
    ):
        assert r.status_code == 404, r.text

    eng = create_engine(APP_URL)
    try:
        with eng.begin() as conn:
            conn.execute(text("SELECT set_config('app.agency_id', :a, true)"), {"a": b.agency_id})
            conn.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": b.user_id})
            for t in ("crm_customers", "crm_activities"):
                sql = f"SELECT count(*) FROM {t} WHERE agency_id = :a"  # noqa: S608
                n = conn.execute(text(sql), {"a": a.agency_id}).scalar_one()
                assert n == 0, t
    finally:
        eng.dispose()
