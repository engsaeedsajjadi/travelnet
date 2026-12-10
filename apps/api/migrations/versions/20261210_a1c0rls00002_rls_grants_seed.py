"""RLS policies, runtime-role grants and RBAC seed data

Revision ID: a1c0rls00002
Revises: 3bcf0e977891
Create Date: 2026-12-10

Tenant isolation model (see docs/DECISIONS.md ADR-003):
  * The API connects as ``travelnet_app`` which is NOT the table owner and has NO BYPASSRLS.
  * Each transaction sets app.user_id / app.agency_id / app.is_platform via set_config(..., true).
  * Values are derived server-side from the authenticated session and verified membership.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1c0rls00002"
down_revision: str | None = "3bcf0e977891"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "travelnet_app"

# Frozen copy of app/modules/identity/rbac.py at this revision.
PERMISSIONS: dict[str, str] = {
    "agency.read": "agency",
    "agency.update": "agency",
    "agency.members.read": "agency",
    "agency.members.manage": "agency",
    "agency.branches.manage": "agency",
    "agency.documents.manage": "agency",
    "agency.audit.read": "agency",
    "agency.finance.read": "agency",
    "agency.bookings.manage": "agency",
    "agency.crm.manage": "agency",
    "admin.users.read": "platform",
    "admin.users.manage": "platform",
    "admin.agencies.read": "platform",
    "admin.agencies.verify": "platform",
    "admin.audit.read": "platform",
    "admin.roles.manage": "platform",
    "admin.finance.manage": "platform",
}

ROLES: dict[str, list] = {
    "agency_owner": [
        "agency",
        "مدیرعامل آژانس",
        "Agency owner",
        [
            "agency.audit.read",
            "agency.bookings.manage",
            "agency.branches.manage",
            "agency.crm.manage",
            "agency.documents.manage",
            "agency.finance.read",
            "agency.members.manage",
            "agency.members.read",
            "agency.read",
            "agency.update",
        ],
    ],
    "agency_manager": [
        "agency",
        "مدیر",
        "Manager",
        [
            "agency.read",
            "agency.update",
            "agency.members.read",
            "agency.members.manage",
            "agency.branches.manage",
            "agency.documents.manage",
            "agency.bookings.manage",
            "agency.crm.manage",
            "agency.finance.read",
        ],
    ],
    "agency_agent": [
        "agency",
        "کارشناس فروش",
        "Sales agent",
        ["agency.read", "agency.members.read", "agency.bookings.manage", "agency.crm.manage"],
    ],
    "agency_accountant": [
        "agency",
        "حسابدار",
        "Accountant",
        ["agency.read", "agency.members.read", "agency.finance.read"],
    ],
    "platform_super_admin": [
        "platform",
        "مدیر ارشد سامانه",
        "Platform super admin",
        [
            "admin.agencies.read",
            "admin.agencies.verify",
            "admin.audit.read",
            "admin.finance.manage",
            "admin.roles.manage",
            "admin.users.manage",
            "admin.users.read",
        ],
    ],
    "platform_operator": [
        "platform",
        "اپراتور سامانه",
        "Platform operator",
        ["admin.users.read", "admin.agencies.read", "admin.agencies.verify", "admin.audit.read"],
    ],
    "platform_finance": [
        "platform",
        "مالی سامانه",
        "Platform finance",
        ["admin.agencies.read", "admin.finance.manage", "admin.audit.read"],
    ],
    "platform_support": [
        "platform",
        "پشتیبانی سامانه",
        "Platform support",
        ["admin.users.read", "admin.agencies.read"],
    ],
}

HELPERS = """
CREATE OR REPLACE FUNCTION app_current_user_id() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;
CREATE OR REPLACE FUNCTION app_current_agency_id() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('app.agency_id', true), '')::uuid $$;
CREATE OR REPLACE FUNCTION app_is_platform() RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT coalesce(current_setting('app.is_platform', true), 'off') = 'on' $$;
"""

POLICIES = [
    # agencies: visible to its own tenant context, or platform operators. A user may
    # create an agency only as themselves (created_by) and only for the agency id
    # currently set in context (set by the registration service).
    (
        "agencies",
        "tenant_select",
        "SELECT",
        "id = app_current_agency_id() OR app_is_platform()",
        None,
    ),
    (
        "agencies",
        "tenant_insert",
        "INSERT",
        None,
        "created_by = app_current_user_id() AND id = app_current_agency_id()",
    ),
    (
        "agencies",
        "tenant_update",
        "UPDATE",
        "id = app_current_agency_id() OR app_is_platform()",
        "id = app_current_agency_id() OR app_is_platform()",
    ),
    # memberships: tenant rows, plus the caller's own memberships (needed to resolve
    # tenant context before an agency is selected).
    (
        "agency_users",
        "tenant_select",
        "SELECT",
        "agency_id = app_current_agency_id() OR user_id = app_current_user_id() "
        "OR app_is_platform()",
        None,
    ),
    (
        "agency_users",
        "tenant_write",
        "ALL",
        "agency_id = app_current_agency_id() OR app_is_platform()",
        "agency_id = app_current_agency_id() OR app_is_platform()",
    ),
    (
        "agency_branches",
        "tenant_all",
        "ALL",
        "agency_id = app_current_agency_id() OR app_is_platform()",
        "agency_id = app_current_agency_id() OR app_is_platform()",
    ),
    (
        "agency_documents",
        "tenant_all",
        "ALL",
        "agency_id = app_current_agency_id() OR app_is_platform()",
        "agency_id = app_current_agency_id() OR app_is_platform()",
    ),
    # audit: anyone may append; tenants read their own trail; platform reads all.
    ("audit_logs", "audit_insert", "INSERT", None, "true"),
    (
        "audit_logs",
        "audit_select",
        "SELECT",
        "(agency_id IS NOT NULL AND agency_id = app_current_agency_id()) OR app_is_platform()",
        None,
    ),
]

RLS_TABLES = sorted({p[0] for p in POLICIES})


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute(HELPERS)

    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    for table, name, cmd, using, check in POLICIES:
        sql = f"CREATE POLICY {name} ON {table} FOR {cmd} TO {APP_ROLE}"
        if using:
            sql += f" USING ({using})"
        if check:
            sql += f" WITH CHECK ({check})"
        op.execute(sql)

    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM {APP_ROLE}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON alembic_version FROM {APP_ROLE}")
    op.execute(
        f"REVOKE INSERT, UPDATE, DELETE ON permissions, roles, role_permissions FROM {APP_ROLE}"
    )

    perm_t = sa.table("permissions", sa.column("code"), sa.column("scope"))
    op.bulk_insert(perm_t, [{"code": c, "scope": s} for c, s in PERMISSIONS.items()])
    role_t = sa.table(
        "roles", sa.column("code"), sa.column("scope"), sa.column("name_fa"), sa.column("name_en")
    )
    op.bulk_insert(
        role_t,
        [
            {"code": code, "scope": scope, "name_fa": fa, "name_en": en}
            for code, (scope, fa, en, _perms) in ROLES.items()
        ],
    )
    conn = op.get_bind()
    for code, (scope, _fa, _en, perms) in ROLES.items():
        conn.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r JOIN permissions p ON p.code = ANY(:perms) "
                "WHERE r.code = :code AND r.scope = :scope"
            ),
            {"perms": perms, "code": code, "scope": scope},
        )


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions")
    op.execute("DELETE FROM roles")
    op.execute("DELETE FROM permissions")
    for table, name, *_ in POLICIES:
        op.execute(f"DROP POLICY IF EXISTS {name} ON {table}")
    for table in RLS_TABLES:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP_ROLE}")
    op.execute(
        "DROP FUNCTION IF EXISTS app_current_user_id(), app_current_agency_id(), app_is_platform()"
    )
