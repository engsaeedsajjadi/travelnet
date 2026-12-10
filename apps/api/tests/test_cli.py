from typing import Any

from app.cli import create_platform_admin


def test_cli_creates_admin_requiring_mfa(login: Any) -> None:
    u = login()
    create_platform_admin(u.mobile, "platform_operator")
    r = u.get("/admin/agencies")
    assert r.json()["error"]["code"] == "mfa_required"


def test_cli_sms_test_uses_configured_provider(sms: Any) -> None:
    from app.cli import sms_test  # noqa: PLC0415

    assert sms_test("09121230000") == "memory"
    assert len(sms.last_code_for("+989121230000")) == 6
