#!/bin/sh
# Runs once when the database volume is first initialised.
# Creates the least-privilege runtime role used by the API. The owner role
# ($POSTGRES_USER) is used only for migrations.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE ccc_app LOGIN PASSWORD '${CCC_APP_DB_PASSWORD}';
GRANT CONNECT ON DATABASE "$POSTGRES_DB" TO ccc_app;
GRANT USAGE ON SCHEMA public TO ccc_app;
ALTER DEFAULT PRIVILEGES FOR ROLE "$POSTGRES_USER" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ccc_app;
ALTER DEFAULT PRIVILEGES FOR ROLE "$POSTGRES_USER" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO ccc_app;
SQL
