from typing import Any

from sqlalchemy import text

from app.modules.identity.rbac import PLATFORM_PERMISSIONS, SYSTEM_ROLES, P


def test_db_catalog_matches_code(owner_engine: Any) -> None:
    with owner_engine.connect() as c:
        perms = dict(c.execute(text("SELECT code, scope FROM permissions")).all())
        role_perms = c.execute(
            text(
                "SELECT r.code, p.code FROM roles r JOIN role_permissions rp ON rp.role_id = r.id "
                "JOIN permissions p ON p.id = rp.permission_id"
            )
        ).all()
    assert perms == {p.value: ("platform" if p in PLATFORM_PERMISSIONS else "agency") for p in P}
    db_roles: dict[str, set[str]] = {}
    for r, p in role_perms:
        db_roles.setdefault(r, set()).add(p)
    assert db_roles == {k: {str(x) for x in v[3]} for k, v in SYSTEM_ROLES.items()}
