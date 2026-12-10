"""Read-only grants for the backup role (pg_dump needs SELECT; BYPASSRLS is a role attribute)

Revision ID: b2bkp0000003
Revises: a1c0rls00002
Create Date: 2026-12-10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b2bkp0000003"
down_revision: str | None = "a1c0rls00002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GRANT = """
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'travelnet_backup') THEN
    GRANT USAGE ON SCHEMA public TO travelnet_backup;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO travelnet_backup;
    GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO travelnet_backup;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO travelnet_backup;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON SEQUENCES TO travelnet_backup;
  END IF;
END $$;
"""

REVOKE = """
DO $$
BEGIN
  IF EXISTS (SELECT FROM pg_roles WHERE rolname = 'travelnet_backup') THEN
    ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT ON TABLES FROM travelnet_backup;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT ON SEQUENCES FROM travelnet_backup;
    REVOKE SELECT ON ALL TABLES IN SCHEMA public FROM travelnet_backup;
    REVOKE SELECT ON ALL SEQUENCES IN SCHEMA public FROM travelnet_backup;
  END IF;
END $$;
"""

# The runtime role must also get privileges on tables created by future migrations.
APP_DEFAULTS = (
    "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO travelnet_app"
)


def upgrade() -> None:
    op.execute(GRANT)
    op.execute(APP_DEFAULTS)


def downgrade() -> None:
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM travelnet_app"
    )
    op.execute(REVOKE)
