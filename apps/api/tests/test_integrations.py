"""Configurable integration adapters: crypto, HTTP SMS, sandbox payment, provider resilience,
production guards, admin status, document uploads."""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.crypto import decrypt_json, encrypt_json
from app.integrations.payments.base import PaymentStatus, SandboxPaymentGateway
from app.integrations.sms import base as sms_base
from app.integrations.travel.base import (
    CircuitBreaker,
    CircuitOpen,
    ConnectionConfig,
    Operation,
    ProviderError,
    ProviderUnavailable,
    SearchQuery,
    ServiceType,
    call_provider,
)
from app.integrations.travel.sandbox import SandboxTravelProvider
from tests.conftest import API

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32

# ---------------------------------------------------------------- crypto


def test_credentials_encryption_roundtrip_and_aad_binding() -> None:
    token = encrypt_json({"user": "u", "password": "p@ss"}, aad="row-1")
    assert "p@ss" not in token and token.startswith("k1:")
    assert decrypt_json(token, aad="row-1") == {"user": "u", "password": "p@ss"}
    with pytest.raises(Exception):  # noqa: B017  (cryptography InvalidTag)
        decrypt_json(token, aad="row-2")
    assert encrypt_json({"a": 1}, aad="x") != encrypt_json({"a": 1}, aad="x")  # random nonce


# ---------------------------------------------------------------- HTTP SMS adapter


def _sms_settings(**kw: Any) -> Settings:
    base = {
        "jwt_secret": "x" * 40,
        "sms_provider": "http",
        "sms_http_url": "https://sms.example.test/send",
        "sms_http_api_key": "KEY123",
        "sms_http_sender": "3000",
        "sms_http_otp_template": "login",
    }
    return Settings(**{**base, **kw})


def test_http_sms_builds_configured_request(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(sms_base, "get_settings", _sms_settings)
    p = sms_base.HttpSmsProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    p.send_otp("+989121234567", "123456")
    req = seen[0]
    assert req.method == "POST" and str(req.url) == "https://sms.example.test/send"
    assert req.headers["Authorization"] == "Bearer KEY123"
    body = json.loads(req.content)
    flat = json.dumps(body, ensure_ascii=False)
    assert "123456" in flat and ("+989121234567" in flat or "09121234567" in flat)


def test_http_sms_template_injection_is_inert(monkeypatch: pytest.MonkeyPatch) -> None:
    tpl = '{"to": "{mobile_local}", "text": "{message}"}'
    monkeypatch.setattr(
        sms_base,
        "get_settings",
        lambda: _sms_settings(
            sms_http_body_template=tpl, sms_otp_message='code "}{code}', sms_http_method="POST"
        ),
    )
    p = sms_base.HttpSmsProvider(
        client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    )
    req = p.build_request("+989121234567", "999999")
    body = json.loads(req.content)
    assert set(body) == {"to", "text"}
    assert body["to"] == "09121234567" and body["text"] == 'code "}999999'


def test_http_sms_get_mode_and_custom_auth(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sms_base,
        "get_settings",
        lambda: _sms_settings(
            sms_http_method="GET",
            sms_http_auth_header="X-API-KEY",
            sms_http_auth_scheme="",
            sms_http_body_template='{"receptor": "{mobile_local}", "token": "{code}"}',
        ),
    )
    p = sms_base.HttpSmsProvider(
        client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    )
    req = p.build_request("+989121234567", "111222")
    assert req.method == "GET" and req.headers["X-API-KEY"] == "KEY123"
    assert req.url.params["receptor"] == "09121234567" and req.url.params["token"] == "111222"


@pytest.mark.parametrize("status", [401, 500])
def test_http_sms_failure_maps_to_503(
    monkeypatch: pytest.MonkeyPatch, client: Any, status: int
) -> None:
    monkeypatch.setattr(sms_base, "get_settings", _sms_settings)
    p = sms_base.HttpSmsProvider(
        client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status)))
    )
    sms_base.set_sms_provider(p)
    r = client.post(f"{API}/auth/otp/request", json={"mobile": "09121112233"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "sms_unavailable"


def test_http_sms_requires_url_and_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        sms_base, "get_settings", lambda: Settings(jwt_secret="x" * 40, sms_provider="http")
    )
    with pytest.raises(RuntimeError):
        sms_base.HttpSmsProvider()


# ---------------------------------------------------------------- production guards


def _prod(**kw: Any) -> Settings:
    base = {
        "app_env": "production",
        "jwt_secret": "a" * 64,
        "otp_pepper": "b" * 64,
        "sms_provider": "http",
        "sms_http_url": "https://sms.example.test",
        "sms_http_api_key": "k",
        "payment_gateway": "disabled",
        "credentials_kek": "cmVhbC1rZXktMzItYnl0ZXMtLS0tLS0tLS0tLS0tLS0=",
        "allow_sandbox_providers": False,
        "storage_backend": "s3",
    }
    return Settings(**{**base, **kw})


def test_production_config_accepts_real_values() -> None:
    assert _prod().app_env == "production"


@pytest.mark.parametrize(
    ("override", "match"),
    [
        ({"payment_gateway": "sandbox"}, "sandbox payment"),
        ({"allow_sandbox_providers": True}, "ALLOW_SANDBOX_PROVIDERS"),
        ({"storage_backend": "local"}, "STORAGE_BACKEND"),
        ({"credentials_kek": Settings.model_fields["credentials_kek"].default}, "CREDENTIALS_KEK"),
    ],
)
def test_production_guards(override: dict[str, Any], match: str) -> None:
    with pytest.raises(ValidationError, match=match):
        _prod(**override)


# ---------------------------------------------------------------- travel provider framework


def _cfg(sandbox: bool = True) -> ConnectionConfig:
    return ConnectionConfig(
        connection_id="c1",
        provider_code="sandbox_demo",
        base_url=None,
        credentials={"api_key": "secret"},
        is_sandbox=sandbox,
    )


def test_connection_config_repr_hides_secrets() -> None:
    assert "secret" not in repr(_cfg())


def test_sandbox_provider_marks_demo_and_is_deterministic(client: Any) -> None:
    p = SandboxTravelProvider(_cfg())
    q = SearchQuery(
        service=ServiceType.HOTEL,
        destination="IFN",
        depart_date=__import__("datetime").date(2026, 5, 1),
        adults=2,
    )
    a, b = p.search(q), p.search(q)
    assert a and [o.offer_id for o in a] == [o.offer_id for o in b]
    assert all(o.is_sandbox and o.title.startswith("[DEMO]") for o in a)
    h1 = p.hold_inventory(a[0].offer_id, 1, "idem-1")
    h2 = p.hold_inventory(a[0].offer_id, 1, "idem-1")
    assert h1.provider_ref == h2.provider_ref


def test_sandbox_provider_refused_for_non_sandbox_connection(client: Any) -> None:
    with pytest.raises(ProviderError):
        SandboxTravelProvider(_cfg(sandbox=False))


def test_sandbox_provider_refused_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.integrations.travel import sandbox  # noqa: PLC0415

    monkeypatch.setattr(
        sandbox,
        "get_settings",
        lambda: Settings(jwt_secret="x" * 40, allow_sandbox_providers=False),
    )
    with pytest.raises(ProviderError, match="disabled"):
        SandboxTravelProvider(_cfg())


def test_retry_only_for_idempotent_ops_and_circuit_opens(client: Any) -> None:
    calls = {"n": 0}

    def flaky() -> str:
        calls["n"] += 1
        raise ProviderUnavailable("down")

    breaker = CircuitBreaker("test-breaker", threshold=10, cooldown=30)
    with pytest.raises(ProviderUnavailable):
        call_provider(breaker, Operation.SEARCH, flaky, retries=2, sleep=lambda _s: None)
    assert calls["n"] == 3  # retried
    calls["n"] = 0
    with pytest.raises(ProviderUnavailable):
        call_provider(breaker, Operation.CREATE_BOOKING, flaky, retries=2, sleep=lambda _s: None)
    assert calls["n"] == 1  # never retried: not idempotent
    small = CircuitBreaker("test-breaker-2", threshold=2, cooldown=30)
    for _ in range(2):
        with pytest.raises(ProviderUnavailable):
            call_provider(small, Operation.SEARCH, flaky, retries=0)
    with pytest.raises(CircuitOpen):
        call_provider(small, Operation.SEARCH, lambda: "ok")


# ---------------------------------------------------------------- sandbox payment


def test_sandbox_payment_round_trip_and_tamper(client: Any) -> None:
    gw = SandboxPaymentGateway()
    init = gw.initiate(
        order_ref="ORD-1",
        amount=1_500_000,
        currency="IRR",
        callback_url="https://shop.example/cb",
        description="سفارش آزمایشی",
    )
    again = gw.initiate(
        order_ref="ORD-1",
        amount=1_500_000,
        currency="IRR",
        callback_url="https://shop.example/cb",
        description="x",
    )
    assert init.gateway_ref == again.gateway_ref and init.is_sandbox
    page = client.get(f"{API}/integrations/sandbox-payment/{init.gateway_ref}")
    assert page.status_code == 200 and "Sandbox" in page.text and "1,500,000" in page.text
    assert (
        gw.verify(gateway_ref=init.gateway_ref, amount=1_500_000, currency="IRR").status
        == PaymentStatus.PENDING
    )
    r = client.post(
        f"{API}/integrations/sandbox-payment/{init.gateway_ref}/complete",
        data={"outcome": "succeeded"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"].startswith("https://shop.example/cb?gateway_ref=")
    ok = gw.verify(gateway_ref=init.gateway_ref, amount=1_500_000, currency="IRR")
    assert ok.status == PaymentStatus.SUCCEEDED and ok.tracking_code
    # Verifying against a different amount never succeeds.
    assert (
        gw.verify(gateway_ref=init.gateway_ref, amount=1_000, currency="IRR").status
        == PaymentStatus.FAILED
    )
    # Outcome cannot be changed after completion.
    client.post(
        f"{API}/integrations/sandbox-payment/{init.gateway_ref}/complete",
        data={"outcome": "failed"},
        follow_redirects=False,
    )
    assert (
        gw.verify(gateway_ref=init.gateway_ref, amount=1_500_000, currency="IRR").status
        == PaymentStatus.SUCCEEDED
    )
    bad = client.post(
        f"{API}/integrations/sandbox-payment/{init.gateway_ref}/complete",
        data={"outcome": "pending"},
    )
    assert bad.status_code == 422
    assert client.get(f"{API}/integrations/sandbox-payment/SBX-unknown").status_code == 404


def test_admin_integration_status_and_payment_test(
    platform_admin: Any, login: Any, client: Any
) -> None:
    admin = platform_admin()
    status = admin.get("/admin/integrations").json()
    assert status["payment"]["mode"] == "sandbox" and not status["payment"]["production_ready"]
    assert status["sms"]["production_ready"] is False
    assert any(a["code"] == "sandbox_demo" for a in status["travel_adapters"])
    assert "KEY" not in json.dumps(status)
    assert login().get("/admin/integrations").status_code == 403
    t = admin.post("/admin/integrations/payment/test", json={"amount": 50_000}).json()
    ref = t["gateway_ref"]
    client.post(
        f"{API}/integrations/sandbox-payment/{ref}/complete",
        data={"outcome": "succeeded"},
        follow_redirects=False,
    )
    res = client.get(f"{API}/integrations/payment-test-result", params={"gateway_ref": ref})
    assert res.json()["status"] == "succeeded" and res.json()["is_sandbox"] is True


def test_admin_sms_test_uses_configured_provider(platform_admin: Any, sms: Any) -> None:
    admin = platform_admin()
    r = admin.post("/admin/integrations/sms/test", json={"mobile": "09125550000"})
    assert r.status_code == 202
    assert re.fullmatch(r"\d{6}", sms.last_code_for("+989125550000"))


# ---------------------------------------------------------------- documents


def test_document_upload_validation_and_isolation(
    agency_owner: Any, supplier_owner: Any, platform_admin: Any
) -> None:
    a, b = agency_owner(), agency_owner()
    r = a.post(
        "/agencies/current/documents",
        data={"kind": "license"},
        files={"file": ("مجوز.pdf", PDF, "image/png")},
    )
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["content_type"] == "application/pdf" and doc["review_status"] == "pending"
    # Type comes from content, not the declared content type or extension.
    r = a.post(
        "/agencies/current/documents",
        data={"kind": "license"},
        files={"file": ("evil.pdf", b"<script>alert(1)</script>", "application/pdf")},
    )
    assert r.status_code == 415
    r = a.post(
        "/agencies/current/documents",
        data={"kind": "license"},
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert r.status_code == 422
    big = b"%PDF-" + b"0" * (10 * 1024 * 1024 + 1)
    r = a.post(
        "/agencies/current/documents",
        data={"kind": "license"},
        files={"file": ("big.pdf", big, "application/pdf")},
    )
    assert r.status_code == 413
    dl = a.get(f"/agencies/current/documents/{doc['id']}/download")
    assert dl.status_code == 200 and dl.content == PDF
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in dl.headers["content-disposition"]
    # Other tenant cannot list or download it.
    assert b.get(f"/agencies/current/documents/{doc['id']}/download").status_code == 404
    assert b.get("/agencies/current/documents").json() == []
    # Supplier document + platform review.
    s = supplier_owner()
    sd = s.post(
        "/suppliers/current/documents",
        data={"kind": "contract"},
        files={"file": ("scan.png", PNG, "application/octet-stream")},
    ).json()
    assert sd["content_type"] == "image/png"
    admin = platform_admin()
    assert [d["id"] for d in admin.get(f"/admin/suppliers/{s.supplier_id}/documents").json()] == [
        sd["id"]
    ]
    r = admin.post(f"/admin/supplier-documents/{sd['id']}/review", json={"decision": "approved"})
    assert r.json()["review_status"] == "approved"
    r = admin.post(
        f"/admin/agency-documents/{doc['id']}/review",
        json={"decision": "rejected", "reason": "ناخوانا"},
    )
    assert r.json()["review_status"] == "rejected"
    assert admin.get(f"/admin/agency-documents/{doc['id']}/download").content == PDF


def test_blank_env_values_mean_unset() -> None:
    s = Settings(
        jwt_secret="x" * 40,
        sms_http_url="",
        sms_http_api_key="",
        sms_http_body_template="",
        s3_endpoint_url="",
    )
    assert s.sms_http_url is None and s.sms_http_api_key is None and s.s3_endpoint_url is None
    assert json.loads(s.sms_http_body_template)
    with pytest.raises(ValidationError, match="JSON"):
        Settings(jwt_secret="x" * 40, sms_http_body_template="{not json")


@pytest.mark.parametrize("kek", ["replace-with-output-of-openssl-rand-base64-32", "c2hvcnQ="])
def test_invalid_kek_rejected_at_startup(kek: str) -> None:
    with pytest.raises(ValidationError, match="CREDENTIALS_KEK"):
        Settings(jwt_secret="x" * 40, credentials_kek=kek)
