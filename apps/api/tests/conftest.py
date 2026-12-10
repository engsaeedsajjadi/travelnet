"""Integration test harness: real PostgreSQL (with RLS, app role) + real Redis."""

from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pyotp
import pytest

PG_HOST = os.environ.get("TEST_PG_HOST", "localhost")
PG_PORT = os.environ.get("TEST_PG_PORT", "5432")
TEST_DB = os.environ.get("TEST_PG_DB", "travelnet_test")
OWNER_URL = f"postgresql+psycopg://travelnet_owner:travelnet_owner@{PG_HOST}:{PG_PORT}/{TEST_DB}"
APP_URL = f"postgresql+psycopg://travelnet_app:travelnet_app@{PG_HOST}:{PG_PORT}/{TEST_DB}"

os.environ.update(
    {
        "APP_ENV": "test",
        "DATABASE_URL": APP_URL,
        "MIGRATION_DATABASE_URL": OWNER_URL,
        "REDIS_URL": os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"),
        "SMS_PROVIDER": "memory",
        "LOG_JSON": "false",
        "LOG_LEVEL": "WARNING",
        "JWT_SECRET": "test-secret-0123456789abcdef0123456789abcdef",
        "STORAGE_LOCAL_PATH": tempfile.mkdtemp(prefix="travelnet-test-storage-"),
    }
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.core.ratelimit import get_redis  # noqa: E402
from app.integrations.sms.base import InMemorySmsProvider, set_sms_provider  # noqa: E402
from app.main import create_app  # noqa: E402

API = "/api/v1"
SEED_TABLES = {"permissions", "roles", "role_permissions", "alembic_version", "provinces", "cities"}


@pytest.fixture(scope="session")
def owner_engine() -> Iterator[Any]:
    engine = create_engine(OWNER_URL)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean(owner_engine: Any) -> Iterator[None]:
    with owner_engine.begin() as c:
        tables = [
            r[0]
            for r in c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))
        ]
        wipe = [t for t in tables if t not in SEED_TABLES]
        if wipe:
            c.execute(text(f"TRUNCATE {', '.join(wipe)} CASCADE"))
    get_redis().flushdb()
    yield


@pytest.fixture
def sms() -> Iterator[InMemorySmsProvider]:
    provider = InMemorySmsProvider()
    set_sms_provider(provider)
    yield provider
    set_sms_provider(None)


@pytest.fixture
def client(sms: InMemorySmsProvider) -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


@dataclass
class Actor:
    client: TestClient
    mobile: str
    access: str
    refresh: str
    user_id: str
    agency_id: str | None = None
    supplier_id: str | None = None

    def h(self, agency: str | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.access}"}
        aid = agency or self.agency_id
        if aid:
            headers["X-Agency-ID"] = aid
        if self.supplier_id:
            headers["X-Supplier-ID"] = self.supplier_id
        return headers

    def get(self, path: str, **kw: Any) -> Any:
        return self.client.get(API + path, headers=kw.pop("headers", self.h()), **kw)

    def post(self, path: str, **kw: Any) -> Any:
        return self.client.post(API + path, headers=kw.pop("headers", self.h()), **kw)

    def patch(self, path: str, **kw: Any) -> Any:
        return self.client.patch(API + path, headers=kw.pop("headers", self.h()), **kw)

    def delete(self, path: str, **kw: Any) -> Any:
        return self.client.delete(API + path, headers=kw.pop("headers", self.h()), **kw)


def random_mobile() -> str:
    return "0912" + f"{uuid.uuid4().int % 10_000_000:07d}"


@pytest.fixture
def login(client: TestClient, sms: InMemorySmsProvider) -> Any:
    def _login(mobile: str | None = None, full_name: str = "کاربر آزمایشی") -> Actor:
        mobile = mobile or random_mobile()
        r = client.post(f"{API}/auth/otp/request", json={"mobile": mobile})
        assert r.status_code == 202, r.text
        e164 = "+98" + mobile[1:]
        code = sms.last_code_for(e164)
        r = client.post(
            f"{API}/auth/otp/verify", json={"mobile": mobile, "code": code, "full_name": full_name}
        )
        assert r.status_code == 200, r.text
        tok = r.json()
        me = client.get(
            f"{API}/users/me", headers={"Authorization": f"Bearer {tok['access_token']}"}
        ).json()
        return Actor(client, mobile, tok["access_token"], tok["refresh_token"], me["id"])

    return _login


AGENCY_PAYLOAD = {
    "name_fa": "آژانس مسافرتی نمونه",
    "legal_name": "شرکت خدمات مسافرتی نمونه",
    "province_code": "THR",
    "city": "تهران",
}


@pytest.fixture
def agency_owner(login: Any) -> Any:
    def _make(slug: str | None = None) -> Actor:
        actor = login()
        body = {**AGENCY_PAYLOAD, "slug": slug or f"ag-{uuid.uuid4().hex[:10]}"}
        r = actor.post("/agencies", json=body, headers=actor.h())
        assert r.status_code == 201, r.text
        actor.agency_id = r.json()["id"]
        return actor

    return _make


@pytest.fixture
def platform_admin(login: Any, owner_engine: Any) -> Any:
    """A platform user with the given role, TOTP MFA enabled and verified on the session."""

    def _make(role: str = "platform_super_admin") -> Actor:
        actor = login()
        secret = pyotp.random_base32()
        with owner_engine.begin() as c:
            c.execute(
                text(
                    "INSERT INTO user_platform_roles (user_id, role_id) "
                    "SELECT :u, id FROM roles WHERE code = :r AND scope = 'platform'"
                ),
                {"u": actor.user_id, "r": role},
            )
            c.execute(
                text("UPDATE users SET mfa_enabled = true, mfa_totp_secret = :s WHERE id = :u"),
                {"s": secret, "u": actor.user_id},
            )
        r = actor.post("/auth/mfa/verify", json={"code": pyotp.TOTP(secret).now()})
        assert r.status_code == 204, r.text
        return actor

    return _make


SUPPLIER_PAYLOAD = {
    "kind": "hotel",
    "name_fa": "هتل نمونه",
    "legal_name": "شرکت هتلداری نمونه",
    "province_code": "ISF",
    "capabilities": [
        {"service_type": "hotel", "booking_mode": "instant"},
        {"service_type": "tour", "booking_mode": "request"},
    ],
}


@pytest.fixture
def supplier_owner(login: Any) -> Any:
    def _make(**overrides: Any) -> Actor:
        actor = login()
        body = {**SUPPLIER_PAYLOAD, "slug": f"sp-{uuid.uuid4().hex[:10]}", **overrides}
        r = actor.post("/suppliers", json=body)
        assert r.status_code == 201, r.text
        actor.supplier_id = r.json()["id"]
        return actor

    return _make


@pytest.fixture
def live_supplier(supplier_owner: Any, platform_admin: Any) -> Any:
    """A verified supplier with an active platform contract, plus the admin who approved it."""

    def _make() -> tuple[Actor, Actor]:
        sup = supplier_owner()
        admin = platform_admin()
        r = admin.post(f"/admin/suppliers/{sup.supplier_id}/verify", json={"reason": "مدارک کامل"})
        assert r.status_code == 200, r.text
        r = admin.post(
            f"/admin/suppliers/{sup.supplier_id}/contracts",
            json={
                "reference": f"C-{uuid.uuid4().hex[:6]}",
                "commission_bps": 800,
                "valid_from": "2026-01-01",
            },
        )
        assert r.status_code == 201, r.text
        r = admin.post(
            f"/admin/supplier-contracts/{r.json()['id']}/status",
            json={"status": "active", "reason": "امضا شد"},
        )
        assert r.status_code == 200, r.text
        return sup, admin

    return _make
