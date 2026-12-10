from fastapi.testclient import TestClient


def test_liveness_and_readiness(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["checks"] == {"database": "ok", "redis": "ok"}


def test_request_id_and_security_headers(client: TestClient) -> None:
    r = client.get("/healthz", headers={"X-Request-ID": "abcdef123456"})
    assert r.headers["X-Request-ID"] == "abcdef123456"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    # Malformed request ids are replaced, not echoed (header injection).
    r = client.get("/healthz", headers={"X-Request-ID": "bad id <script>"})
    assert r.headers["X-Request-ID"] != "bad id <script>"


def test_error_envelope(client: TestClient) -> None:
    r = client.get("/api/v1/users/me")
    assert r.status_code == 401
    body = r.json()["error"]
    assert body["code"] == "unauthorized"
    assert body["request_id"]


def test_openapi_published(client: TestClient) -> None:
    spec = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/auth/otp/request" in spec["paths"]
