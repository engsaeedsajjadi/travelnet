"""Release security checks (Phase 10): every API operation refuses anonymous callers unless it
is on the explicit public list, and error responses never leak internals."""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi.testclient import TestClient

# Operations that are public on purpose (login, public catalogue and search, reference data,
# the payment callback, health). Anything else answering an anonymous caller is a defect.
PUBLIC = {
    ("POST", "/api/v1/auth/otp/request"),
    ("POST", "/api/v1/auth/otp/verify"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/password/login"),
}
PUBLIC_PREFIXES = (
    "/api/v1/catalog",
    "/api/v1/search",
    "/api/v1/reference",
    "/api/v1/public",
)
SAFE_ANON = {401, 403, 404, 405, 422}


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def test_every_operation_requires_auth_unless_public(client: TestClient) -> None:
    spec: dict[str, Any] = client.get("/api/v1/openapi.json").json()
    answered: list[str] = []
    checked = 0
    for path, ops in spec["paths"].items():
        for method in ops:
            m = method.upper()
            if (m, path) in PUBLIC or path.startswith(PUBLIC_PREFIXES):
                continue
            checked += 1
            r = client.request(m, _fill(path), json={})
            if r.status_code not in SAFE_ANON:
                answered.append(f"{m} {path} -> {r.status_code}")
    assert checked > 200  # the whole API, not a sample
    assert answered == []


def test_bearer_garbage_and_foreign_tenant_header_are_refused(client: TestClient) -> None:
    h = {"Authorization": "Bearer not-a-token", "X-Agency-ID": str(uuid.uuid4())}
    r = client.get("/api/v1/agencies/current", headers=h)
    assert r.status_code == 401
    body = r.json()
    assert set(body) == {"error"} and "Traceback" not in r.text


def test_unknown_route_and_bad_json_do_not_leak(client: TestClient) -> None:
    r = client.get("/api/v1/does-not-exist")
    assert r.status_code == 404 and "error" in r.json()
    r = client.post(
        "/api/v1/auth/otp/request",
        content=b"{not json",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 422
    assert "Traceback" not in r.text and "sqlalchemy" not in r.text.lower()
