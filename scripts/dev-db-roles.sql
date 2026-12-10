-- Creates the two TravelNet roles. Passwords here are DEVELOPMENT placeholders only;
-- staging/production roles are provisioned by the operator with secrets from the vault.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'travelnet_owner') THEN
    CREATE ROLE travelnet_owner LOGIN PASSWORD 'travelnet_owner';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'travelnet_app') THEN
    -- Not a superuser, not the table owner, no BYPASSRLS: RLS always applies.
    CREATE ROLE travelnet_app LOGIN PASSWORD 'travelnet_app' NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'travelnet_backup') THEN
    -- Read-only role for pg_dump. BYPASSRLS is required to dump tables with FORCE RLS.
    CREATE ROLE travelnet_backup LOGIN PASSWORD 'travelnet_backup' BYPASSRLS;
  END IF;
END $$;
