#!/bin/sh
# Creates the schema-owner and runtime roles on first container start.
# Passwords come from the environment (see .env.example); defaults are for local dev only.
set -eu
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<SQL
CREATE ROLE travelnet_owner LOGIN PASSWORD '${OWNER_DB_PASSWORD:-travelnet_owner}';
CREATE ROLE travelnet_app LOGIN PASSWORD '${APP_DB_PASSWORD:-travelnet_app}' NOSUPERUSER NOBYPASSRLS;
ALTER DATABASE ${POSTGRES_DB} OWNER TO travelnet_owner;
ALTER SCHEMA public OWNER TO travelnet_owner;
CREATE ROLE travelnet_backup LOGIN PASSWORD '${BACKUP_DB_PASSWORD:-travelnet_backup}' BYPASSRLS;
SQL
