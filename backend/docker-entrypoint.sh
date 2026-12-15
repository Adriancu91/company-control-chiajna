#!/bin/sh
set -eu
# Migrations run with the owner/migrator credentials when provided; the API itself uses
# the least-privilege runtime role (CCC_DATABASE_URL).
if [ "${CCC_RUN_MIGRATIONS:-1}" = "1" ]; then
  CCC_DATABASE_URL="${CCC_MIGRATOR_DATABASE_URL:-$CCC_DATABASE_URL}" alembic upgrade head
  CCC_DATABASE_URL="${CCC_MIGRATOR_DATABASE_URL:-$CCC_DATABASE_URL}" python -m app.seed roles
  # test servers with demo users get the fictional data of newer phases (no-op in production)
  CCC_DATABASE_URL="${CCC_MIGRATOR_DATABASE_URL:-$CCC_DATABASE_URL}" python -m app.seed demo-data
fi
exec "$@"
