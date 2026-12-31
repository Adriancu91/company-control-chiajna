#!/usr/bin/env bash
# Nightly backup of the database and uploaded files (test server: 14 days, local disk).
# Phase 7 extends this with encrypted off-site copies (restic) and restore tests.
set -euo pipefail
APP_DIR="${1:-/opt/ccc}"
DEST="${CCC_BACKUP_DIR:-/var/backups/ccc}"
KEEP_DAYS="${CCC_BACKUP_KEEP_DAYS:-14}"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
umask 077
mkdir -p "$DEST"
cd "$APP_DIR/infra/compose"
set -a; . ./.env; set +a
docker compose exec -T db pg_dump -U "${CCC_DB_OWNER:-ccc_owner}" -d "${CCC_DB_NAME:-ccc}" -Fc > "$DEST/db-$STAMP.dump"
docker compose exec -T api tar -C /var/lib/ccc -cf - files > "$DEST/files-$STAMP.tar"
sha256sum "$DEST/db-$STAMP.dump" "$DEST/files-$STAMP.tar" > "$DEST/SHA256SUMS-$STAMP"
find "$DEST" -type f -mtime +"$KEEP_DAYS" -delete
echo "backup ok: $DEST/*-$STAMP.*"
