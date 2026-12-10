from typing import Any

from app.cli import create_platform_admin


def test_cli_creates_admin_requiring_mfa(login: Any) -> None:
    u = login()
    create_platform_admin(u.mobile, "platform_operator")
    r = u.get("/admin/agencies")
    assert r.json()["error"]["code"] == "mfa_required"
