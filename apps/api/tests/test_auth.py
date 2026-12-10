from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.integrations.sms.base import InMemorySmsProvider
from tests.conftest import API, random_mobile


def test_otp_registration_creates_verified_user(
    client: TestClient, sms: InMemorySmsProvider
) -> None:
    mobile = "۰۹۱۲۳۴۵۶۷۸۹"  # Persian digits accepted
    r = client.post(f"{API}/auth/otp/request", json={"mobile": mobile})
    assert r.status_code == 202
    assert r.json()["sms_provider_is_sandbox"] is True
    code = sms.last_code_for("+989123456789")
    r = client.post(f"{API}/auth/otp/verify", json={"mobile": "09123456789", "code": code})
    assert r.status_code == 200, r.text
    tok = r.json()
    assert tok["is_new_user"] is True
    me = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert me.json()["mobile"] == "+989123456789"
    assert me.json()["mobile_verified_at"] is not None


def test_invalid_mobile_rejected(client: TestClient) -> None:
    r = client.post(f"{API}/auth/otp/request", json={"mobile": "0812345678"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_otp_wrong_code_and_attempt_limit(client: TestClient, sms: InMemorySmsProvider) -> None:
    mobile = random_mobile()
    client.post(f"{API}/auth/otp/request", json={"mobile": mobile})
    real = sms.last_code_for("+98" + mobile[1:])
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(5):
        r = client.post(f"{API}/auth/otp/verify", json={"mobile": mobile, "code": wrong})
        assert r.status_code == 401
    # After max attempts even the right code is refused.
    r = client.post(f"{API}/auth/otp/verify", json={"mobile": mobile, "code": real})
    assert r.status_code == 401


def test_otp_single_use(client: TestClient, sms: InMemorySmsProvider) -> None:
    mobile = random_mobile()
    client.post(f"{API}/auth/otp/request", json={"mobile": mobile})
    code = sms.last_code_for("+98" + mobile[1:])
    assert (
        client.post(f"{API}/auth/otp/verify", json={"mobile": mobile, "code": code}).status_code
        == 200
    )
    assert (
        client.post(f"{API}/auth/otp/verify", json={"mobile": mobile, "code": code}).status_code
        == 401
    )


def test_otp_request_rate_limited(client: TestClient) -> None:
    mobile = random_mobile()
    codes = [
        client.post(f"{API}/auth/otp/request", json={"mobile": mobile}).status_code
        for _ in range(4)
    ]
    assert codes == [202, 202, 202, 429]


def test_refresh_rotation_and_reuse_detection(login: Any, client: TestClient) -> None:
    a = login()
    r1 = client.post(f"{API}/auth/refresh", json={"refresh_token": a.refresh})
    assert r1.status_code == 200
    new_refresh = r1.json()["refresh_token"]
    assert new_refresh != a.refresh
    # Replaying the old token revokes the whole session.
    r2 = client.post(f"{API}/auth/refresh", json={"refresh_token": a.refresh})
    assert r2.status_code == 401
    assert r2.json()["error"]["code"] == "refresh_reuse_detected"
    r3 = client.post(f"{API}/auth/refresh", json={"refresh_token": new_refresh})
    assert r3.status_code == 401
    assert a.get("/users/me").status_code == 401  # access token dead too


def test_logout_revokes_access(login: Any) -> None:
    a = login()
    assert a.post("/auth/logout").status_code == 204
    assert a.get("/users/me").status_code == 401


def test_password_login_and_change(login: Any, client: TestClient) -> None:
    a = login()
    assert a.post("/users/me/password", json={"new_password": "weakpassword1"}).status_code == 422
    assert a.post("/users/me/password", json={"new_password": "Str0ngPassw0rd"}).status_code == 204
    bad = client.post(
        f"{API}/auth/password/login", json={"mobile": a.mobile, "password": "nope-nope-nope"}
    )
    assert bad.status_code == 401
    ok = client.post(
        f"{API}/auth/password/login", json={"mobile": a.mobile, "password": "Str0ngPassw0rd"}
    )
    assert ok.status_code == 200
    # Changing password requires the current one.
    assert a.post("/users/me/password", json={"new_password": "An0therPassw0rd"}).status_code == 401
    hist = a.get("/users/me/login-history").json()
    assert {h["method"] for h in hist} >= {"otp", "password"}
    assert any(h["success"] is False for h in hist)


def test_password_login_unknown_user_same_error(client: TestClient) -> None:
    r = client.post(
        f"{API}/auth/password/login", json={"mobile": random_mobile(), "password": "whatever123A"}
    )
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "bad_credentials"


def test_session_list_and_revoke_other_device(
    login: Any, client: TestClient, sms: InMemorySmsProvider
) -> None:
    a = login()
    # second device
    client.post(f"{API}/auth/otp/request", json={"mobile": a.mobile})
    code = sms.last_code_for("+98" + a.mobile[1:])
    second = client.post(f"{API}/auth/otp/verify", json={"mobile": a.mobile, "code": code}).json()
    sessions = a.get("/auth/sessions").json()
    assert len(sessions) == 2
    assert sum(s["is_current"] for s in sessions) == 1
    assert a.delete(f"/auth/sessions/{second['session_id']}").status_code == 204
    r = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {second['access_token']}"})
    assert r.status_code == 401


def test_tampered_token_rejected(login: Any, client: TestClient) -> None:
    a = login()
    head, payload, sig = a.access.split(".")
    forged = f"{head}.{payload}.{sig[::-1]}"
    r = client.get(f"{API}/users/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401


def test_update_profile(login: Any) -> None:
    a = login()
    r = a.patch("/users/me", json={"full_name": "سعید", "email": "Test@Example.com"})
    assert r.status_code == 200
    assert r.json()["email"] == "test@example.com"
    b = login()
    assert b.patch("/users/me", json={"email": "test@example.com"}).status_code == 409
